import pytest

from lead_engine import discovery_state, reach_enrichment, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.fixture
def db(tmp_path, monkeypatch):
    db_path = tmp_path / "reach.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()


def test_website_only_leads_gain_contacts_once(db, monkeypatch):
    crawled = []

    def fake_crawl(website):
        crawled.append(website)
        if "dead" in website:
            raise RuntimeError("timeout")
        return {"emails": ["sales@sweets.example"], "phones": ["+919876543210"], "addresses": [],
                "social_links": [], "pages_crawled": [website + "/contact"], "status": "SUCCESS"}

    monkeypatch.setattr("lead_engine.enrichment.crawl_website", fake_crawl)

    storage.upsert_lead(Lead(business_name="Website Sweets", city="Agra, Uttar Pradesh, India",
                             category="confectionery", website="https://sweets.example", osm_id="node:1"))
    storage.upsert_lead(Lead(business_name="Dead Site Bakery", city="Agra, Uttar Pradesh, India",
                             category="bakery", website="https://dead.example", osm_id="node:2"))
    storage.upsert_lead(Lead(business_name="Already Complete", city="Agra, Uttar Pradesh, India",
                             phone="+919000000001", email="a@b.example", website="https://ok.example"))

    stats = reach_enrichment.run_reach_enrichment(workers=2)
    assert stats["crawled"] == 2
    assert stats["gained_phone"] == 1 and stats["gained_email"] == 1

    lead = {l["business_name"]: l for l in storage.get_leads(limit=10)}
    assert lead["Website Sweets"]["email"] == "sales@sweets.example"
    assert lead["Website Sweets"]["whatsapp_number"] == "919876543210"
    assert storage.count_leads() == 3  # merged into the existing rows

    # Nothing is crawled twice, including the failed site.
    assert reach_enrichment.find_candidates() == []
    assert sorted(crawled) == ["https://dead.example", "https://sweets.example"]
