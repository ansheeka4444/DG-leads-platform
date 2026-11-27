from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, inbound, indiamart, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


INDIAMART_ROW = {
    "UNIQUE_QUERY_ID": "2468013579", "QUERY_TYPE": "B", "QUERY_TIME": "2026-11-27 10:15:00",
    "SENDER_NAME": "Ramesh Gupta", "SENDER_MOBILE": "+91-9876501234", "SENDER_EMAIL": "ramesh@guptasweets.example",
    "SUBJECT": "Requirement for Sulphurless Sugar", "SENDER_COMPANY": "Gupta Sweets & Namkeen",
    "SENDER_ADDRESS": "Sadar Bazar", "SENDER_CITY": "Meerut", "SENDER_STATE": "Uttar Pradesh", "SENDER_PINCODE": "250002",
    "SENDER_COUNTRY_ISO": "IN", "QUERY_PRODUCT_NAME": "Sulphurless Sugar",
    "QUERY_MESSAGE": "Need 2 tonnes monthly. Please share best price.", "QUERY_MCAT_NAME": "Sugar",
}

GOOGLE_ADS = {
    "lead_id": "TeSter-123", "api_version": "1.0", "form_id": 40000000000, "campaign_id": 12345,
    "google_key": "secret-token", "is_test": False,
    "user_column_data": [
        {"column_id": "FULL_NAME", "string_value": "Neha Sharma", "column_name": "Full Name"},
        {"column_id": "PHONE_NUMBER", "string_value": "+919812345670"},
        {"column_id": "EMAIL", "string_value": "neha@cakecraft.example"},
        {"column_id": "COMPANY_NAME", "string_value": "Cake Craft Bakers"},
        {"column_id": "CITY", "string_value": "Jaipur"},
        {"column_name": "Monthly requirement", "string_value": "500 kg brown sugar"},
    ],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "inbound.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setenv("INBOUND_TOKEN", "secret-token")
    monkeypatch.delenv("INDIAMART_CRM_KEY", raising=False)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()
    with TestClient(api.app) as test_client:
        yield test_client


def test_parse_formats():
    im = inbound.parse_payload({"CODE": 200, "STATUS": "SUCCESS", "RESPONSE": [INDIAMART_ROW]})[0]
    assert im["source"] == "IndiaMART" and im["external_id"] == "2468013579"
    assert im["company"] == "Gupta Sweets & Namkeen" and im["phone"] == "+91-9876501234"
    assert im["message"].startswith("IndiaMART buy lead.")

    push = inbound.parse_payload({"CODE": 200, "RESPONSE": INDIAMART_ROW})
    assert push[0]["external_id"] == "2468013579"

    ga = inbound.parse_payload(GOOGLE_ADS)[0]
    assert ga["source"] == "Google Ads" and ga["name"] == "Neha Sharma" and ga["company"] == "Cake Craft Bakers"
    assert "Monthly Requirement: 500 kg brown sugar" in ga["message"]

    generic = inbound.parse_payload({"Name": "Ali", "Mobile": "9000011111", "Business_Name": "Ali Caterers", "City": "Lucknow"})[0]
    assert generic["source"] == "Website" and generic["company"] == "Ali Caterers" and generic["phone"] == "9000011111"


def test_webhook_creates_hot_lead_with_follow_up_today(client):
    assert client.post("/inbound/leads", json=GOOGLE_ADS | {"google_key": "wrong"}).status_code == 401
    r = client.post("/inbound/leads", json=GOOGLE_ADS)
    assert r.status_code == 201, r.text
    assert r.json()["created"] == 1

    lead = client.get("/leads", params={"origin": "inbound"}).json()["items"][0]
    assert lead["business_name"] == "Cake Craft Bakers"
    assert lead["source_name"] == "Google Ads"
    assert lead["buyer_fit_tier"] == "HIGH" and lead["buyer_fit_score"] >= 85
    assert lead["buyer_fit_reasons"][0] == "Inbound enquiry via Google Ads"
    assert lead["audience"] == "bakery"
    assert lead["contact_person"] == "Neha Sharma"
    assert lead["next_follow_up"] == date.today().isoformat()
    assert lead["city_name"] == "Jaipur"

    # The same Google lead id is ignored the second time.
    again = client.post("/inbound/leads", json=GOOGLE_ADS).json()
    assert again["duplicates"] == 1 and again["created"] == 0
    assert client.get("/leads").json()["total"] == 1

    summary = client.get("/portfolio/summary").json()
    assert summary["due_today"] == 1
    assert summary["recent_activity"][0]["notes"].startswith("Inbound enquiry via Google Ads")


def test_form_post_with_token_header(client):
    r = client.post("/inbound/leads", data={"name": "Ali", "phone": "9000011111", "company": "Ali Caterers",
                                            "city": "lucknow", "state": "uttar pradesh", "message": "Need jaggery"},
                    headers={"X-Inbound-Token": "secret-token"})
    assert r.status_code == 201, r.text
    lead = client.get("/leads").json()["items"][0]
    assert lead["city"] == "Lucknow, Uttar Pradesh, India" and lead["audience"] == "caterers"
    assert lead["source_name"] == "Website"


def test_enquiry_from_existing_lead_is_merged(client):
    lead_id = storage.upsert_lead(Lead(business_name="Gupta Sweets", city="Meerut, Uttar Pradesh, India",
                                       category="confectionery", phone="+91 98765 01234", osm_id="node:9"))
    result = inbound.ingest({"RESPONSE": [INDIAMART_ROW]})
    assert result["merged"] == 1 and result["created"] == 0
    lead = storage.get_lead_by_id(lead_id)
    assert lead["source_name"] == "IndiaMART"
    assert lead["email"] == "ramesh@guptasweets.example"   # filled in
    assert lead["buyer_fit_tier"] == "HIGH"
    assert lead["contact_person"] == "Ramesh Gupta"
    assert storage.count_leads() == 1


def test_manual_lead_and_validation(client):
    r = client.post("/leads/manual", json={
        "business_name": "Sharma Bakers", "contact_name": "Vikas Sharma", "phone": "9123456780",
        "city": "Dhampur", "state": "Uttar Pradesh", "audience": "bakery", "source": "Exhibition",
        "message": "Met at the bakery expo",
    })
    assert r.status_code == 201, r.text
    lead = r.json()["lead"]
    assert lead["source_name"] == "Exhibition" and lead["category"] == "bakery"
    assert lead["state_name"] == "Uttar Pradesh"
    assert client.post("/leads/manual", json={"business_name": "No contact"}).status_code == 422


def test_webhook_requires_configured_token(client, monkeypatch):
    monkeypatch.delenv("INBOUND_TOKEN")
    assert client.post("/inbound/leads", json={"name": "x", "phone": "9000000000"}).status_code == 503


def test_indiamart_sync(client, monkeypatch):
    calls = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
        def raise_for_status(self):
            pass
        def json(self):
            return self.payload

    def fake_get(url, params=None, timeout=None):
        calls.append(params)
        if len(calls) == 1:
            return FakeResponse({"CODE": 200, "STATUS": "SUCCESS", "TOTAL_RECORDS": 1, "RESPONSE": [INDIAMART_ROW]})
        return FakeResponse({"CODE": 204, "STATUS": "FAILURE", "MESSAGE": "There are no leads in the given time duration."})

    monkeypatch.setattr(indiamart.requests, "get", fake_get)
    assert indiamart.sync()["status"] == "NOT_CONFIGURED"

    monkeypatch.setenv("INDIAMART_CRM_KEY", "test-key")
    now = datetime(2026, 11, 27, 6, 0, tzinfo=timezone.utc)
    first = indiamart.sync(now=now)
    assert first["status"] == "OK" and first["created"] == 1
    assert calls[0]["glusr_crm_key"] == "test-key"
    assert calls[0]["start_time"] == "20-Nov-2026 11:30:00"   # 7-day lookback, in IST
    assert calls[0]["end_time"] == "27-Nov-2026 11:30:00"

    # Within 5 minutes IndiaMART must not be called again.
    assert indiamart.sync(now=now + timedelta(minutes=2))["status"] == "WAIT"
    later = indiamart.sync(now=now + timedelta(minutes=20))
    assert later["status"] == "OK" and later["created"] == 0
    assert calls[1]["start_time"] == "27-Nov-2026 11:30:00"

    status = client.get("/outreach/status").json()["indiamart"]
    assert status["configured"] is True and status["last_result"]["status"] == "OK"
    lead = client.get("/leads", params={"origin": "inbound"}).json()["items"][0]
    assert lead["business_name"] == "Gupta Sweets & Namkeen" and lead["audience"] == "confectioners"


def test_website_form_redirect_and_honeypot(client):
    r = client.post("/inbound/leads?token=secret-token", data={
        "company": "Form Bakery", "phone": "9000022222", "redirect": "https://dhampurgreen.com/thank-you",
    }, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "https://dhampurgreen.com/thank-you"
    assert client.get("/leads").json()["total"] == 1

    spam = client.post("/inbound/leads?token=secret-token", data={"company": "Bot", "phone": "9000033333", "website_url": "http://spam"})
    assert spam.json()["created"] == 0
    assert client.get("/leads").json()["total"] == 1
