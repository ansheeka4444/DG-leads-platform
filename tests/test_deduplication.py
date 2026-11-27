from lead_engine.models import Lead
from lead_engine.deduplication import business_key, merge_leads


def test_same_website_produces_same_business_key():
    a = Lead(business_name="ABC Bakery", city="Lucknow", website="https://abc.com/contact")
    b = Lead(business_name="ABC Bakery Pvt Ltd", city="Lucknow", website="https://abc.com")
    assert business_key(a) == business_key(b)


def test_name_city_fallback_key():
    a = Lead(business_name="ABC Bakery", city="Lucknow")
    b = Lead(business_name="ABC Bakery", city="Lucknow")
    assert business_key(a) == business_key(b)


def test_different_businesses_have_different_keys():
    a = Lead(business_name="ABC Bakery", city="Lucknow")
    b = Lead(business_name="XYZ Foods", city="Kanpur")
    assert business_key(a) != business_key(b)


def test_merge_fills_missing_contact_details():
    a = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
        email="",
        phone=""
    )
    b = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
        email="info@abc.com",
        phone="+919876543210"
    )

    merged = merge_leads([a, b])

    assert len(merged) == 1
    assert merged[0].email == "info@abc.com"
    assert merged[0].phone == "+919876543210"

def test_find_near_duplicates_detects_spelling_variations():
    from lead_engine.deduplication import find_near_duplicates

    a = Lead(business_name="Tundai Kababi", city="Lucknow, Uttar Pradesh, India")
    b = Lead(business_name="Tunday Kababi", city="Lucknow,Uttar Pradesh, India")

    candidates = find_near_duplicates([a, b])

    assert len(candidates) == 1
    assert candidates[0][0] is a
    assert candidates[0][1] is b
    assert candidates[0][2] >= 0.85


def test_find_near_duplicates_ignores_different_cities():
    from lead_engine.deduplication import find_near_duplicates

    a = Lead(business_name="Tundai Kababi", city="Lucknow")
    b = Lead(business_name="Tunday Kababi", city="Kanpur")

    assert find_near_duplicates([a, b]) == []


def test_find_near_duplicates_ignores_different_websites():
    from lead_engine.deduplication import find_near_duplicates

    a = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc-one.com"
    )
    b = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc-two.com"
    )

    assert find_near_duplicates([a, b]) == []


def test_find_near_duplicates_does_not_modify_leads():
    from lead_engine.deduplication import find_near_duplicates

    a = Lead(business_name="Tundai Kababi", city="Lucknow")
    b = Lead(business_name="Tunday Kababi", city="Lucknow")

    find_near_duplicates([a, b])

    assert a.business_name == "Tundai Kababi"
    assert b.business_name == "Tunday Kababi"
