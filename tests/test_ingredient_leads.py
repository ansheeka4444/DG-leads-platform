"""Ingredient users, brand-handle / website signals, WhatsApp links, and
skipping unrelated businesses in campaigns."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import campaigns, discovery_state, emailer, message_templates, storage
from lead_engine.contact_extractor import extract_contacts, whatsapp_from_link
from lead_engine.message_templates import render_email_html, whatsapp_chat_link
from lead_engine.models import Lead
from lead_engine.rescore import rescore_all
from lead_engine.scoring import find_web_signals, qualify_buyer
from lead_engine.whatsapp_storage import init_whatsapp_storage


def lead(**kw):
    base = dict(business_name="", category="", notes="", phone="", email="", website="", social_links=[])
    return SimpleNamespace(**{**base, **kw})


# ------------------------------------------------------------------ scoring

def test_sweets_domain_lifts_restaurant_tagged_sweet_maker():
    result = qualify_buyer(lead(
        business_name="Adyar Ananda Bhavan", category="restaurant", phone="+914442867599",
        email="care@aabsweets.com", website="https://aabsweets.com",
    ))
    assert result["buyer_fit_tier"] == "HIGH"
    assert result["ingredient_user"]
    assert "sweets" in result["matched_keywords"]


def test_instagram_handle_counts_as_brand_signal():
    result = qualify_buyer(lead(
        business_name="Ambrosia", category="cafe", phone="1",
        social_links=["https://www.instagram.com/theambrosiabakehouse/?hl=en"],
    ))
    assert result["ingredient_user"]
    assert any("bakehouse" in reason for reason in result["reasons"])


def test_non_food_domain_zeroes_lead():
    result = qualify_buyer(lead(
        business_name="Bansal Traders", category="supermarket", phone="1",
        website="https://www.bansalglass.com",
    ))
    assert result["buyer_fit_score"] == 0
    assert not result["ingredient_user"]


@pytest.mark.parametrize("name", ["Shree Jams and Pickles", "Royal Chikki Udyog", "Hill Brewing Co"])
def test_products_made_with_sugar_make_ingredient_users(name):
    result = qualify_buyer(lead(business_name=name))
    assert result["ingredient_user"], name
    assert result["buyer_fit_tier"] in ("MEDIUM", "HIGH"), name


def test_plain_supermarket_is_not_an_ingredient_user():
    assert not qualify_buyer(lead(business_name="Fresh Mart", category="supermarket"))["ingredient_user"]


def test_website_mentioning_dhampur_is_flagged():
    result = qualify_buyer(lead(
        business_name="Kerala Cafe", category="cafe", web_signals=["dhampur", "cakes"],
    ))
    assert result["ingredient_user"]
    assert result["matched_keywords"][0] == "dhampur"
    assert any("Dhampur" in reason for reason in result["reasons"])


def test_find_web_signals():
    text = "Our mithai is made with organic jaggery and Dhampur Green brown sugar. Try our cakes!"
    assert find_web_signals(text) == ["dhampur", "mithai", "jaggery", "brown sugar", "cakes"]
    # The town of Dhampur is not a product mention.
    assert "dhampur" not in find_web_signals("Main Road, Dhampur, Bijnor")


# ----------------------------------------------------------------- WhatsApp

@pytest.mark.parametrize("href,expected", [
    ("https://wa.me/919650894449", "919650894449"),
    ("https://api.whatsapp.com/send?phone=919818362962&text=hi", "919818362962"),
    ("whatsapp://send?phone=+91 98183 62962", "919818362962"),
    ("https://wa.me/1234", ""),
    ("https://chat.whatsapp.com/AbCdEf", ""),
])
def test_whatsapp_from_link(href, expected):
    assert whatsapp_from_link(href) == expected


def test_extract_contacts_collects_published_whatsapp():
    html = '<a href="https://wa.me/919650894449?text=Hi">Chat</a><a href="https://instagram.com/x">Insta</a>'
    contacts = extract_contacts(html, "https://example.com")
    assert contacts["whatsapp"] == ["919650894449"]
    assert contacts["social_links"] == ["https://instagram.com/x"]


def test_email_has_whatsapp_button_to_banner_number():
    assert whatsapp_chat_link("Agarwal Sweets").startswith("https://wa.me/919650894449?text=")
    assert "Agarwal%20Sweets" in whatsapp_chat_link("Agarwal Sweets")
    page = render_email_html("Hello", "cid:banner")
    assert "https://wa.me/919650894449" in page
    assert "Chat with us on WhatsApp" in page


def test_whatsapp_templates_use_only_the_whatsapp_number():
    """All WhatsApp outreach goes from (and asks replies to) +91 96508 94449."""
    for key, template in message_templates.DEFAULT_TEMPLATES.items():
        body = template["whatsapp_body"]
        assert "{company_phone}" in body and "{company_phone_2}" not in body, key


# ------------------------------------------------------- storage / API flow

@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "ingredient_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setattr(emailer, "OUTBOX_DIR", tmp_path / "outbox")
    monkeypatch.setattr(message_templates, "BANNER_DIR", tmp_path / "banners")
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()

    for name, category, email in (
        ("Agarwal Sweets", "confectionery", "orders@agarwalsweets.in"),
        ("Fresh Mart", "supermarket", "hello@freshmart.in"),
        ("Bharat Plywood Traders", "wholesale", "sales@bharatply.in"),
    ):
        item = Lead(business_name=name, city="Patna, Bihar, India", category=category, email=email)
        fit = qualify_buyer(item)
        item.buyer_fit_score, item.buyer_fit_tier = fit["buyer_fit_score"], fit["buyer_fit_tier"]
        item.buyer_fit_reasons = fit["reasons"]
        storage.upsert_lead(item)

    with TestClient(api.app) as test_client:
        yield test_client


def test_ingredient_user_filter_and_facets(client):
    response = client.get("/leads", params={"ingredient_user": "true"})
    assert response.status_code == 200
    assert [i["business_name"] for i in response.json()["items"]] == ["Agarwal Sweets"]
    assert response.json()["items"][0]["ingredient_user"] is True
    facets = client.get("/leads/facets").json()
    assert facets["segments"]["B2B"]["ingredient_users"] == 1


def test_web_signals_saved_and_rescored(client):
    item = Lead(
        business_name="Fresh Mart", city="Patna, Bihar, India", category="supermarket",
        email="hello@freshmart.in", web_signals=["dhampur", "brown sugar"], whatsapp="919650894449",
    )
    lead_id = storage.upsert_lead(item)
    saved = storage.get_lead_by_id(lead_id)
    assert saved["web_signals"] == ["dhampur", "brown sugar"]
    assert saved["ingredient_user"] is True
    assert saved["whatsapp_number"] == "919650894449"
    assert "dhampur" in saved["buyer_fit_keywords"]

    result = rescore_all()
    assert result["total"] == 3
    assert result["ingredient_users"] == 2


def test_campaign_skips_unrelated_businesses(client):
    preview = client.post("/campaigns/preview", json={"filters": {}, "channel": "email"}).json()
    assert preview["skipped"]["not_relevant"] == 1
    assert [r["business_name"] for r in preview["sample"]] == ["Agarwal Sweets", "Fresh Mart"]
    assert campaigns.FILTER_KEYS >= {"ingredient_user"}


def test_outreach_status_exposes_banner_numbers(client):
    company = client.get("/outreach/status").json()["company"]
    assert company["company_phone"] == "+91 96508 94449"
    assert company["company_phone_2"] == "+91 98183 62962"
    assert company["whatsapp"] == "919650894449"


def test_clothing_store_and_cookie_banner_are_not_buyers():
    result = qualify_buyer(lead(
        business_name="Linen Club The Ramp", category="convenience", email="support@linenclub.com",
        website="https://www.linenclub.com", web_signals=find_web_signals("We use cookies to improve your experience"),
    ))
    assert result["buyer_fit_score"] == 0


def test_bulk_sugar_enquiry_is_relevant_despite_mobile_number():
    result = qualify_buyer(lead(
        business_name="D S Gill", category="inbound_enquiry", phone="9",
        notes="We are looking for 100,000 MT M 30 sugar. Send the mobile number of the concerned manager",
    ))
    assert result["buyer_fit_tier"] == "HIGH"


def test_place_names_are_not_companies():
    from lead_engine.inbox_leads import is_place_name

    assert is_place_name("Bihar") and is_place_name("Patna")
    assert not is_place_name("Gupta Sweets")
