import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import storage, discovery_state
from lead_engine.models import Lead
from lead_engine.segments import classify_segment, parse_city, parse_state
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.mark.parametrize("category,expected", [
    ("supermarket", "B2C"),
    ("Convenience", "B2C"),
    ("department store", "B2C"),
    ("restaurant", "B2B"),
    ("bakery", "B2B"),
    ("wholesale", "B2B"),
    ("", "B2B"),
    (None, "B2B"),
])
def test_classify_segment(category, expected):
    assert classify_segment(category) == expected


@pytest.mark.parametrize("location,city,state", [
    ("Guwahati, Assam, India", "Guwahati", "Assam"),
    ("Dhampur, Bijnor, Uttar Pradesh, India", "Dhampur", "Uttar Pradesh"),
    ("Dhampur, Bijnor, uttar pradesh", "Dhampur", "Uttar Pradesh"),
    ("Lucknow", "Lucknow", ""),
    ("", "", ""),
    (None, "", ""),
])
def test_parse_location(location, city, state):
    assert parse_city(location) == city
    assert parse_state(location) == state


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "segments_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()

    leads = [
        ("Patna Sweets", "Patna, Bihar, India", "confectionery", "9000000001", 80, "HIGH"),
        ("Gaya Hotel", "Gaya, Bihar, India", "hotel", "", 40, "MEDIUM"),
        ("Patna Mart", "Patna, Bihar, India", "supermarket", "9000000002", 10, "LOW"),
        ("Guwahati Mart", "Guwahati, Assam, India", "supermarket", "", 10, "LOW"),
        ("Dhampur Bakery", "Dhampur, Bijnor, Uttar Pradesh, India", "bakery", "", 50, "MEDIUM"),
    ]
    for name, city, category, phone, fit, tier in leads:
        storage.upsert_lead(Lead(
            business_name=name, city=city, category=category, phone=phone,
            buyer_fit_score=fit, buyer_fit_tier=tier,
        ))

    with TestClient(api.app) as test_client:
        yield test_client


def names(response):
    assert response.status_code == 200
    return sorted(item["business_name"] for item in response.json()["items"])


def test_leads_include_derived_fields(client):
    item = client.get("/leads", params={"search": "Dhampur"}).json()["items"][0]
    assert item["segment"] == "B2B"
    assert item["city_name"] == "Dhampur"
    assert item["state_name"] == "Uttar Pradesh"


def test_segment_state_city_filters(client):
    assert names(client.get("/leads", params={"segment": "B2C"})) == [
        "Guwahati Mart", "Patna Mart",
    ]
    assert names(client.get("/leads", params={"segment": "B2B", "state": "bihar"})) == [
        "Gaya Hotel", "Patna Sweets",
    ]
    response = client.get("/leads", params={"state": "Bihar", "city_name": "Patna"})
    assert names(response) == ["Patna Mart", "Patna Sweets"]
    assert response.json()["total"] == 2
    assert names(client.get("/leads", params={"min_buyer_fit": 50})) == [
        "Dhampur Bakery", "Patna Sweets",
    ]


def test_invalid_segment_returns_422(client):
    assert client.get("/leads", params={"segment": "B2X"}).status_code == 422


def test_facets(client):
    data = client.get("/leads/facets").json()
    assert data["segments"]["B2B"]["total"] == 3
    assert data["segments"]["B2C"]["total"] == 2
    assert data["segments"]["B2B"]["high_fit"] == 1
    assert data["segments"]["B2B"]["medium_fit"] == 2
    assert data["segments"]["B2C"]["with_contact"] == 1
    assert {s["name"]: s["total"] for s in data["states"]} == {
        "Bihar": 3, "Assam": 1, "Uttar Pradesh": 1,
    }

    scoped = client.get("/leads/facets", params={"segment": "B2B", "state": "Bihar"}).json()
    # Segment counts ignore the segment selection but respect the state.
    assert scoped["segments"]["B2C"]["total"] == 1
    # State list ignores the state selection but respects the segment.
    assert {s["name"] for s in scoped["states"]} == {"Bihar", "Uttar Pradesh"}
    assert {c["name"] for c in scoped["cities"]} == {"Patna", "Gaya"}


def test_export_respects_segment_filter(client):
    response = client.get("/leads/export.csv", params={"segment": "B2C", "state": "Assam"})
    assert response.status_code == 200
    body = response.content.decode("utf-8-sig")
    assert "Guwahati Mart" in body
    assert "Patna" not in body
    assert body.splitlines()[0].startswith("id,business_name,segment,city_name,state_name")
