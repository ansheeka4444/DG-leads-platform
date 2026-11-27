from lead_engine import pipeline


def test_b2b_categories_generate_expected_osm_tags(monkeypatch):
    captured = {}

    monkeypatch.setattr(
        pipeline,
        "geocode_city",
        lambda city: (26.85, 80.95)
    )

    def fake_fetch(query, **kwargs):
        captured["query"] = query
        return {"elements": []}

    monkeypatch.setattr(pipeline, "fetch_overpass", fake_fetch)

    categories = [
        "organic_store",
        "health_food",
        "grocery",
        "distributor",
        "food_manufacturer",
        "food_factory",
        "food_ingredients",
        "gift_shop",
        "sugar_mill",
        "sweet_shop",
    ]

    pipeline.discover_osm("Lucknow", categories)
    query = captured["query"]

    expected_tags = [
        '"shop"="organic"',
        '"shop"="health_food"',
        '"shop"="convenience"',
        '"shop"="greengrocer"',
        '"shop"="wholesale"',
        '"industrial"="food"',
        '"shop"="spices"',
        '"shop"="gift"',
        '"industrial"="sugar"',
        '"shop"="confectionery"',
    ]

    import re

    for tag in expected_tags:
        key, value = (part.strip('"') for part in tag.split("="))
        clause = re.search(rf'nwr\["{key}"~"\^\(([^)]*)\)\$"\]', query)
        assert clause and value in clause.group(1).split("|"), f"Missing OSM tag: {tag}"

def test_coordinate_discovery_uses_supplied_center_without_geocoding(monkeypatch):
    captured = {}

    def fail_geocode(city):
        raise AssertionError("Geocoding should not run for coordinate discovery")

    def fake_fetch(query, **kwargs):
        captured["query"] = query
        return {"elements": []}

    monkeypatch.setattr(pipeline, "geocode_city", fail_geocode)
    monkeypatch.setattr(pipeline, "fetch_overpass", fake_fetch)

    pipeline.discover_osm(
        "Lucknow",
        ["bakery"],
        radius=5000,
        center=(26.85, 80.95),
    )

    query = captured["query"]
    assert "(around:5000,26.85,0.95)" not in query
    assert "(around:5000,26.85,80.95)" in query
