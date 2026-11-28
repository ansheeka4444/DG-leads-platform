"""RocketReach decision makers: ranking, verified emails only, applying to leads."""

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, rocketreach as rr, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


def test_title_rank_prefers_purchase_heads():
    assert rr.title_rank("Purchase Manager") > rr.title_rank("Owner") > rr.title_rank("Director") > rr.title_rank("Chef")


def test_company_name_strips_branch_and_suffix():
    assert rr.company_name({"business_name": "Adyar Ananda Bhavan - T Nagar"}) == "Adyar Ananda Bhavan"
    assert rr.company_name({"business_name": "Hagg Foods Pvt Ltd"}) == "Hagg Foods"


def test_best_email_rejects_invalid():
    bad = {"emails": [{"email": "x@kb.in", "grade": "F", "smtp_valid": "invalid", "type": "professional"}]}
    assert rr.best_email(bad) == ("", "", 1)
    good = {"emails": [
        {"email": "me@gmail.com", "grade": "A", "smtp_valid": "valid", "type": "personal"},
        {"email": "buy@kb.in", "grade": "A", "smtp_valid": "valid", "type": "professional"},
    ]}
    assert rr.best_email(good)[0] == "buy@kb.in"


class Resp:
    def __init__(self, payload, status=200):
        self.payload, self.status_code, self.text, self.headers = payload, status, str(payload), {}

    def json(self):
        return self.payload


class FakeRR:
    def __init__(self):
        self.calls = []

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        self.calls.append((method, url.rsplit("/", 2)[-2:], json, params))
        if url.endswith("/person/search"):
            return Resp({"profiles": [
                {"id": 1, "name": "Ravi Owner", "current_title": "Owner", "current_employer": "Karachi Bakery",
                 "location": "Hyderabad, IN", "linkedin_url": "https://linkedin.com/in/ravi"},
                {"id": 2, "name": "Asha Buyer", "current_title": "Purchase Executive", "current_employer": "Karachi Bakery - India",
                 "location": "Hyderabad, IN", "linkedin_url": "https://linkedin.com/in/asha"},
                {"id": 3, "name": "Other Person", "current_title": "Director", "current_employer": "Lahore Sweets",
                 "location": "Delhi, IN", "linkedin_url": None},
            ]})
        if url.endswith("/person/lookup"):
            if params["id"] == 2:
                return Resp({"status": "complete", "emails": [
                    {"email": "asha@karachibakery.com", "grade": "A", "smtp_valid": "valid", "type": "professional"}],
                    "phones": [{"number": "+91 98480 12345"}]})
            return Resp({"status": "complete", "emails": [{"email": "r@kb.in", "grade": "F", "smtp_valid": "invalid"}]})
        return Resp({"credit_usage": [], "rate_limits": []})


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "rr_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setenv("ROCKETREACH_API_KEY", "test")
    fake = FakeRR()
    monkeypatch.setattr(rr.requests, "request", fake.request)
    monkeypatch.setattr(rr.requests, "Session", lambda: fake)
    storage.init_storage()
    init_whatsapp_storage()
    storage.upsert_lead(Lead(business_name="Karachi Bakery - Banjara Hills", city="Hyderabad, Telangana, India",
                             category="bakery", buyer_fit_score=80, buyer_fit_tier="HIGH"))
    with TestClient(api.app) as test_client:
        test_client.fake = fake
        yield test_client


def test_find_decision_makers_applies_best_verified_contact(client):
    r = client.post("/leads/1/decision-makers", json={"lookups": 1})
    assert r.status_code == 200, r.text
    people = r.json()["people"]
    assert [p["name"] for p in people] == ["Asha Buyer", "Ravi Owner"]  # other company dropped, buyer first
    assert people[0]["email"] == "asha@karachibakery.com"
    search = next(c for c in client.fake.calls if c[1][-1] == "search")
    assert search[2]["query"]["current_employer"] == ["Karachi Bakery"]

    lead = client.get("/leads/1").json()
    assert lead["contact_person"] == "Asha Buyer" and lead["designation"] == "Purchase Executive"
    assert lead["contact_email"] == "asha@karachibakery.com"
    assert "decision_maker" in lead["reach_channels"]


def test_invalid_email_is_not_applied(client):
    client.post("/leads/1/decision-makers", json={"lookups": 0})
    owner = next(p for p in client.get("/leads/1/decision-makers").json()["items"] if p["name"] == "Ravi Owner")
    result = client.post(f"/decision-makers/{owner['id']}/lookup").json()
    assert result == {"email": "", "grade": "", "invalid_emails": 1, "phone": ""}
    assert client.get("/leads/1").json()["contact_email"] is None


def test_bulk_run_one_per_chain(client, monkeypatch):
    monkeypatch.setattr(rr.time, "sleep", lambda s: None)
    storage.refresh_size_scores()
    with storage.get_connection() as con:
        con.execute("UPDATE contact_recovery SET size_score = 70")
        con.commit()
    result = rr.run_big_buyers(limit=5)
    assert result["companies"] == 1 and result["with_email"] == 1
    assert rr.big_buyer_targets(5) == []  # already searched
