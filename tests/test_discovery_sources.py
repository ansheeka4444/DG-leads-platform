from lead_engine import discovery_sources


def test_registry_contains_expected_sources():
    sources = discovery_sources.get_sources()
    ids = {source.source_id for source in sources}

    assert "osm_overpass" in ids
    assert "nominatim" in ids
    assert "website_crawler" in ids
    assert "search_api" in ids


def test_sources_are_sorted_by_priority():
    sources = discovery_sources.get_sources()
    priorities = [source.priority for source in sources]

    assert priorities == sorted(priorities)


def test_only_osm_is_current_business_discovery_provider():
    enabled = discovery_sources.get_enabled_sources()
    actual_discovery = [
        source for source in enabled
        if source.source_type == "business_discovery"
    ]

    assert [source.source_id for source in actual_discovery] == [
        "osm_overpass"
    ]


def test_search_api_is_disabled_without_configuration():
    source = discovery_sources.get_source("search_api")

    assert source is not None
    assert source.enabled is False
    assert source.requires_api_key is True


def test_source_summary_counts():
    summary = discovery_sources.get_source_summary()

    assert summary["total_sources"] == 6
    assert summary["enabled_sources"] == 3
    assert summary["disabled_sources"] == 3
    assert summary["discovery_sources"] == 4
    assert summary["enrichment_sources"] == 1
    assert summary["geocoding_sources"] == 1


def test_unknown_source_returns_none():
    assert discovery_sources.get_source("unknown_provider") is None
