"""Email quality: typo fixes, junk and dead-domain addresses are never emailed."""

import pytest

from lead_engine import discovery_state, email_quality, storage
from lead_engine.campaigns import plan
from lead_engine.models import Lead


@pytest.mark.parametrize("address,expected", [
    ("Ram@Gamil.com", ("ram@gmail.com", True)),
    ("shop@yahoo.con", ("shop@yahoo.com", True)),
    ("ok@dhampurgreen.com", ("ok@dhampurgreen.com", False)),
])
def test_normalise_fixes_typos(address, expected):
    assert email_quality.normalise(address) == expected


@pytest.mark.parametrize("address", ["noreply@shop.in", "logo@2x.png", "info@example.com", "x@sentry.wixpress.com", "bad-address"])
def test_junk_addresses(address):
    assert email_quality.junk_reason(email_quality.normalise(address)[0])


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "eq.db"
    monkeypatch.setattr(storage, "DB_PATH", path)
    monkeypatch.setattr(discovery_state, "DB_PATH", path)
    monkeypatch.setenv("EMAIL_MODE", "mock")
    storage.init_storage()
    from lead_engine.whatsapp_storage import init_whatsapp_storage
    init_whatsapp_storage()
    for name, email in (("Gupta Sweets", "orders@gamil.com"), ("Old Bakery", "info@deadbakery.com"),
                        ("Raju Caterers", "noreply@raju.in"), ("Fresh Dairy", "sales@freshdairy.in")):
        storage.upsert_lead(Lead(business_name=name, city="Patna, Bihar, India", category="confectionery",
                                 email=email, buyer_fit_score=80, buyer_fit_tier="HIGH"))
    return path


def test_campaign_skips_undeliverable_and_fixes_typos(db):
    p = plan({}, channel="email")
    sent_to = {r["business_name"]: r["address"] for r in p["recipients"]}
    assert sent_to == {"Gupta Sweets": "orders@gmail.com", "Fresh Dairy": "sales@freshdairy.in"}
    assert p["skipped"]["invalid_email"] == 2


def test_clean_all_fixes_stored_typos(db):
    result = email_quality.clean_all()
    assert result["typos_fixed"] == 1 and result["dead_domains"] == 1 and result["junk"] == 1
    with storage.get_connection() as con:
        assert con.execute("SELECT email FROM contact_recovery WHERE business_name='Gupta Sweets'").fetchone()[0] == "orders@gmail.com"


def test_campaign_holds_back_company_email_when_website_is_gone(db, monkeypatch):
    storage.upsert_lead(Lead(business_name="Closed Cafe", city="Patna, Bihar, India", category="confectionery",
                             email="info@gonecafe.in", buyer_fit_score=80, buyer_fit_tier="HIGH"))
    p = plan({}, channel="email")
    assert "Closed Cafe" not in {r["business_name"] for r in p["recipients"]}
    assert p["skipped"]["invalid_email"] == 3


def test_website_check_keeps_free_mail_and_proven_addresses(db, monkeypatch):
    monkeypatch.setattr(email_quality, "_lookup_web", lambda domain: False)  # every website "gone"
    with storage.get_connection() as con:
        con.execute("INSERT INTO outreach_messages (lead_id, channel, recipient, status, created_at) "
                    "VALUES (1, 'EMAIL', 'sales@freshdairy.in', 'SENT', '2026-12-01')")
        con.commit()
    result = email_quality.check_many(["sales@freshdairy.in", "ramkumar@gmail.com", "info@newshop.in"], check_web=True)
    assert result["sales@freshdairy.in"][0] == "sales@freshdairy.in"   # emailed before, never bounced
    assert result["ramkumar@gmail.com"][0] == "ramkumar@gmail.com"               # Gmail has no company website
    assert result["info@newshop.in"] == ("", "the company's website is gone, so its email most likely bounces")


def test_website_check_never_blocks_when_offline(db, monkeypatch):
    monkeypatch.setattr(email_quality, "_internet_ok", lambda: False)
    monkeypatch.setattr(email_quality, "_lookup_web", lambda domain: False)
    assert email_quality.check_many(["info@newshop.in"], check_web=True)["info@newshop.in"][0] == "info@newshop.in"


def test_single_send_check_is_unchanged(db, monkeypatch):
    monkeypatch.setattr(email_quality, "_lookup_web", lambda domain: False)
    assert email_quality.check_many(["info@newshop.in"])["info@newshop.in"][0] == "info@newshop.in"
