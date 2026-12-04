import email
import smtplib

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import campaigns, discovery_state, emailer, message_templates, outreach, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.fixture(autouse=True)
def _business_type_templates(monkeypatch):
    """These tests cover the business-type templates (personas are tested in test_personas.py)."""
    monkeypatch.setenv("OUTREACH_PERSONAS", "0")


class FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout=None):
        self.logins = 0
        self.sent = []
        self.fail = False
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        self.logins += 1

    def send_message(self, msg, to_addrs=None):
        if FakeSMTP.fail:
            raise smtplib.SMTPRecipientsRefused({to_addrs[0]: (550, b"rejected")})
        self.sent.append(msg)


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "campaigns.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setattr(emailer, "OUTBOX_DIR", tmp_path / "outbox")
    monkeypatch.setattr(message_templates, "BANNER_DIR", tmp_path / "banners")
    monkeypatch.setattr(campaigns, "_launch", lambda target: target())  # run synchronously
    monkeypatch.setattr(campaigns, "_sleep", lambda seconds: None)
    monkeypatch.setenv("WHATSAPP_MODE", "mock")  # never pick up a real provider from .env
    for var in ("EMAIL_MODE", "SMTP_USERNAME", "SMTP_PASSWORD", "EMAIL_BCC", "EMAIL_DAILY_LIMIT"):
        monkeypatch.delenv(var, raising=False)
    FakeSMTP.instances = []
    FakeSMTP.fail = False
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()

    def lead(name, category, email="", phone="", fit=50):
        return storage.upsert_lead(Lead(business_name=name, city="Agra, Uttar Pradesh, India", category=category,
                                        email=email, phone=phone, buyer_fit_score=fit, buyer_fit_tier="MEDIUM"))

    ids = {
        "a": lead("Agra Bakers", "bakery", "orders@agrabakers.example", fit=90),
        "b": lead("Bake House", "bakery", "hello@bakehouse.example", fit=80),
        "c": lead("Cake Corner", "bakery", phone="+919000000003", fit=70),            # no email
        "d": lead("Delhi Sweets", "confectionery", "sales@delhisweets.example", fit=60),
        "e": lead("Elite Hotel", "hotel", "orders@agrabakers.example", fit=20),       # same email as a
        "f": lead("Fresh Bakery", "bakery", "fresh@bakery.example", fit=40),          # not interested
    }
    outreach.record_activity(ids["f"], "RESPONSE", channel="CALL", outcome="NOT_INTERESTED")

    with TestClient(api.app) as test_client:
        test_client.ids = ids
        test_client.tmp = tmp_path
        yield test_client


def use_smtp(monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_USERNAME", "care@dhampurgreen.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeSMTP)


def test_preview_counts_and_skips(client):
    bakery = client.post("/campaigns/preview", json={"filters": {"audience": "bakery"}}).json()
    assert bakery["matching"] == 4
    assert bakery["will_send"] == 2
    assert bakery["skipped"]["no_email"] == 1
    assert bakery["skipped"]["closed"] == 1
    assert [a["audience"] for a in bakery["by_audience"]] == ["bakery"]
    assert bakery["by_audience"][0]["subject"] == "Better sugar for better bakes | Dhampur Green"

    everyone = client.post("/campaigns/preview", json={"filters": {}}).json()
    assert everyone["will_send"] == 3
    assert everyone["skipped"]["duplicate_email"] == 1
    assert {a["audience"]: a["count"] for a in everyone["by_audience"]} == {"bakery": 2, "confectioners": 1}
    assert everyone["mode"] == "mock" and everyone["estimated_minutes"] == 0


def test_mock_campaign_uses_each_business_type_template(client):
    r = client.post("/campaigns", json={"filters": {}, "created_by": "Amit"})
    assert r.status_code == 202, r.text
    campaign = client.get(f"/campaigns/{r.json()['id']}").json()
    assert campaign["status"] == "COMPLETED"
    assert (campaign["total"], campaign["sent"], campaign["failed"]) == (3, 3, 0)
    assert "test messages (not delivered)" in campaign["message"]

    subjects = sorted(
        email.message_from_bytes(path.read_bytes())["Subject"] for path in (client.tmp / "outbox").glob("*.eml")
    )
    assert subjects == [
        "Better sugar for better bakes | Dhampur Green",
        "Better sugar for better bakes | Dhampur Green",
        "Sugar and gur you can rely on for your mithai | Dhampur Green",
    ]
    # Test mode never moves leads to Approached.
    assert client.get("/portfolio/summary").json()["stages"]["APPROACHED"] == 0


def test_smtp_campaign_moves_leads_to_approached(client, monkeypatch):
    use_smtp(monkeypatch)
    preview = client.post("/campaigns/preview", json={"filters": {}}).json()
    assert preview["estimated_minutes"] == 1  # 3 emails x 3 s

    r = client.post("/campaigns", json={"filters": {}, "created_by": "Amit"})
    campaign = client.get(f"/campaigns/{r.json()['id']}").json()
    assert campaign["status"] == "COMPLETED" and campaign["sent"] == 3
    assert len(FakeSMTP.instances) == 1 and FakeSMTP.instances[0].logins == 1   # one login for the batch
    assert len(FakeSMTP.instances[0].sent) == 3

    summary = client.get("/portfolio/summary").json()
    assert summary["stages"]["APPROACHED"] == 4  # + the lead sharing an emailed address (one email reached it)
    approached = client.get("/leads", params={"stage": "APPROACHED", "sort": "name"}).json()["items"]
    assert [l["business_name"] for l in approached] == ["Agra Bakers", "Bake House", "Delhi Sweets", "Elite Hotel"]
    history = client.get(f"/leads/{client.ids['a']}/outreach").json()["activities"]
    assert history[0]["channel"] == "EMAIL" and f"campaign #{campaign['id']}" in history[0]["notes"]

    # Running it again skips everyone already emailed - including Elite Hotel,
    # whose address (shared with Agra Bakers) already received the email.
    again = client.post("/campaigns/preview", json={"filters": {}}).json()
    assert again["will_send"] == 0 and again["skipped"]["already_emailed"] == 4
    blocked = client.post("/campaigns", json={"filters": {}})
    assert blocked.status_code == 422 and "Nothing to send" in blocked.json()["detail"]


def test_daily_limit_caps_the_campaign(client, monkeypatch):
    use_smtp(monkeypatch)
    monkeypatch.setenv("EMAIL_DAILY_LIMIT", "2")
    preview = client.post("/campaigns/preview", json={"filters": {}}).json()
    assert preview["will_send"] == 2 and preview["skipped"]["over_daily_limit"] == 1
    r = client.post("/campaigns", json={"filters": {}})
    assert client.get(f"/campaigns/{r.json()['id']}").json()["sent"] == 2
    assert client.post("/campaigns/preview", json={"filters": {}}).json()["daily"]["remaining"] == 0


def test_repeated_failures_stop_the_campaign(client, monkeypatch):
    use_smtp(monkeypatch)
    monkeypatch.setattr(campaigns, "MAX_CONSECUTIVE_FAILURES", 2)
    FakeSMTP.fail = True
    r = client.post("/campaigns", json={"filters": {}})
    campaign = client.get(f"/campaigns/{r.json()['id']}").json()
    assert campaign["status"] == "FAILED" and campaign["failed"] == 2 and campaign["sent"] == 0
    assert "failures in a row" in campaign["message"]
    assert client.get("/portfolio/summary").json()["stages"]["APPROACHED"] == 0
    statuses = [m["status"] for m in client.get(f"/leads/{client.ids['a']}/messages").json()["items"]]
    assert statuses == ["FAILED"]


def test_cancel_stops_after_current_email(client, monkeypatch):
    use_smtp(monkeypatch)

    def cancel_on_first_pause(seconds):
        campaigns.cancel_campaign(campaigns.list_campaigns(1)[0]["id"])

    monkeypatch.setattr(campaigns, "_sleep", cancel_on_first_pause)
    r = client.post("/campaigns", json={"filters": {}})
    campaign = client.get(f"/campaigns/{r.json()['id']}").json()
    assert campaign["status"] == "CANCELLED" and campaign["sent"] == 1
    assert "2 not sent" in campaign["message"]


def test_one_campaign_at_a_time_and_restart_cleanup(client, monkeypatch):
    monkeypatch.setattr(campaigns, "_launch", lambda target: None)  # stays QUEUED
    first = client.post("/campaigns", json={"filters": {"audience": "bakery"}})
    assert first.status_code == 202 and first.json()["status"] == "QUEUED"
    assert client.post("/campaigns", json={"filters": {}}).status_code == 409

    campaigns.mark_interrupted()
    assert client.get(f"/campaigns/{first.json()['id']}").json()["status"] == "INTERRUPTED"
    assert client.get("/campaigns").json()["items"][0]["id"] == first.json()["id"]


def test_smtp_not_configured_blocks_campaign(client, monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    r = client.post("/campaigns", json={"filters": {}})
    assert r.status_code == 503 and "not connected" in r.json()["detail"]


@pytest.fixture
def whatsapp_leads(client):
    from lead_engine.whatsapp_storage import set_lead_consent

    def lead(name, category, phone):
        return storage.upsert_lead(Lead(business_name=name, city="Agra, Uttar Pradesh, India", category=category,
                                        phone=phone, buyer_fit_score=60, buyer_fit_tier="MEDIUM"))

    ids = {
        "opted_bakery": lead("WA Bakery", "bakery", "+919811100001"),
        "opted_sweets": lead("WA Sweets", "confectionery", "+919811100002"),
        "no_consent": lead("WA No Consent", "bakery", "+919811100003"),
        "landline": lead("WA Landline", "bakery", "+91 80 2345 6789"),
    }
    for key in ("opted_bakery", "opted_sweets"):
        set_lead_consent(ids[key], "OPTED_IN", "Website form", "Form #123")
    return ids


def test_whatsapp_preview_requires_opt_in(client, whatsapp_leads):
    p = client.post("/campaigns/preview", json={"filters": {"search": "WA "}, "channel": "whatsapp"}).json()
    assert p["channel"] == "whatsapp" and p["mode"] == "mock" and p["live"] is False
    assert p["will_send"] == 2
    assert p["skipped"]["no_consent"] == 1 and p["skipped"]["no_whatsapp"] == 1
    assert {a["audience"] for a in p["by_audience"]} == {"bakery", "confectioners"}


def test_whatsapp_mock_campaign_sends_nothing(client, whatsapp_leads):
    r = client.post("/campaigns", json={"filters": {"search": "WA "}, "channel": "whatsapp"})
    assert r.status_code == 202, r.text
    c = client.get(f"/campaigns/{r.json()['id']}").json()
    assert c["channel"] == "whatsapp" and c["status"] == "COMPLETED" and c["sent"] == 2
    assert "not delivered" in c["message"]
    assert client.get("/portfolio/summary").json()["stages"]["APPROACHED"] == 0


def test_whatsapp_live_campaign_moves_leads_to_approached(client, whatsapp_leads, monkeypatch):
    from lead_engine import whatsapp

    uploads, sends = [], []
    monkeypatch.setattr(whatsapp, "get_provider_status", lambda: {"mode": "real", "ready": True, "message": "ready"})
    monkeypatch.setattr(whatsapp, "upload_media", lambda path: uploads.append(path) or {"media_id": f"media-{len(uploads)}"})
    monkeypatch.setattr(whatsapp, "send_image_template",
                        lambda phone, media_id: sends.append((phone, media_id)) or {"status": "SENT", "provider_message_id": "wamid.1"})

    r = client.post("/campaigns", json={"filters": {"search": "WA "}, "channel": "whatsapp", "created_by": "Amit"})
    c = client.get(f"/campaigns/{r.json()['id']}").json()
    assert c["status"] == "COMPLETED" and c["sent"] == 2 and c["live"] is True
    assert len(uploads) == 2  # one banner upload per business type
    assert sorted(p for p, _ in sends) == ["919811100001", "919811100002"]
    approached = client.get("/leads", params={"stage": "APPROACHED"}).json()["items"]
    assert {l["business_name"] for l in approached} == {"WA Bakery", "WA Sweets"}
    activity = client.get(f"/leads/{whatsapp_leads['opted_bakery']}/outreach").json()["activities"][0]
    assert activity["channel"] == "WHATSAPP" and "campaign #" in activity["notes"]

    again = client.post("/campaigns/preview", json={"filters": {"search": "WA "}, "channel": "whatsapp"}).json()
    assert again["will_send"] == 0 and again["skipped"]["already_messaged"] == 2


def test_social_channel_can_be_logged(client):
    r = client.post(f"/leads/{client.ids['a']}/activities", json={"activity_type": "APPROACH", "channel": "SOCIAL", "notes": "Instagram DM"})
    assert r.status_code == 201 and r.json()["outreach"]["status"] == "APPROACHED"
