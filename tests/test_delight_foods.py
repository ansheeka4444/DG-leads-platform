"""Delight Foods: persona matching, claim checks, landing pages, enquiry -> lead, login rules."""

import json

import pytest

from lead_engine import auth
from lead_engine.delight_foods import catalog, config, outreach, personas, social, store

PRODUCTS = [
    {"id": 1, "handle": "kaju-katli", "title": "Kaju Katli", "body_html": "<p>✓ Silver varq ✓ Healthy choice</p>",
     "vendor": "Delight Foods", "product_type": "", "tags": ["mithai", "sweets"],
     "variants": [{"title": "250g", "price": "399.00", "compare_at_price": "490.00", "available": True}],
     "images": [{"src": "https://cdn.shopify.com/kaju.webp?v=1"}]},
    {"id": 2, "handle": "mylapore-iyers-tomato-thokku-1", "title": "Mylapore Iyer's Tomato Thokku", "body_html": "",
     "vendor": "Delight Foods", "product_type": "", "tags": ["thokku"],
     "variants": [{"title": "300g", "price": "409.00", "compare_at_price": "450.00", "available": True}],
     "images": [{"src": "https://cdn.shopify.com/thokku.webp?v=1"}]},
    {"id": 3, "handle": "calcutta-meetha-paan", "title": "Calcutta Meetha Paan", "body_html": "",
     "vendor": "Delight Foods", "product_type": "", "tags": ["paan", "mouth freshner"],
     "variants": [{"title": "200g", "price": "249.00", "compare_at_price": None, "available": True}],
     "images": [{"src": "https://cdn.shopify.com/paan.webp?v=1"}]},
]


@pytest.fixture()
def delight(tmp_path, monkeypatch):
    monkeypatch.setenv("DELIGHT_DB_PATH", str(tmp_path / "delight.db"))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CATALOG_FILE", tmp_path / "catalog.json")
    items = [catalog.normalise(p, {"kaju-katli"}) for p in PRODUCTS]
    (tmp_path / "catalog.json").write_text(json.dumps({"fetched_at": "2026-12-10T00:00:00+00:00", "products": items}))
    catalog._cache.clear()
    store.init()
    yield
    catalog._cache.clear()


def test_claims_are_stripped_from_product_copy(delight):
    kaju = catalog.by_handle("kaju-katli")
    assert kaju["bullets"] == ["Silver varq"]
    assert catalog.clean_title("Sesame Cookies – Healthy Jaggery Snack - 200g") == "Sesame Cookies"
    assert social.claims_in("A healthy, probiotic treat") == ["healthy", "probiotic"]


def test_products_land_in_the_right_persona(delight):
    assert [p["handle"] for p in personas.products_for("south-indian-kitchen")] == ["mylapore-iyers-tomato-thokku-1"]
    assert "after-meal" in personas.personas_for_product(catalog.by_handle("calcutta-meetha-paan"))
    assert personas.b2b_persona_for("hotel") == "hotels-restaurants"
    assert personas.b2b_persona_for("caterer") == "weddings-events"
    assert personas.b2b_persona_for("supermarket") == "retail-partners"
    assert personas.b2b_persona_for("ice_cream") is None


def test_social_plan_is_claim_free_and_tagged(delight):
    assert social.plan(days=7, seed=1) > 0
    posts = store.rows("SELECT * FROM social_posts")
    assert all(not social.claims_in(p["caption"]) for p in posts)
    assert all("utm_source=" in p["link"] for p in posts)
    with pytest.raises(ValueError):
        social.update_post(posts[0]["id"], caption="So healthy!", status="approved")


def test_shopify_orders_export_files_each_customer_by_what_they_bought(delight):
    csv_data = ("Name,Email,Billing Name,Billing Phone,Billing City,Lineitem name\n"
                "#1,a@x.com,Asha,9876500001,Chennai,Mylapore Iyer's Tomato Thokku - 300g\n").encode()
    result = outreach.import_upload("orders.csv", csv_data)
    assert result["by_persona"] == {"south-indian-kitchen": 1}


def test_public_pages_and_enquiry_create_a_persona_lead(delight, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from lead_engine.delight_foods import site

    app = FastAPI()
    app.include_router(site.router)
    c = TestClient(app, follow_redirects=False)
    ua = {"user-agent": "Mozilla/5.0 Chrome"}
    assert c.get("/delight/p/festive-gifting", headers=ua).status_code == 200
    r = c.get("/delight/go/kaju-katli?p=festive-gifting&s=ig", headers=ua)
    assert "utm_source=instagram" in r.headers["location"]
    r = c.post("/delight/enquiry", headers=ua, data={
        "persona": "corporate-gifting", "contact_name": "Asha", "phone": "98765 43210", "city": "Delhi",
        "business_name": "Acme Pvt Ltd", "consent": "1", "utm_source": "linkedin"})
    assert r.status_code == 200
    lead = store.one("SELECT * FROM leads")
    assert (lead["persona"], lead["kind"], lead["phone"]) == ("corporate-gifting", "b2b", "+919876543210")


def test_only_landing_pages_skip_the_login():
    assert auth.is_open("/delight/") and auth.is_open("/delight/p/chai-time") and auth.is_open("/delight")
    assert not auth.is_open("/delight-admin/") and not auth.is_open("/delight-admin/api/leads")
    assert not auth.is_open("/delight/social/connect")
