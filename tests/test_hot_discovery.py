import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, hot_discovery, rescore, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.fixture
def db(tmp_path, monkeypatch):
    db_path = tmp_path / "hot.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()
    return db_path


@pytest.fixture
def fake_network(monkeypatch):
    calls = {"discover": [], "crawl": []}

    def fake_discover(city, categories, radius=None, center=None, query_timeout=None, max_results=None):
        calls["discover"].append(city)
        return [
            Lead(business_name="Gupta Traders", city=city, category="wholesale",
                 website="https://gupta.example", osm_id=f"node:1:{city}"),
            Lead(business_name="Corner Cafe", city=city, category="cafe",
                 website="https://cafe.example", osm_id=f"node:2:{city}"),
        ]

    def fake_crawl(website):
        calls["crawl"].append(website)
        return {"emails": ["sales@gupta.example"], "phones": [], "addresses": [],
                "social_links": [], "pages_crawled": [website], "status": "SUCCESS"}

    monkeypatch.setattr(hot_discovery, "discover_osm", fake_discover)
    monkeypatch.setattr(hot_discovery, "geocode_city", lambda city: (25.6, 85.1))
    monkeypatch.setattr(hot_discovery, "NOMINATIM_INTERVAL_S", 0)
    monkeypatch.setattr("lead_engine.enrichment.crawl_website", fake_crawl)
    return calls


def test_hot_discovery_crawls_only_hot_leads_and_checkpoints(db, fake_network):
    result = hot_discovery.run_hot_discovery(state="Bihar", limit=2, delay=0)

    assert result["processed"] == 2 and not result["failed"]
    assert result["saved"] == 4
    assert result["hot"] == 2
    # Only the wholesaler (hot, missing email) is crawled, never the cafe.
    assert fake_network["crawl"] == ["https://gupta.example", "https://gupta.example"]

    leads = storage.get_leads(limit=10, tier="HIGH")
    assert {lead["business_name"] for lead in leads} == {"Gupta Traders"}
    assert leads[0]["email"] == "sales@gupta.example"

    job = discovery_state.get_discovery_job(result["job_id"])
    assert job["status"] == "COMPLETED"
    assert job["processed_locations"] == 2

    # Second run resumes: completed cities are skipped, no new network calls.
    calls_before = len(fake_network["discover"])
    again = hot_discovery.run_hot_discovery(state="Bihar", limit=2, delay=0)
    assert again["skipped"] == 2
    assert len(fake_network["discover"]) == calls_before


def test_rescore_updates_stored_tiers(db):
    lead_id = storage.upsert_lead(Lead(business_name="Agarwal Sweets", city="Agra",
                                       category="confectionery", buyer_fit_tier="LOW"))
    result = rescore.rescore_all()
    assert result["after"]["HIGH"] == 1
    assert storage.get_lead_by_id(lead_id)["buyer_fit_tier"] == "HIGH"


def test_tier_contact_filters_and_sort(db):
    storage.upsert_lead(Lead(business_name="A Cafe", city="Patna, Bihar, India", category="cafe",
                             phone="9000000001", buyer_fit_score=20, buyer_fit_tier="LOW"))
    storage.upsert_lead(Lead(business_name="B Traders", city="Patna, Bihar, India", category="wholesale",
                             buyer_fit_score=95, buyer_fit_tier="HIGH"))

    with TestClient(api.app) as client:
        hot = client.get("/leads", params={"tier": "HIGH"}).json()
        assert [i["business_name"] for i in hot["items"]] == ["B Traders"]

        reachable = client.get("/leads", params={"has_contact": "true"}).json()
        assert [i["business_name"] for i in reachable["items"]] == ["A Cafe"]

        by_fit = client.get("/leads", params={"sort": "fit"}).json()
        assert by_fit["items"][0]["business_name"] == "B Traders"

        assert client.get("/leads", params={"sort": "bogus"}).status_code == 422
        assert client.get("/discovery/jobs").status_code == 200


def test_hot_run_endpoint_validates_state(db, monkeypatch):
    monkeypatch.setattr(api, "execute_hot_discovery", lambda *a, **k: None)
    with TestClient(api.app) as client:
        assert client.post("/discovery/hot-run", json={"state": "Nowhere"}).status_code == 400
        response = client.post("/discovery/hot-run", json={"state": "bihar", "limit": 3})
        assert response.status_code == 202
        body = response.json()
        assert body["state"] == "Bihar" and body["total_locations"] == 1  # progress counts states now
        jobs = client.get("/discovery/jobs").json()["items"]
        assert jobs[0]["job_id"] == body["job_id"]


def test_restart_closes_running_jobs_and_cancel(db):
    from lead_engine import discovery_state
    from lead_engine.discovery_state import create_discovery_job, get_discovery_job, update_discovery_job

    ghost = create_discovery_job(state="HOT: ALL INDIA", batch_size=36, batch_index=1, total_locations=36)
    update_discovery_job(ghost, status="RUNNING")
    with TestClient(api.app) as client:  # startup = dashboard restart
        assert get_discovery_job(ghost)["status"] == "INTERRUPTED"
        stuck = create_discovery_job(state="ENRICH: x", batch_size=1, batch_index=1, total_locations=1)
        update_discovery_job(stuck, status="RUNNING")
        assert client.post(f"/discovery/jobs/{stuck}/cancel").json() == {"ok": True}
        assert get_discovery_job(stuck)["status"] == "CANCELLED"
        assert client.post(f"/discovery/jobs/{stuck}/cancel").status_code == 404
    assert discovery_state.mark_interrupted_jobs() == 0
