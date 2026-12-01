from email.message import Message
from types import SimpleNamespace

import pytest

from lead_engine import lead_quality as q
from lead_engine import messaging, outreach, reply_tracker, storage
from lead_engine.campaigns import plan
from lead_engine.messaging import log_message
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage

EMPTY = SimpleNamespace(shared=set(), looked_up={})


@pytest.mark.parametrize("address,desk", [
    ("customercare@haldiram.com", "wrong_desk"), ("cr@gianisicecream.com", "wrong_desk"),
    ("hr@treebohotels.com", "wrong_desk"), ("info@brandbucket.com", "wrong_desk"),
    ("investorrelations@starbucks.com", "wrong_desk"), ("info@honeycake.qa", "foreign"),
    ("purchase@hotel.in", "purchase"), ("reservations@hotel.com", "reservations"),
    ("info@karachibakery.com", "generic"), ("rajat.agarwal@jklifestore.com", "named"),
    ("support.sweets@gmail.com", "owner"), ("hello@bakery.in", "generic"), ("harish@bakery.in", "named"),
    ("", "none"),
])
def test_email_desk(address, desk):
    assert q.email_desk(address) == desk


@pytest.mark.parametrize("text,kind", [
    ("WE REQUIRE PHARMA GRADE SUGAR 20 TON PER MONTH , PLS QUOTE.", "trade_strong"),
    ("I want distributorship in Jaipur", "trade_strong"),
    ("sugar sachet", "trade"),
    ("Need dhampur desi khand", "general"),
    ("Hi, I am unable to track the order ID #DG22972", "shopper"),
    ("We are the largest table salt manufacturer in China", "seller"),
    ("I have desi khand available in bulk if you have any requirement then contact me", "seller"),
])
def test_classify_enquiry(text, kind):
    assert q.classify_enquiry(f"sugar | Website contact form (01 Nov 2026): {text}") == kind


def test_wrong_company_contact_never_replaces_own_address():
    ctx = SimpleNamespace(shared=set(), looked_up={
        (1, "x@gmail.com"): "Marks & Spencers", (2, "tarun@theobroma.in"): "THEOBROMA FOODS PRIVATE LIMITED",
        (3, "dolly@maxhealthcare.in"): "D S Group"})
    assert q.best_email({"id": 1, "business_name": "Spencer's", "email": "info@spencers.in",
                         "contact_email": "x@gmail.com"}, ctx) == ("info@spencers.in", "generic")
    assert q.best_email({"id": 2, "business_name": "Theobroma", "email": "contact@theobroma.in",
                         "contact_email": "tarun@theobroma.in"}, ctx) == ("tarun@theobroma.in", "decision_maker")
    # A person who wrote to us is answered at their own address.
    assert q.best_email({"id": 3, "source_name": "Website", "email": "gill@gmail.com",
                         "contact_email": "dolly@maxhealthcare.in"}, ctx) == ("gill@gmail.com", "enquirer")
    # Typed in by the team: trusted.
    assert q.best_email({"id": 9, "email": "info@shop.in", "contact_email": "owner@gmail.com"}, ctx) == (
        "owner@gmail.com", "decision_maker")


def test_grades():
    sweets = {"email": "agarwalsweets@gmail.com", "buyer_fit_score": 100, "ingredient_user": 1}
    assert q.assess(sweets, EMPTY)["grade"] == "A"
    care = {**sweets, "email": "customercare@agarwalsweets.com"}
    assert (q.assess(care, EMPTY)["grade"], q.assess(care, EMPTY)["stop"]) == ("D", "wrong_desk")
    # A mobile number still makes it worth a call or WhatsApp.
    assert q.assess({**care, "phone": "+91 98183 62962"}, EMPTY)["grade"] == "A"
    assert q.assess({**care, "phone": "+91 98183 62962"}, EMPTY, email_only=True)["stop"] == "wrong_desk"
    assert q.assess({"buyer_fit_score": 100}, EMPTY)["stop"] == "no_contact"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "q.db")
    monkeypatch.setenv("EMAIL_MODE", "mock")
    storage.init_storage()
    init_whatsapp_storage()

    def add(name, category, mail, fit, **extra):
        return storage.upsert_lead(Lead(business_name=name, city="Agra, Uttar Pradesh, India", category=category,
                                        email=mail, buyer_fit_score=fit, buyer_fit_tier="HIGH", **extra))

    return {
        "owner": add("Agarwal Sweets", "confectionery", "agarwal@gmail.com", 90),
        "care": add("Big Mithai", "confectionery", "customercare@bigmithai.example", 100),
        "hotel": add("Sea Hotel", "hotel", "reservations@seahotel.example", 45),
        "buyer": add("Cookie Maker", "food_industry", "bipinkumar@gmail.com", 85, source_name="Website",
                     notes="sugar | Website contact form (18 Jul 2026): We are a cookie factory and need 2 tons of sugar"),
        "shopper": add("Angry Shopper", "inbound_enquiry", "angryshopper@gmail.com", 85, source_name="Website",
                       notes="Website contact form (12 Dec 2025): where is my order"),
    }


def test_campaign_skips_wrong_desks_and_sends_best_first(db):
    p = plan({}, channel="email")
    names = [r["business_name"] for r in p["recipients"]]
    assert p["skipped"]["wrong_desk"] == 2 and names == ["Cookie Maker", "Agarwal Sweets", "Sea Hotel"]
    p = plan({}, channel="email", best_only=True)
    assert p["will_send"] == 2 and p["skipped"]["low_quality"] == 1


def test_stored_grade_filter_and_rerun(db):
    result = q.update_all()
    assert result["changed"] == 5
    assert q.update_all()["changed"] == 0
    best = storage.get_leads(quality="best", sort="reply")
    assert [l["business_name"] for l in best] == ["Cookie Maker", "Agarwal Sweets"]
    assert best[0]["quality_reasons"]


def test_enquiry_draft_answers_the_question(db):
    draft = messaging.draft_for_lead(storage.get_lead_by_id(db["buyer"]))
    assert draft["email_subject"] == "Your enquiry to Dhampur Green (18 Jul 2026)"
    assert "We are a cookie factory and need 2 tons of sugar" in draft["email_body"]
    assert draft["email_body"].startswith("Dear ")
    assert "enquiry" not in messaging.draft_for_lead(storage.get_lead_by_id(db["owner"]))["email_subject"]


def _mail(sender, subject, **headers):
    msg = Message()
    msg["From"], msg["Subject"], msg["Message-ID"] = sender, subject, f"<{sender}>"
    for key, value in headers.items():
        msg[key.replace("_", "-")] = value
    return msg


def test_tickets_are_not_replies():
    kind = lambda *a, **k: reply_tracker.classify(_mail(*a, **k))[0]  # noqa: E731
    assert kind("customercare@vishal.example", "RE: Stock Dhampur Green #01363556") == "desk_reply"
    assert kind("info@shop.example", "Ticket Received - Natural sweeteners") == "auto_reply"
    assert kind("info@shop.example", "Re: Hello", Auto_Submitted="auto-replied") == "auto_reply"
    assert kind("info@shop.example", "Re: Hello", Auto_Submitted="no") == "reply"
    assert kind("gb@garsh.example", "RE: Distribution partnership") == "reply"


def test_old_ticket_counted_as_reply_is_corrected(db, monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_USERNAME", "care@dhampurgreen.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    for key, address in (("care", "customercare@bigmithai.example"), ("owner", "agarwal@gmail.com")):
        log_message(db[key], "EMAIL", "x", address, "Hello", "Body", "SENT")
        outreach.record_activity(db[key], "APPROACH", channel="EMAIL")
        outreach.record_activity(db[key], "RESPONSE", channel="EMAIL", outcome="FOLLOW_UP", notes="Replied by email: Re: x")
    with storage.get_connection() as con:
        con.execute(reply_tracker.CREATE_EVENTS)
        for key, address in (("care", "customercare@bigmithai.example"), ("owner", "agarwal@gmail.com")):
            con.execute("INSERT INTO reply_events VALUES (?, ?, 'reply', '2026-11-28')", (f"<{address}>", db[key]))
        con.commit()
    inbox = [_mail("customercare@bigmithai.example", "Thanks for contacting us."), _mail("agarwal@gmail.com", "Re: Hello")]
    monkeypatch.setattr(reply_tracker, "fetch_headers", lambda settings, since: iter(inbox))
    assert reply_tracker.check_replies()["corrected"] == 1
    assert outreach.get_outreach(db["care"])["outreach"]["status"] == "APPROACHED"
    assert outreach.get_outreach(db["owner"])["outreach"]["status"] == "REVERTED"
    assert reply_tracker.check_replies()["corrected"] == 0


def test_best_reply_chance_page(db):
    from fastapi.testclient import TestClient

    import app as api

    with TestClient(api.app) as client:
        r = client.get("/leads", params={"quality": "best", "sort": "reply"})
        assert r.status_code == 200 and r.json()["total"] == 2
