from lead_engine.models import Lead
from lead_engine.enrichment import EnrichmentService


def test_enrichment_assigns_buyer_fit_and_recovers_contacts(monkeypatch):
    def fake_crawl(website):
        assert website == "https://abcfoods.com"
        return {
            "emails": ["info@abcfoods.com"],
            "phones": ["9876543210"],
            "addresses": ["Lucknow, Uttar Pradesh"],
            "social_links": [],
            "pages_crawled": ["https://abcfoods.com/contact"],
            "status": "SUCCESS",
            "contacts": [],
            "found_contacts": [],
            "review_required": [],
            "rejected_contacts": [],
        }

    monkeypatch.setattr(
        "lead_engine.enrichment.crawl_website",
        fake_crawl
    )

    lead = Lead(
        business_name="ABC Wholesale Food Manufacturer",
        city="Lucknow",
        category="food manufacturer",
        website="https://abcfoods.com",
    )

    enriched, crawl = EnrichmentService().enrich(lead)

    assert enriched.email == "info@abcfoods.com"
    assert enriched.phone == "9876543210"
    assert enriched.address == "Lucknow, Uttar Pradesh"
    assert enriched.buyer_fit_score >= 70
    assert enriched.buyer_fit_tier == "HIGH"
    assert "wholesale" in enriched.buyer_fit_keywords
    assert "food manufacturer" in enriched.buyer_fit_keywords
    assert enriched.score == 100
    assert enriched.confidence == "HIGH"
    assert crawl["pages_crawled"] == 1


def test_enrichment_preserves_existing_contact_details(monkeypatch):
    def fake_crawl(website):
        return {
            "emails": ["new@example.com"],
            "phones": ["9999999999"],
            "addresses": ["New Address"],
            "social_links": [],
            "pages_crawled": ["https://abc.com/contact"],
            "status": "SUCCESS",
        }

    monkeypatch.setattr(
        "lead_engine.enrichment.crawl_website",
        fake_crawl
    )

    lead = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
        email="old@example.com",
        phone="8888888888",
        address="Old Address",
    )

    enriched, crawl = EnrichmentService().enrich(lead)

    assert enriched.email == "old@example.com"
    assert enriched.phone == "8888888888"
    assert enriched.address == "Old Address"
    assert 35 <= enriched.buyer_fit_score < 70
    assert enriched.buyer_fit_tier == "MEDIUM"


def test_enrichment_without_website_still_assigns_buyer_fit():
    lead = Lead(
        business_name="XYZ Wholesale Distributor",
        city="Delhi",
        category="wholesale",
    )

    enriched, crawl = EnrichmentService().enrich(lead)

    assert enriched.buyer_fit_score >= 70
    assert enriched.buyer_fit_tier == "HIGH"
    assert enriched.buyer_fit_keywords
    assert crawl["pages_crawled"] == 0
    assert crawl["recovery_result"]["status"] == "NO_WEBSITE"
