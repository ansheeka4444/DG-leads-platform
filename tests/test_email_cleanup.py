import pytest

from lead_engine import campaigns, email_cleanup, email_quality, lead_quality, outreach, reply_tracker, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "c.db")
    monkeypatch.setenv("EMAIL_MODE", "mock")
    storage.init_storage()
    init_whatsapp_storage()

    def add(name, mail, **extra):
        return storage.upsert_lead(Lead(business_name=name, city="Agra, Uttar Pradesh, India", category="bakery",
                                        email=mail, buyer_fit_score=80, buyer_fit_tier="HIGH", **extra))

    return {"good": add("Good Bakers", "hello@good.in"), "gone": add("Gone Bakers", "x@gone.in", phone="+919818362962"),
            "a": add("A Bakers", "a@shut.in"), "b": add("B Bakers", "b@shut.in"), "c": add("C Bakers", "c@shut.in"),
            "gt": add("Foreign Bakers", "v@mcd.com.gt"), "gmail": add("Bad Gmail", "a-b-section@gmail.com"),
            "dead": add("Dead Bakers", "info@dead-domain.in")}


def _bounce(lead_id, address):
    outreach.record_activity(lead_id, "NOTE", channel="EMAIL",
                             notes=f"Email bounced: {address} does not accept mail - find another contact")


def _mail(lead_id):
    return storage.get_lead_by_id(lead_id)["email"]


def test_bounced_address_comes_off_and_never_comes_back(db):
    _bounce(db["gone"], "x@gone.in")
    assert email_cleanup.clean()["by_reason"] == {"bounced": 1}
    lead = storage.get_lead_by_id(db["gone"])
    assert lead["email"] == "" and lead["phone"]  # only the address goes
    # A scan finds it again: still not sendable, removed at the next run.
    storage.upsert_lead(Lead(business_name="Gone Bakers", city="Agra, Uttar Pradesh, India", category="bakery",
                             email="x@gone.in", phone="+919818362962"))
    assert email_quality.check_many(["x@gone.in"])["x@gone.in"][0] == ""
    email_cleanup.clean()
    assert not [l for l in storage.get_leads() if l["email"] == "x@gone.in"]
    assert email_cleanup.restore("x@gone.in") and _mail(db["gone"]) == "x@gone.in"


def test_two_bounces_retire_the_domain_but_automatic_run_skips_dns(db):
    _bounce(db["a"], "a@shut.in")
    _bounce(db["b"], "b@shut.in")
    result = email_cleanup.clean()
    assert result["by_reason"] == {"bounced": 2, "dead_domain": 1}
    assert _mail(db["c"]) == "" and _mail(db["dead"]) and _mail(db["good"])


def test_deep_clean_and_dry_run(db):
    assert email_cleanup.clean(deep=True, dry_run=True)["addresses"] == 3 and _mail(db["gt"])
    assert email_cleanup.clean(deep=True)["by_reason"] == {"foreign": 1, "invalid": 2}
    assert [_mail(db[k]) for k in ("gt", "gmail", "dead")] == ["", "", ""] and _mail(db["good"])


def test_unverified_domain_is_held_back(db):
    storage.upsert_lead(Lead(business_name="Odd Bakers", city="Agra, Uttar Pradesh, India", category="bakery",
                             email="info@other.in", website="https://www.oddbakers.in", buyer_fit_score=80))
    assert campaigns.plan({}, channel="email")["skipped"]["unverified"] == 1
    assert not lead_quality.unverified({"website": "https://odd.in"}, "info@odd.in", "generic")


def test_delay_notice_is_not_a_bounce():
    from email.message import Message

    msg = Message()
    msg["From"], msg["Subject"] = "mailer-daemon@googlemail.com", "Delivery Status Notification (Delay)"
    kind, addresses, *_ = reply_tracker.classify(msg)
    assert addresses == []  # no failed recipient: nothing is removed
