import pytest

from lead_engine.india_locations import (
    generate_search_zones,
    get_location_count,
    get_states,
)


def test_default_grid_generates_nine_unique_zones():
    zones = generate_search_zones(26.85, 80.95)

    assert len(zones) == 9
    assert len({zone["zone_id"] for zone in zones}) == 9
    assert zones[4]["latitude"] == 26.85
    assert zones[4]["longitude"] == 80.95
    assert all(zone["radius_m"] == 8000 for zone in zones)


def test_custom_grid_dimensions():
    zones = generate_search_zones(
        28.61, 77.20, rows=2, columns=4
    )

    assert len(zones) == 8


@pytest.mark.parametrize(
    "lat, lon",
    [(91, 80), (26, 181), (-91, 80), (26, -181)],
)
def test_invalid_coordinates_are_rejected(lat, lon):
    with pytest.raises(ValueError):
        generate_search_zones(lat, lon)


def test_invalid_grid_dimensions_are_rejected():
    with pytest.raises(ValueError):
        generate_search_zones(26.85, 80.95, rows=0)

    with pytest.raises(ValueError):
        generate_search_zones(26.85, 80.95, columns=16)


def test_existing_india_location_catalog_remains_available():
    assert get_location_count() == 227
    assert len(get_states()) == 36
