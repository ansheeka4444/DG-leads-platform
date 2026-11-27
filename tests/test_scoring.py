from lead_engine.models import Lead
from lead_engine.scoring import score_lead


def test_name_only_lead_scores_15_low_confidence():
    lead = Lead(business_name="ABC Bakery", city="Lucknow")
    score, confidence = score_lead(lead, {})
    assert score == 15
    assert confidence == "LOW"


def test_contact_details_increase_score():
    lead = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        address="B-35, Aliganj, Lucknow",
        website="https://abc.com",
        phone="+919876543210",
        email="info@abc.com",
    )
    score, confidence = score_lead(lead, {})
    assert score == 100
    assert confidence == "HIGH"


def test_medium_confidence_threshold():
    lead = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        address="B-35, Aliganj, Lucknow",
        website="https://abc.com",
    )
    score, confidence = score_lead(lead, {})
    assert score == 50
    assert confidence == "MEDIUM"


def test_crawl_bonus_is_applied():
    lead = Lead(business_name="ABC Bakery", city="Lucknow")
    score, confidence = score_lead(lead, {"pages_crawled": 1})
    assert score == 20
    assert confidence == "LOW"


def test_score_never_exceeds_100():
    lead = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        address="B-35, Aliganj, Lucknow",
        website="https://abc.com",
        phone="+919876543210",
        email="info@abc.com",
    )
    score, confidence = score_lead(lead, {"pages_crawled": 10})
    assert score <= 100
    assert confidence == "HIGH"

from lead_engine.scoring import qualify_buyer


def test_wholesaler_gets_high_buyer_fit():
    lead = Lead(business_name="ABC Wholesale Distributor", city="Delhi")
    result = qualify_buyer(lead)
    assert result["buyer_fit_score"] >= 70
    assert result["buyer_fit_tier"] == "HIGH"


def test_bakery_gets_relevant_buyer_fit():
    lead = Lead(business_name="Sunrise Bakery", city="Delhi")
    result = qualify_buyer(lead)
    assert result["buyer_fit_score"] >= 35
    assert result["buyer_fit_tier"] == "MEDIUM"


def test_supermarket_gets_relevant_buyer_fit():
    lead = Lead(business_name="Fresh Supermarket", city="Delhi")
    result = qualify_buyer(lead)
    assert result["buyer_fit_tier"] == "MEDIUM"


def test_unrelated_business_scores_zero():
    lead = Lead(business_name="City Automobile Dealer", city="Delhi")
    result = qualify_buyer(lead)
    assert result["buyer_fit_score"] == 0
    assert result["buyer_fit_tier"] == "LOW"


def test_unknown_business_returns_low_fit():
    lead = Lead(business_name="XYZ Enterprises", city="Delhi")
    result = qualify_buyer(lead)
    assert result["buyer_fit_score"] == 0
    assert result["buyer_fit_tier"] == "LOW"
    assert result["reasons"]


def test_category_weight_and_name_signal_make_hot_lead():
    lead = Lead(business_name="Raj Bakery", city="Patna", category="bakery", phone="9000000000")
    result = qualify_buyer(lead)
    assert result["buyer_fit_tier"] == "HIGH"
    assert any("Reachable" in reason for reason in result["reasons"])


def test_indian_sweet_shop_is_hot():
    lead = Lead(business_name="Agarwal Mishthan Bhandar", city="Agra", category="confectionery")
    assert qualify_buyer(lead)["buyer_fit_tier"] == "HIGH"


def test_category_is_not_double_counted():
    lead = Lead(business_name="Shukla Market", city="Patna", category="supermarket")
    result = qualify_buyer(lead)
    assert result["buyer_fit_tier"] == "MEDIUM"


def test_keywords_match_whole_words_only():
    # "tea" must not match inside "steam", "mart" not inside "smartphone".
    lead = Lead(business_name="Steam Smartphone Repairs", city="Delhi")
    assert qualify_buyer(lead)["buyer_fit_score"] == 0


def test_plain_restaurant_is_not_hot():
    lead = Lead(business_name="7Stories", city="Patna", category="restaurant", phone="9000000000")
    assert qualify_buyer(lead)["buyer_fit_tier"] == "LOW"


def test_non_food_traders_are_not_hot():
    for name in ("Bharat Auto Traders", "Shree Hardware Suppliers", "Krishna Textiles Wholesale"):
        lead = Lead(business_name=name, city="Patna", category="wholesale")
        assert qualify_buyer(lead)["buyer_fit_score"] == 0, name


def test_food_word_keeps_mixed_name_relevant():
    lead = Lead(business_name="Gupta Sweets & Mobile Recharge", city="Patna", category="confectionery")
    assert qualify_buyer(lead)["buyer_fit_tier"] != "LOW"
