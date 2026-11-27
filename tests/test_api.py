import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import storage, discovery_state
from lead_engine.whatsapp_storage import init_whatsapp_storage
from lead_engine.models import Lead


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "api_test.db"

    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)

    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()

    with TestClient(api.app) as test_client:
        yield test_client


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
    assert response.json()["database"] == "connected"


def test_discovery_plan_endpoint(client):
    response = client.get("/discovery/plan")

    assert response.status_code == 200
    data = response.json()

    assert data["total_locations"] > 0
    assert data["total_batches"] > 0
    assert len(data["batches"]) > 0


def test_state_filtered_discovery_plan(client):
    response = client.get(
        "/discovery/plan",
        params={"state": "uttar pradesh", "batch_size": 5},
    )

    assert response.status_code == 200
    assert response.json()["state"] == "Uttar Pradesh"
    assert response.json()["batch_size"] == 5


def test_invalid_state_returns_400(client):
    response = client.get(
        "/discovery/plan",
        params={"state": "Invalid State"},
    )

    assert response.status_code == 400


def test_lead_listing_and_detail(client):
    lead_id = storage.upsert_lead(
        Lead(
            business_name="API Test Bakery",
            city="Lucknow",
            email="test@example.com",
            website="https://example.com",
            score=80,
            buyer_fit_score=75,
            buyer_fit_tier="HIGH",
            buyer_fit_keywords=["bakery", "wholesale"],
            buyer_fit_reasons=["Relevant buyer category"],
        )
    )

    listing = client.get("/leads")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    item = listing.json()["items"][0]
    assert item["business_name"] == "API Test Bakery"
    assert item["buyer_fit_score"] == 75
    assert item["buyer_fit_tier"] == "HIGH"
    assert item["buyer_fit_keywords"] == ["bakery", "wholesale"]
    assert item["buyer_fit_reasons"] == ["Relevant buyer category"]

    detail = client.get(f"/leads/{lead_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == lead_id
    assert detail.json()["buyer_fit_score"] == 75
    assert detail.json()["buyer_fit_tier"] == "HIGH"


def test_lead_filtering(client):
    storage.upsert_lead(
        Lead(
            business_name="High Score Bakery",
            city="Lucknow",
            score=85,
        )
    )
    storage.upsert_lead(
        Lead(
            business_name="Low Score Bakery",
            city="Delhi",
            score=20,
        )
    )

    response = client.get(
        "/leads",
        params={"city": "Lucknow", "min_score": 50},
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["business_name"] == "High Score Bakery"


def test_missing_lead_returns_404(client):
    response = client.get("/leads/999999")

    assert response.status_code == 404


def test_missing_job_returns_404(client):
    response = client.get("/discovery/jobs/nonexistent")

    assert response.status_code == 404


def test_lead_evidence_endpoint(client):
    lead_id = storage.upsert_lead(
        Lead(
            business_name="Evidence Test Bakery",
            city="Lucknow",
        )
    )

    response = client.get(f"/leads/{lead_id}/evidence")

    assert response.status_code == 200
    assert response.json()["lead_id"] == lead_id
    assert isinstance(response.json()["evidence"], list)


def test_discovery_job_submission(client, monkeypatch):
    monkeypatch.setattr(
        api,
        "execute_discovery_job",
        lambda *args: None,
    )

    response = client.post(
        "/discovery/run",
        json={
            "state": "Uttar Pradesh",
            "batch_size": 10,
            "batch_index": 1,
            "delay": 0,
            "force": False,
        },
    )

    assert response.status_code == 202

    data = response.json()
    assert data["status"] == "PENDING"
    assert data["job_id"]
    assert data["total_locations"] > 0

    job_response = client.get(
        f"/discovery/jobs/{data['job_id']}"
    )

    assert job_response.status_code == 200
    assert job_response.json()["status"] == "PENDING"


def test_invalid_discovery_batch_returns_400(client):
    response = client.post(
        "/discovery/run",
        json={
            "state": "Uttar Pradesh",
            "batch_size": 10,
            "batch_index": 999,
        },
    )

    assert response.status_code == 400


def test_invalid_discovery_request_returns_422(client):
    response = client.post(
        "/discovery/run",
        json={"batch_size": 0},
    )

    assert response.status_code == 422

def test_csv_export_endpoint(client):
    storage.upsert_lead(
        Lead(
            business_name="Export Test Bakery",
            city="Delhi",
            email="export@example.com",
            score=85,
        )
    )

    response = client.get(
        "/leads/export.csv",
        params={"city": "Delhi", "min_score": 50},
    )

    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "Export Test Bakery" in response.content.decode("utf-8-sig")
    assert "export@example.com" in response.content.decode("utf-8-sig")


def test_excel_export_endpoint(client):
    storage.upsert_lead(
        Lead(
            business_name="Excel Export Bakery",
            city="Lucknow",
            email="excel@example.com",
            score=90,
        )
    )

    response = client.get(
        "/leads/export.xlsx",
        params={"city": "Lucknow", "min_score": 80},
    )

    assert response.status_code == 200
    assert "spreadsheetml" in response.headers["content-type"]
    assert response.content[:2] == b"PK"

def test_discovery_rejects_invalid_state(client):
    response = client.post("/discovery/run", json={"state": "Invalid State"})
    assert response.status_code == 400


def test_discovery_rejects_batch_size_above_limit(client):
    response = client.post("/discovery/run", json={"batch_size": 51})
    assert response.status_code == 422


def test_discovery_rejects_negative_batch_index(client):
    response = client.post("/discovery/run", json={"batch_index": -1})
    assert response.status_code == 422


def test_discovery_rejects_delay_above_limit(client):
    response = client.post("/discovery/run", json={"delay": 31})
    assert response.status_code == 422
