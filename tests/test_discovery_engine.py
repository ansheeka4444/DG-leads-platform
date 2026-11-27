from lead_engine.discovery_engine import DiscoveryEngine
from lead_engine.models import Lead


def test_engine_calls_enabled_adapter():
    calls = []

    def fake_osm(city, categories):
        calls.append((city, categories))
        return [Lead(business_name="Test Bakery", city=city, category="bakery")]

    engine = DiscoveryEngine(adapters={"osm_overpass": fake_osm})
    results = engine.discover("Lucknow", ["bakery"])

    assert len(results) == 1
    assert results[0].business_name == "Test Bakery"
    assert calls == [("Lucknow", ["bakery"])]
    assert engine.get_source_results()["osm_overpass"] == 1


def test_engine_handles_adapter_failure():
    def failing_osm(city, categories):
        raise RuntimeError("Provider unavailable")

    engine = DiscoveryEngine(adapters={"osm_overpass": failing_osm})
    results = engine.discover("Kanpur", ["bakery"])

    assert results == []
    assert len(engine.get_errors()) == 1
    assert engine.get_errors()[0]["source_id"] == "osm_overpass"
    assert "Provider unavailable" in engine.get_errors()[0]["error"]


def test_engine_merges_duplicate_leads():
    def fake_osm(city, categories):
        return [
            Lead(
                business_name="Test Bakery",
                city=city,
                category="bakery",
                website="https://testbakery.in"
            ),
            Lead(
                business_name="Test Bakery",
                city=city,
                category="bakery",
                website="https://testbakery.in",
                phone="+919876543210"
            ),
        ]

    engine = DiscoveryEngine(adapters={"osm_overpass": fake_osm})
    results = engine.discover("Lucknow", ["bakery"])

    assert len(results) == 1
    assert results[0].phone == "+919876543210"


def test_engine_skips_unconfigured_adapters():
    engine = DiscoveryEngine(adapters={})
    results = engine.discover("Lucknow", ["bakery"])

    assert results == []
    assert engine.get_errors() == []
    assert engine.get_source_results() == {}

def test_create_default_engine_registers_osm(monkeypatch):
    from lead_engine import pipeline
    from lead_engine.discovery_engine import create_default_engine

    def fake_osm(city, categories):
        return []

    monkeypatch.setattr(pipeline, "discover_osm", fake_osm)

    engine = create_default_engine()

    assert "osm_overpass" in engine.adapters
    assert engine.adapters["osm_overpass"] is fake_osm

def test_engine_reports_unconfigured_source_status():
    engine = DiscoveryEngine(adapters={})
    engine.discover("Lucknow", ["bakery"])

    assert engine.get_source_results() == {}
    assert engine.get_source_status()["osm_overpass"] == "UNCONFIGURED"


def test_engine_retains_successful_provider_when_another_fails():
    def failing_osm(city, categories):
        raise RuntimeError("OSM unavailable")

    engine = DiscoveryEngine(adapters={"osm_overpass": failing_osm})
    results = engine.discover("Lucknow", ["bakery"])

    assert results == []
    assert engine.get_source_status()["osm_overpass"] == "FAILED"
    assert engine.get_source_results()["osm_overpass"] == 0


def test_engine_passes_zone_center_and_radius_to_adapter():
    calls = []

    def fake_osm(city, categories, center=None, radius=None):
        calls.append((city, categories, center, radius))
        return []

    engine = DiscoveryEngine(adapters={"osm_overpass": fake_osm})
    engine.discover(
        "Lucknow",
        ["bakery"],
        center=(26.85, 80.95),
        radius=8000,
    )

    assert calls == [
        ("Lucknow", ["bakery"], (26.85, 80.95), 8000)
    ]


def test_engine_omits_optional_zone_arguments_for_legacy_adapter():
    calls = []

    def legacy_osm(city, categories):
        calls.append((city, categories))
        return []

    engine = DiscoveryEngine(adapters={"osm_overpass": legacy_osm})
    engine.discover("Lucknow", ["bakery"])

    assert calls == [("Lucknow", ["bakery"])]
