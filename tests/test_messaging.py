import email
from datetime import date, datetime, timedelta, timezone
from io import BytesIO

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, emailer, indiamart, message_templates, storage
from lead_engine.audiences import classify_audience
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.fixture(autouse=True)
def _business_type_templates(monkeypatch):
    """These tests cover the business-type templates (personas are tested in test_personas.py)."""
    monkeypatch.setenv("OUTREACH_PERSONAS", "0")


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "msg.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setattr(emailer, "OUTBOX_DIR", tmp_path / "outbox")
    monkeypatch.setattr(message_templates, "BANNER_DIR", tmp_path / "banners")
    for var in ("EMAIL_MODE", "SMTP_USERNAME", "SMTP_PASSWORD", "INBOUND_TOKEN", "INDIAMART_CRM_KEY"):
        monkeypatch.delenv(var, raising=False)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()

    ids = {
        "bakery": storage.upsert_lead(Lead(business_name="Raj Bakery", city="Patna, Bihar, India", category="bakery",
                                           phone="+919876543210", email="raj@bakery.example")),
        "sweets": storage.upsert_lead(Lead(business_name="Agarwal Sweets", city="Agra, Uttar Pradesh, India",
                                           category="supermarket", phone="+919811111111")),
        "hotel": storage.upsert_lead(Lead(business_name="Hotel Taj View", city="Agra, Uttar Pradesh, India",
                                          category="hotel", email="chef@tajview.example")),
    }
    with TestClient(api.app) as test_client:
        test_client.ids = ids
        test_client.tmp = tmp_path
        yield test_client


@pytest.mark.parametrize("category,name,expected", [
    ("bakery", "Raj Bakery", "bakery"),
    ("restaurant", "Spice Route", "chefs_horeca"),
    ("supermarket", "Agarwal Sweets", "confectioners"),   # name refines a retail category
    ("supermarket", "Raju Traders", "wholesale"),
    ("supermarket", "Fresh Mart", "retail"),
    ("caterer", "Shree Caterers", "caterers"),
    ("ice_cream", "Kwality Walls", "dairy_beverages"),
    ("food_industry", "Awadh Foods", "manufacturers"),
    ("inbound_enquiry", "Royal Banquets", "caterers"),
    ("restaurant", "Agarwal Sweets & Restaurant", "chefs_horeca"),  # specific category wins
    ("", "", "other"),
])
def test_classify_audience(category, name, expected):
    assert classify_audience(category, name) == expected


def test_audience_filter_and_facets(client):
    data = client.get("/leads", params={"audience": "confectioners"}).json()
    assert [i["business_name"] for i in data["items"]] == ["Agarwal Sweets"]
    assert data["items"][0]["audience_label"] == "Sweets & Confectionery"
    facets = client.get("/leads/facets").json()
    assert {a["name"]: a["total"] for a in facets["audiences"]} == {"bakery": 1, "confectioners": 1, "chefs_horeca": 1}


def test_draft_uses_business_type_template(client):
    draft = client.get(f"/leads/{client.ids['bakery']}/draft").json()
    assert draft["audience"] == "bakery"
    assert draft["email_subject"] == "Better sugar for better bakes | Dhampur Green"
    assert "Dear Raj Bakery Team," in draft["email_body"]
    assert "bakeries like Raj Bakery" in draft["email_body"]
    assert draft["email_to"] == "raj@bakery.example"
    assert draft["whatsapp_number"] == "919876543210"
    assert draft["banner_url"].startswith("/outreach/banner/bakery")

    hotel = client.get(f"/leads/{client.ids['hotel']}/draft", params={"sender_name": "Amit, Dhampur Green"}).json()
    assert hotel["audience"] == "chefs_horeca"
    assert "Amit, Dhampur Green" in hotel["email_body"]

    # Switching the template manually.
    other = client.get(f"/leads/{client.ids['bakery']}/draft", params={"audience": "wholesale"}).json()
    assert other["email_subject"] == "Distribution partnership with Dhampur Green"
    assert client.get(f"/leads/{client.ids['bakery']}/draft", params={"audience": "nope"}).status_code == 404


def test_template_edit_and_reset(client):
    r = client.put("/outreach/templates/bakery", json={
        "email_subject": "Hello {business_name}", "email_body": "Dear {greeting_name}, custom bakery text {unknown}.",
        "whatsapp_body": "Hi {business_name} from {sender_name}",
    })
    assert r.status_code == 200 and r.json()["customised"] is True
    draft = client.get(f"/leads/{client.ids['bakery']}/draft").json()
    assert draft["email_subject"] == "Hello Raj Bakery"
    # The one-word reply offer (PRICE / SAMPLE) is added to every outreach message.
    assert draft["email_body"] == ("Dear Raj Bakery Team, custom bakery text {unknown}.\n\n"
                                   "Just reply PRICE for our trade price list, or SAMPLE and we will send you a sample pack.")
    assert draft["whatsapp_body"] == ("Hi Raj Bakery from Team Dhampur Green\n\n"
                                      "Reply PRICE for our trade price list or SAMPLE for a sample pack.")

    restored = client.delete("/outreach/templates/bakery").json()
    assert restored["customised"] is False
    assert restored["email_subject"] == "Better sugar for better bakes | Dhampur Green"
    assert len(client.get("/outreach/templates").json()["items"]) == 26  # 17 Communication Kit personas + 9 business types


def test_banner_upload_resize_and_fallback(client):
    from PIL import Image

    default = client.get("/outreach/banner/bakery")
    assert default.status_code == 200 and default.headers["content-type"] == "image/jpeg"

    buffer = BytesIO()
    Image.new("RGB", (2400, 1350), (200, 30, 30)).save(buffer, "PNG")
    up = client.post("/outreach/templates/bakery/banner", files={"image": ("big.png", buffer.getvalue(), "image/png")})
    assert up.status_code == 200
    with Image.open(client.tmp / "banners" / "banner_bakery.jpg") as stored:
        assert stored.size == (1200, 675)
    assert client.get("/outreach/banner/bakery").content != default.content
    assert client.get("/outreach/templates/bakery").json()["has_custom_banner"] is True

    bad = client.post("/outreach/templates/bakery/banner", files={"image": ("x.png", b"not an image", "image/png")})
    assert bad.status_code == 400
    client.delete("/outreach/templates/bakery/banner")
    assert client.get("/outreach/banner/bakery").content == default.content


def test_mock_email_embeds_banner_and_logs_note(client):
    lead_id = client.ids["bakery"]
    draft = client.get(f"/leads/{lead_id}/draft").json()
    r = client.post(f"/leads/{lead_id}/email", json={
        "to": draft["email_to"], "subject": draft["email_subject"], "body": draft["email_body"],
        "audience": draft["audience"], "created_by": "Amit",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "MOCK"
    # Test mode never counts as an approach.
    assert body["outreach"]["status"] == "TO_APPROACH"
    assert body["activities"][0]["notes"].startswith("Test email generated")

    eml = next((client.tmp / "outbox").glob("*.eml"))
    message = email.message_from_bytes(eml.read_bytes())
    assert message["Subject"] == "Better sugar for better bakes | Dhampur Green"
    parts = {p.get_content_type(): p for p in message.walk()}
    html_part = parts["text/html"].get_payload(decode=True).decode()
    image = parts["image/jpeg"]
    cid = image["Content-ID"].strip("<>")
    assert f'src="cid:{cid}"' in html_part
    assert image.get_content_disposition() == "inline"   # shown in the body, not as an attachment
    assert "<li" in html_part and "Raj Bakery" in html_part
    assert "unsubscribe" in parts["text/plain"].get_payload(decode=True).decode()

    history = client.get(f"/leads/{lead_id}/messages").json()["items"]
    assert history[0]["status"] == "MOCK" and history[0]["recipient"] == "raj@bakery.example"


def test_smtp_email_counts_as_approach(client, monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent["server"] = (host, port)
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def starttls(self, context=None):
            sent["tls"] = True
        def login(self, user, password):
            sent["login"] = user
        def send_message(self, msg, to_addrs=None):
            sent["to"] = to_addrs
            sent["msg"] = msg

    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_USERNAME", "care@dhampurgreen.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    monkeypatch.setenv("EMAIL_BCC", "records@dhampurgreen.com")
    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeSMTP)

    lead_id = client.ids["hotel"]
    r = client.post(f"/leads/{lead_id}/email", json={
        "to": "chef@tajview.example", "subject": "Natural sweeteners for your kitchen", "body": "Dear Chef,\n\nHello from us.",
    })
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "SENT"
    assert r.json()["outreach"]["status"] == "APPROACHED"
    assert r.json()["activities"][0]["channel"] == "EMAIL"
    assert sent["server"] == ("smtp.gmail.com", 587) and sent["tls"] and sent["login"] == "care@dhampurgreen.com"
    assert sent["to"] == ["chef@tajview.example", "records@dhampurgreen.com"]
    assert sent["msg"]["From"] == "Team Dhampur Green <care@dhampurgreen.com>"


def test_email_validation_and_missing_smtp_config(client, monkeypatch):
    lead_id = client.ids["sweets"]
    bad = client.post(f"/leads/{lead_id}/email", json={"to": "not-an-email", "subject": "Hello", "body": "Long enough body"})
    assert bad.status_code == 422
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    status = client.get("/outreach/status").json()["email"]
    assert status["ready"] is False and "not connected" in status["message"]
    failed = client.post(f"/leads/{lead_id}/email", json={"to": "a@b.example", "subject": "Hello", "body": "Long enough body"})
    assert failed.status_code == 502
    assert client.get(f"/leads/{lead_id}/messages").json()["items"][0]["status"] == "FAILED"


def test_preview_renders_banner_url(client):
    html = client.post("/outreach/preview", json={"audience": "bakery", "body": "Hi\n\n- one\n- two"}).json()["html"]
    assert "/outreach/banner/bakery" in html and html.count("<li") == 2


def test_a_failure_that_was_resent_is_cleared(tmp_path, monkeypatch):
    from lead_engine import messaging, storage
    from lead_engine.models import Lead

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "f.db")
    storage.init_storage()
    lead_id = storage.upsert_lead(Lead(business_name="Retry Bakers", city="Agra, Uttar Pradesh, India",
                                       category="bakery", email="retry@bakers.example"))
    with storage.get_connection() as con:
        con.execute("INSERT INTO email_campaigns (id, name, status, failed, channel, created_at, updated_at) "
                    "VALUES (7, 't', 'FAILED', 1, 'EMAIL', '2026-12-01', '2026-12-01')")
        con.commit()
    messaging.log_message(lead_id, "EMAIL", "bakery", "retry@bakers.example", "s", "b", "FAILED",
                          error="timed out", campaign_id=7)
    messaging.log_message(lead_id, "EMAIL", "bakery", "other@bakers.example", "s", "b", "FAILED", campaign_id=7)
    messaging.log_message(lead_id, "EMAIL", "bakery", "Retry@Bakers.example", "s", "b", "SENT", campaign_id=8)
    with storage.get_connection() as con:
        left = con.execute("SELECT recipient FROM outreach_messages WHERE status = 'FAILED'").fetchall()
        campaign = con.execute("SELECT failed, status FROM email_campaigns WHERE id = 7").fetchone()
    assert [r[0] for r in left] == ["other@bakers.example"]  # never sent: the failure stays
    assert tuple(campaign) == (1, "FAILED")


def test_follow_up_is_a_short_note_in_the_first_thread(tmp_path, monkeypatch):
    from lead_engine import campaigns, emailer, storage
    from lead_engine.messaging import log_message
    from lead_engine.models import Lead

    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "t.db")
    storage.init_storage()
    from lead_engine.whatsapp_storage import init_whatsapp_storage

    init_whatsapp_storage()
    lead_id = storage.upsert_lead(Lead(business_name="Thread Bakers", city="Agra, Uttar Pradesh, India",
                                       category="bakery", email="owner@threadbakers.example"))
    log_message(lead_id, "EMAIL", "bakery", "owner@threadbakers.example", "Better sugar for better bakes",
                "b", "SENT", provider_id="<first@dhampurgreen.com>", sender="care")
    sent = []

    class FakeMailer:
        def send(self, msg, lead_id=None):
            sent.append(msg)
            return {"status": "MOCK", "provider_id": msg["Message-ID"]}

    sender = campaigns._EmailSender.__new__(campaigns._EmailSender)
    sender.created_by, sender._mailers = None, {}
    monkeypatch.setattr(sender, "_mailer", lambda account: FakeMailer())
    sender.send(storage.get_lead_by_id(lead_id), "owner@threadbakers.example", None, follow_up=True, mailbox="care")
    msg = sent[0]
    assert msg["Subject"] == "Re: Better sugar for better bakes"
    assert msg["In-Reply-To"] == "<first@dhampurgreen.com>" and msg["References"] == "<first@dhampurgreen.com>"
    text = msg.get_content()
    assert "PRICE or SAMPLE" in text and "Thread Bakers" in text and "Warm regards" in text
    assert not msg.is_multipart()  # plain note: no banner, no second pitch
    assert emailer.build_reply_message("a@b.example", "Re: x", "t")["Subject"] == "Re: x"
