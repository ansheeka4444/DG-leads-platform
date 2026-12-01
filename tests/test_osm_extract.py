import pytest

pytest.importorskip("osmium")
pytest.importorskip("shapely")

from shapely import box, prepare

from lead_engine import discovery_state, osm_extract, storage
from lead_engine.whatsapp_storage import init_whatsapp_storage


OSM_XML = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6" generator="test">
  <node id="1" lat="25.60" lon="85.10" version="1"><tag k="place" v="city"/><tag k="name" v="Patna"/></node>
  <node id="2" lat="25.90" lon="85.60" version="1"><tag k="place" v="village"/><tag k="name" v="Rampur"/></node>
  <node id="3" lat="26.85" lon="80.95" version="1"><tag k="place" v="city"/><tag k="name" v="Lucknow"/></node>
  <node id="10" lat="25.61" lon="85.11" version="1">
    <tag k="shop" v="confectionery"/><tag k="name" v="Agarwal Mishthan Bhandar"/><tag k="phone" v="+91 9000000001"/>
  </node>
  <node id="11" lat="25.91" lon="85.61" version="1">
    <tag k="shop" v="convenience"/><tag k="name" v="Rampur Kirana Store"/>
  </node>
  <node id="12" lat="26.86" lon="80.96" version="1">
    <tag k="amenity" v="restaurant"/><tag k="name" v="Lucknow Dhaba"/><tag k="phone" v="+91 9839012345"/>
  </node>
  <node id="13" lat="25.62" lon="85.12" version="1"><tag k="shop" v="bakery"/></node>
  <node id="14" lat="10.00" lon="10.00" version="1"><tag k="shop" v="wholesale"/><tag k="name" v="Outside India Traders"/></node>
  <node id="20" lat="26.87" lon="80.97" version="1"/>
  <node id="21" lat="26.871" lon="80.971" version="1"/>
  <node id="22" lat="26.872" lon="80.97" version="1"/>
  <way id="100" version="1">
    <nd ref="20"/><nd ref="21"/><nd ref="22"/><nd ref="20"/>
    <tag k="industrial" v="food"/><tag k="name" v="Awadh Foods Pvt Ltd"/><tag k="building" v="yes"/>
  </way>
</osm>
"""


@pytest.fixture
def setup(tmp_path, monkeypatch):
    db_path = tmp_path / "osm.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()

    extract = tmp_path / "india.osm"
    extract.write_text(OSM_XML, encoding="utf-8")
    monkeypatch.setattr(osm_extract, "ensure_extract", lambda refresh=False: extract)

    shapes = {"Bihar": box(83.0, 24.0, 88.0, 27.0), "Uttar Pradesh": box(77.0, 24.0, 82.9, 30.0)}
    for geometry in shapes.values():
        prepare(geometry)
    monkeypatch.setattr(osm_extract, "load_state_shapes", lambda refresh=False: shapes)
    monkeypatch.setattr(osm_extract, "get_states", lambda: ["Bihar", "Uttar Pradesh"])


def by_name():
    return {lead["business_name"]: lead for lead in storage.get_leads(limit=50)}


def test_import_assigns_state_locality_and_scores(setup):
    result = osm_extract.run_india_import(crawl_limit=0)

    leads = by_name()
    # Unnamed bakery, restaurant (no HoReCa flag) and the non-Indian point are skipped.
    assert set(leads) == {"Agarwal Mishthan Bhandar", "Rampur Kirana Store", "Awadh Foods Pvt Ltd"}
    assert result["total"] == 3

    sweets = leads["Agarwal Mishthan Bhandar"]
    assert sweets["city"] == "Patna, Bihar, India"
    assert sweets["buyer_fit_tier"] == "HIGH"
    assert sweets["osm_id"] == "node:10"

    # Far from any city/town -> nearest village name.
    assert leads["Rampur Kirana Store"]["city"] == "Rampur, Bihar, India"
    assert leads["Rampur Kirana Store"]["segment"] == "B2C"

    factory = leads["Awadh Foods Pvt Ltd"]
    assert factory["osm_id"] == "way:100"
    assert factory["category"] == "food_industry"
    assert factory["state_name"] == "Uttar Pradesh"
    assert factory["latitude"] == pytest.approx(26.87)

    job = discovery_state.get_discovery_job(result["job_id"])
    assert job["status"] == "COMPLETED"
    assert job["processed_locations"] == 2


def test_reimport_updates_instead_of_duplicating(setup):
    osm_extract.run_india_import(crawl_limit=0)
    osm_extract.run_india_import(crawl_limit=0)
    assert storage.count_leads() == 3


def test_horeca_flag_and_state_scope(setup):
    osm_extract.run_india_import(crawl_limit=0, include_horeca=True, state="uttar pradesh")
    assert set(by_name()) == {"Lucknow Dhaba", "Awadh Foods Pvt Ltd"}


def test_india_import_endpoint(setup, monkeypatch):
    from fastapi.testclient import TestClient
    import app as api

    monkeypatch.setattr(api, "execute_india_import", lambda *a, **k: None)
    with TestClient(api.app) as client:
        assert client.post("/discovery/india-import", json={"state": "Nowhere"}).status_code == 400
        first = client.post("/discovery/india-import", json={})
        assert first.status_code == 202
        # The stubbed job stays PENDING, so a second import is refused.
        assert client.post("/discovery/india-import", json={}).status_code == 409


def test_contacts_from_alternative_osm_keys():
    business = {
        "osm_id": "node:77", "lat": 25.6, "lon": 85.1,
        "tags": {
            "name": "Gupta Sweets", "shop": "confectionery",
            "contact:mobile": "invalid; +91 98765 43210", "contact:email": "Sales@GuptaSweets.example",
            "contact:website": "guptasweets.example", "contact:instagram": "@guptasweets",
            "facebook": "https://www.facebook.com/guptasweets",
        },
    }
    lead = osm_extract.to_lead(business, "Patna", "Bihar")
    assert lead.phone == "+919876543210"
    assert lead.email == "sales@guptasweets.example"
    assert lead.website == "https://guptasweets.example"
    assert lead.social_links == ["https://www.facebook.com/guptasweets", "https://www.instagram.com/guptasweets"]
