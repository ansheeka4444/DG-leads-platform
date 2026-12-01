"""Funnel analytics, automatic follow-ups, priority sort and reply tracking."""

from datetime import date, datetime, timedelta, timezone
from email.message import Message

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, funnel, outreach, reply_tracker, storage
from lead_engine.messaging import log_message
from lead_engine.models import Lead
from lead_engine.scoring import qualify_buyer
from lead_engine.whatsapp_storage import init_whatsapp_storage


def scored(name, category, **kw):
    lead = Lead(business_name=name, city="Patna, Bihar, India", category=category, **kw)
    fit = qualify_buyer(lead)
    lead.buyer_fit_score, lead.buyer_fit_tier = fit["buyer_fit_score"], fit["buyer_fit_tier"]
    lead.buyer_fit_reasons = fit["reasons"]
    return lead


@pytest.fixture
def ids(tmp_path, monkeypatch):
    db_path = tmp_path / "funnel_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()
    leads = {
        "sweets": scored("Agarwal Sweets", "confectionery", email="a@agarwalsweets.in", phone="+919876543210"),
        "bakery": scored("Sunrise Bakery", "bakery", email="hello@sunrise.in"),
        "mart": scored("Fresh Mart", "supermarket", phone="+919811111111"),
        "nocontact": scored("Royal Confectioners", "confectionery"),
        "plywood": scored("Bharat Plywood Traders", "wholesale", email="s@bharatply.in"),
    }
    return {key: storage.upsert_lead(lead) for key, lead in leads.items()}


@pytest.fixture
def client(ids):
    with TestClient(api.app) as test_client:
        yield test_client


def test_approach_sets_follow_up_automatically(ids):
    state = outreach.record_activity(ids["sweets"], "APPROACH", channel="EMAIL")["outreach"]
    assert state["next_follow_up"] == (date.today() + timedelta(days=3)).isoformat()
    # An explicit date is kept.
    state = outreach.record_activity(ids["bakery"], "APPROACH", channel="EMAIL", next_follow_up="2030-01-01")["outreach"]
    assert state["next_follow_up"] == "2030-01-01"


def test_backfill_follow_ups(ids):
    with storage.get_connection() as con:
        con.execute(
            "INSERT INTO lead_outreach (lead_id, status, approach_count, approached_at, last_contacted_at) "
            "VALUES (?, 'APPROACHED', 1, '2026-11-27T10:00:00+00:00', '2026-11-27T10:00:00+00:00')",
            (ids["mart"],),
        )
        con.commit()
    assert funnel.backfill_follow_ups() == 1
    assert outreach.get_outreach(ids["mart"])["outreach"]["next_follow_up"] == "2026-11-30"
    assert funnel.backfill_follow_ups() == 0


def test_funnel_report_steps_and_leaks(client, ids):
    outreach.record_activity(ids["sweets"], "APPROACH", channel="EMAIL")
    outreach.record_activity(ids["bakery"], "APPROACH", channel="WHATSAPP")
    outreach.record_activity(ids["sweets"], "RESPONSE", channel="EMAIL", outcome="INTERESTED")
    outreach.record_activity(ids["plywood"], "APPROACH", channel="EMAIL")

    report = client.get("/analytics/funnel").json()
    steps = {s["key"]: s["count"] for s in report["funnel"]}
    assert steps["discovered"] == 5
    assert steps["qualified"] == 4          # plywood trader is not a buyer
    assert steps["reachable"] == 3          # Royal Confectioners has no contact
    assert steps["contacted"] == 2
    assert steps["replied"] == 1 and steps["interested"] == 1 and steps["converted"] == 0
    assert report["contacted_unqualified"] == 1
    assert report["funnel"][2]["pct_of_previous"] == 75.0

    channels = {c["channel"]: c for c in report["channels"]}
    assert channels["EMAIL"]["approached"] == 2 and channels["EMAIL"]["reply_rate"] == 50.0
    assert report["inflow"]["days"][-1]["Map discovery"] == 5
    leaks = {l["key"]: l["count"] for l in report["leaks"]}
    assert leaks["interested_open"] == 1
    assert leaks["hot_not_contacted"] >= 0
    assert leaks["no_contact_hot"] == 1
    assert report["by_source"][0]["label"] == "Map discovery"


def test_priority_sort_puts_reachable_ingredient_users_first(client):
    names = [i["business_name"] for i in client.get("/leads", params={"sort": "priority", "show": "all"}).json()["items"]]
    assert names[0] == "Agarwal Sweets"
    assert names[-1] == "Bharat Plywood Traders"


# ------------------------------------------------------------- reply tracker

def message(sender, subject, minutes_ago=0, failed=""):
    msg = Message()
    msg["From"] = sender
    msg["Subject"] = subject
    msg["Date"] = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%a, %d %b %Y %H:%M:%S +0000")
    msg["Message-ID"] = f"<{abs(hash((sender, subject)))}@test>"
    if failed:
        msg["X-Failed-Recipients"] = failed
    return msg


@pytest.fixture
def mailbox(ids, monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_USERNAME", "care@dhampurgreen.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password")
    for key, address in (("sweets", "a@agarwalsweets.in"), ("bakery", "hello@sunrise.in"), ("plywood", "s@bharatply.in")):
        log_message(ids[key], "EMAIL", "bakery", address, "Hello", "Body", "SENT")
        outreach.record_activity(ids[key], "APPROACH", channel="EMAIL")
    inbox = []
    monkeypatch.setattr(reply_tracker, "fetch_headers", lambda settings, since: iter(inbox))
    return inbox


def test_reply_moves_lead_to_replied(ids, mailbox):
    mailbox.extend([
        message("Ramesh <A@AgarwalSweets.in>", "Re: Pure sugar for your mithai"),
        message("hello@sunrise.in", "Automatic reply: on leave"),
        message("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification (Failure)",
                failed="s@bharatply.in"),
        message("stranger@example.com", "Hello"),
    ])
    result = reply_tracker.check_replies()
    assert result["status"] == "OK"
    assert (result["reply"], result["auto_reply"], result["bounce"]) == (1, 1, 1)

    sweets = outreach.get_outreach(ids["sweets"])["outreach"]
    assert sweets["status"] == "REVERTED" and sweets["outcome"] == "FOLLOW_UP"
    assert sweets["next_follow_up"] == date.today().isoformat()
    assert outreach.get_outreach(ids["bakery"])["outreach"]["status"] == "APPROACHED"

    # Each message is handled only once.
    assert reply_tracker.check_replies()["reply"] == 0


def test_unsubscribe_closes_lead(ids, mailbox):
    mailbox.append(message("hello@sunrise.in", "Please unsubscribe me"))
    reply_tracker.check_replies()
    state = outreach.get_outreach(ids["bakery"])["outreach"]
    assert state["status"] == "REVERTED" and state["outcome"] == "NOT_INTERESTED"


def test_reply_tracker_off_without_gmail(ids, monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "mock")
    assert reply_tracker.check_replies()["status"] == "OFF"


# ------------------------------------------------- follow-up emails & bounces

def _sent(lead_id, address, days_ago):
    when = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    with storage.get_connection() as con:
        con.execute(
            "INSERT INTO outreach_messages (lead_id, channel, audience, recipient, subject, body, status, created_at) "
            "VALUES (?, 'EMAIL', 'bakery', ?, 's', 'b', 'SENT', ?)", (lead_id, address, when))
        con.commit()


def test_follow_up_after_three_days_once(client, ids):
    _sent(ids["sweets"], "a@agarwalsweets.in", days_ago=4)   # due for a follow-up
    _sent(ids["bakery"], "hello@sunrise.in", days_ago=1)     # too recent
    p = client.post("/campaigns/preview", json={"filters": {}, "channel": "email"}).json()
    assert [r["business_name"] for r in p["sample"]] == ["Agarwal Sweets"]
    assert p["sample"][0]["follow_up"] is True
    assert p["skipped"]["already_emailed"] == 1
    assert p["skipped"]["not_relevant"] == 1  # plywood trader

    _sent(ids["sweets"], "a@agarwalsweets.in", days_ago=0)   # follow-up delivered: never a third
    p = client.post("/campaigns/preview", json={"filters": {}, "channel": "email"}).json()
    assert p["will_send"] == 0


def test_replied_lead_gets_no_follow_up(client, ids):
    _sent(ids["sweets"], "a@agarwalsweets.in", days_ago=5)
    outreach.record_activity(ids["sweets"], "RESPONSE", channel="EMAIL", outcome="FOLLOW_UP")
    p = client.post("/campaigns/preview", json={"filters": {}, "channel": "email"}).json()
    assert "Agarwal Sweets" not in [r["business_name"] for r in p["sample"]]


def test_bounced_address_is_skipped(client, ids):
    outreach.record_activity(ids["bakery"], "NOTE", channel="EMAIL",
                             notes="Email bounced: hello@sunrise.in does not accept mail - find another contact")
    p = client.post("/campaigns/preview", json={"filters": {}, "channel": "email"}).json()
    assert p["skipped"]["bounced"] == 1
    assert "Sunrise Bakery" not in [r["business_name"] for r in p["sample"]]


# --------------------------------------------- removed leads & sending mailbox

def test_junk_leads_are_removed_and_restorable(client, ids):
    removed = storage.archive_junk()
    assert removed == 1  # the plywood trader (buyer fit 0)
    names = [i["business_name"] for i in client.get("/leads", params={"show": "all"}).json()["items"]]
    assert "Bharat Plywood Traders" not in names
    gone = client.get("/leads", params={"archived": "true", "show": "all"}).json()["items"]
    assert [i["business_name"] for i in gone] == ["Bharat Plywood Traders"]
    assert client.get("/analytics/funnel").json()["funnel"][0]["count"] == 4  # counts skip removed leads

    client.post(f"/leads/{ids['plywood']}/archive", json={"archived": False})
    assert client.get("/leads", params={"archived": "true"}).json()["total"] == 0


def test_hotel_with_non_food_word_is_kept():
    lead = scored("The Eden Park Boutique Hotel", "hotel", phone="+919811122233")
    assert lead.buyer_fit_score > 0


def test_emailed_by_mailbox(client, ids):
    log_message(ids["sweets"], "EMAIL", "bakery", "a@agarwalsweets.in", "Hi", "Body", "SENT", sender="horeca2")
    log_message(ids["bakery"], "EMAIL", "bakery", "hello@sunrise.in", "Hi", "Body", "SENT", sender="care")
    by_name = {i["business_name"]: i for i in client.get("/leads", params={"show": "all"}).json()["items"]}
    assert by_name["Agarwal Sweets"]["emailed_by"] == "horeca2"
    assert by_name["Sunrise Bakery"]["emailed_by"] == "care"
    assert by_name["Fresh Mart"]["emailed_by"] is None
    only = client.get("/leads", params={"mailbox": "horeca2", "show": "all"}).json()["items"]
    assert [i["business_name"] for i in only] == ["Agarwal Sweets"]
