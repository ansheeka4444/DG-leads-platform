from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, outreach, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "outreach.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()

    ids = {}
    for name, phone, email, website, tier in [
        ("Phone Only Sweets", "9000000001", "", "", "HIGH"),
        ("Full Contact Traders", "9000000002", "buy@traders.example", "https://traders.example", "MEDIUM"),
        ("No Contact Bakery", "", "", "", "HIGH"),
    ]:
        ids[name] = storage.upsert_lead(Lead(
            business_name=name, city="Patna, Bihar, India", category="bakery",
            phone=phone, email=email, website=website, buyer_fit_tier=tier,
            buyer_fit_score=80 if tier == "HIGH" else 50,
        ))

    with TestClient(api.app) as test_client:
        test_client.ids = ids
        yield test_client


def names(response):
    assert response.status_code == 200, response.text
    return [item["business_name"] for item in response.json()["items"]]


def test_reach_sort_and_score(client):
    ordered = names(client.get("/leads", params={"sort": "reach"}))
    assert ordered == ["Full Contact Traders", "Phone Only Sweets", "No Contact Bakery"]

    item = client.get("/leads", params={"sort": "reach"}).json()["items"][0]
    assert item["reach_score"] == 65  # phone 25 + WhatsApp 10 + email 25 + website 5
    assert item["reach_channels"] == ["phone", "whatsapp", "email", "website"]
    assert item["whatsapp_number"] == "919000000002"
    assert item["outreach_status"] == "TO_APPROACH"


def test_decision_maker_raises_reachability(client):
    lead_id = client.ids["No Contact Bakery"]
    response = client.patch(f"/leads/{lead_id}/outreach", json={
        "contact_person": "Ramesh Gupta", "designation": "Purchase Manager", "contact_phone": "9123456789",
    })
    assert response.status_code == 200
    assert response.json()["outreach"]["designation"] == "Purchase Manager"

    lead = client.get(f"/leads/{lead_id}").json()
    # contact phone 25 + WhatsApp 10 + decision maker 15 + purchase designation 15
    assert lead["reach_score"] == 65
    assert "decision_maker" in lead["reach_channels"]
    # Ties on reach (65 each) are broken by buyer fit: the hot bakery now leads.
    assert names(client.get("/leads", params={"sort": "reach"}))[:2] == ["No Contact Bakery", "Full Contact Traders"]


def test_pipeline_flow_and_stage_filters(client):
    sweets = client.ids["Phone Only Sweets"]
    traders = client.ids["Full Contact Traders"]
    follow_up = (date.today() + timedelta(days=2)).isoformat()

    r = client.post(f"/leads/{sweets}/activities", json={
        "activity_type": "APPROACH", "channel": "CALL", "notes": "Spoke to the owner", "created_by": "Amit",
    })
    assert r.status_code == 201
    assert r.json()["outreach"]["status"] == "APPROACHED"
    assert r.json()["outreach"]["approach_count"] == 1

    client.post(f"/leads/{traders}/activities", json={"activity_type": "APPROACH", "channel": "EMAIL"})
    r = client.post(f"/leads/{traders}/activities", json={
        "activity_type": "RESPONSE", "channel": "EMAIL", "outcome": "INTERESTED",
        "notes": "Wants a quote for 5 tonnes of sulphur-free sugar", "next_follow_up": follow_up,
    })
    state = r.json()["outreach"]
    assert state["status"] == "REVERTED" and state["outcome"] == "INTERESTED"
    assert state["next_follow_up"] == follow_up
    assert [a["activity_type"] for a in r.json()["activities"]] == ["RESPONSE", "APPROACH"]

    # A response without an outcome is rejected.
    assert client.post(f"/leads/{sweets}/activities", json={"activity_type": "RESPONSE"}).status_code == 422

    assert names(client.get("/leads", params={"stage": "TO_APPROACH"})) == ["No Contact Bakery"]
    assert names(client.get("/leads", params={"stage": "APPROACHED"})) == ["Phone Only Sweets"]
    assert names(client.get("/leads", params={"stage": "REVERTED", "outcome": "INTERESTED"})) == ["Full Contact Traders"]
    assert client.get("/leads", params={"stage": "TO_APPROACH"}).json()["total"] == 1
    assert names(client.get("/leads", params={"sort": "followup"}))[0] == "Full Contact Traders"

    summary = client.get("/portfolio/summary").json()
    # The untouched lead has no contact at all, so it is outside the pipeline.
    assert summary["stages"] == {"TO_APPROACH": 0, "APPROACHED": 1, "REVERTED": 1}
    assert summary["unreachable_leads"] == 1
    assert summary["total_leads"] == 3
    assert summary["outcomes"]["INTERESTED"] == 1
    assert summary["response_rate"] == 50.0
    assert summary["hot_reachable_to_approach"] == 0  # the only untouched hot lead has no contact
    # The approached lead got an automatic follow-up too (FOLLOW_UP_DAYS).
    assert {f["business_name"] for f in summary["follow_ups"]} == {"Full Contact Traders", "Phone Only Sweets"}
    assert summary["recent_activity"][0]["notes"].startswith("Wants a quote")
    assert summary["recent_activity"][0]["city_name"] == "Patna"
    assert summary["channels"][0]["total"] == 1
    assert sum(day["APPROACH"] for day in summary["timeline"]) == 2


def test_closing_outcome_clears_follow_up_and_manual_reset(client):
    lead_id = client.ids["Phone Only Sweets"]
    client.post(f"/leads/{lead_id}/activities", json={
        "activity_type": "NOTE", "notes": "Call after Diwali", "next_follow_up": date.today().isoformat(),
    })
    state = client.post(f"/leads/{lead_id}/activities", json={
        "activity_type": "RESPONSE", "channel": "CALL", "outcome": "CONVERTED", "notes": "First order placed",
    }).json()["outreach"]
    assert state["outcome"] == "CONVERTED" and state["next_follow_up"] is None

    reset = client.patch(f"/leads/{lead_id}/outreach", json={"status": "TO_APPROACH"}).json()
    assert reset["outreach"]["status"] == "TO_APPROACH"
    assert reset["outreach"]["outcome"] is None
    assert reset["activities"][0]["notes"] == "Stage changed to To Approach"


def test_unknown_lead_and_invalid_values(client):
    assert client.get("/leads/999999/outreach").status_code == 404
    assert client.post("/leads/999999/activities", json={"activity_type": "NOTE"}).status_code == 404
    lead_id = client.ids["Phone Only Sweets"]
    assert client.post(f"/leads/{lead_id}/activities", json={"activity_type": "APPROACH", "channel": "FAX"}).status_code == 422
    with pytest.raises(ValueError):
        outreach.update_outreach(lead_id, status="DONE")


def test_export_includes_outreach_columns(client):
    lead_id = client.ids["Full Contact Traders"]
    client.post(f"/leads/{lead_id}/activities", json={"activity_type": "APPROACH", "channel": "VISIT"})
    body = client.get("/leads/export.csv", params={"stage": "APPROACHED"}).content.decode("utf-8-sig")
    header, row = body.splitlines()[:2]
    assert "outreach_status" in header and "reach_score" in header
    assert "APPROACHED" in row and "Full Contact Traders" in row


def test_approachable_filter(client):
    assert names(client.get("/leads", params={"reachable": "true", "sort": "name"})) == [
        "Full Contact Traders", "Phone Only Sweets",
    ]
    assert names(client.get("/leads", params={"reachable": "false"})) == ["No Contact Bakery"]
    facets = client.get("/leads/facets", params={"reachable": "true"}).json()
    assert facets["segments"]["B2B"]["total"] == 2

    # A decision-maker contact recorded by the team makes the lead approachable.
    lead_id = client.ids["No Contact Bakery"]
    client.patch(f"/leads/{lead_id}/outreach", json={"contact_email": "owner@bakery.example"})
    assert client.get("/leads", params={"reachable": "true"}).json()["total"] == 3
    assert client.get("/portfolio/summary").json()["approachable_to_approach"] == 3


def test_whatsapp_number_detection():
    from lead_engine.segments import whatsapp_number

    assert whatsapp_number("+91 93421 02040") == "919342102040"
    assert whatsapp_number("9123456789") == "919123456789"
    assert whatsapp_number("+91 80 2345 6789") == ""  # Bengaluru landline
    assert whatsapp_number("") == ""
    assert whatsapp_number("not a number") == ""
