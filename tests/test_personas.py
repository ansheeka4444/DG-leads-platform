import re
from email.message import Message

import pytest

from lead_engine import inbox_tidy, messaging, storage
from lead_engine.message_templates import resolve_banner
from lead_engine.models import Lead
from lead_engine.personas import PERSONAS, classify_persona, update_all


@pytest.mark.parametrize("category,name,persona", [
    ("bakery", "City Bakery", "home_baker"),
    ("cafe", "Chai Point", "chai_loyalist"),
    ("hotel", "Hotel Temple View", "chai_loyalist"),          # a common word never overrides a clear category
    ("restaurant", "Bodhi Greens Organic Vegan", "plant_based_eater"),
    ("confectionery", "Bhukhanlal Sweets", "festival_keeper"),
    ("caterer", "Gowri Catering", "festival_keeper"),
    ("supermarket", "Reliance Smart", "sugar_swapper"),
    ("ice_cream", "Giani's", "sugar_swapper"),
    ("supermarket", "Shree Pant Kirana Store", "everyday_household"),
    ("convenience", "Gowtham General Store", "everyday_household"),
    ("deli", "Mahalaxmi Store", "everyday_household"),
    ("general", "Raj Bakery", "home_baker"),
    ("health_food", "Dhanyam Organic shop", "clean_label_purist"),
    ("convenience", "Noorani Dry Fruits", "healthy_gifter"),
    ("supermarket", "Firstcry Store", "mindful_parent"),
    ("fast_food", "Ayush Sweets", "chai_loyalist"),           # "Ayush" is a name, not Ayurveda
    ("health_food", "Protein Factory", "gym_regular"),
    ("cafe", "St. Xavier's College Cafe", "gen_z_snacker"),
    ("food_industry", "Agro Foods", "clean_label_purist"),
])
def test_business_maps_to_the_persona_it_serves(category, name, persona):
    assert classify_persona(category, name, "Agra, Uttar Pradesh, India") == persona


def test_overseas():
    assert classify_persona("supermarket", "Patel Brothers Indian Grocery", "Edison, New Jersey, USA") == "nri_home_cook"
    assert classify_persona("supermarket", "Whole Foods", "Austin, Texas, USA") == "global_sweetener_shopper"


BANNED = re.compile(r"\b(healthy|healthier|guilt-free|superfood|sugar-free|detox|immunity|purif\w*|aids digestion|"
                    r"low-gi|glycemic|diabetic|weight loss|chemical-free|naturally better|energy boost|stamina|"
                    r"sulphur-free)\b", re.I)


def test_every_persona_pitch_follows_the_kit():
    assert len(PERSONAS) == 17 and [m["num"] for m in PERSONAS.values()] == list(range(1, 18))
    for key, meta in PERSONAS.items():
        text = " ".join((meta["email_subject"], meta["email_body"], meta["whatsapp_body"]))
        assert not BANNED.search(text), (key, BANNED.search(text).group(0))
        assert meta["image"].exists(), key
        assert "{greeting_name}" in meta["email_body"] and "{company_phone}" in meta["whatsapp_body"]
        assert re.split(r" \(|,| –", meta["hero_products"][0])[0].lower() in meta["email_body"].lower().replace("ready gift", "gift"), key


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "p.db")
    storage.init_storage()
    from lead_engine.whatsapp_storage import init_whatsapp_storage

    init_whatsapp_storage()
    return storage.upsert_lead(Lead(business_name="Sharma Bakers", city="Agra, Uttar Pradesh, India",
                                    category="bakery", email="sharmabakers@gmail.com"))


def test_draft_uses_the_persona_pitch_and_image(db):
    assert update_all()["changed"] >= 1
    lead = storage.get_lead_by_id(db)
    assert lead["persona"] == "home_baker"
    draft = messaging.draft_for_lead(lead)
    assert draft["audience"] == "home_baker" and draft["persona_label"] == "Home Baker"
    assert draft["email_subject"] == "Caramel notes, straight from the cane | Jaggery for Sharma Bakers"
    assert "Dear Sharma Bakers Team" in draft["email_body"] and "Muscovado" in draft["email_body"]
    assert resolve_banner("home_baker").name == "08_home_baker.jpg"
    assert "/outreach/banner/home_baker" in draft["banner_url"]
    # A chosen business-type template still wins.
    assert messaging.draft_for_lead(lead, audience="bakery")["audience"] == "bakery"
    assert storage.count_leads(persona="home_baker") == 1 and storage.count_leads(persona="start_here") == 1
    assert storage.count_leads(persona="chai_loyalist") == 0


def _mail(sender, subject, **headers):
    msg = Message()
    msg["From"], msg["Subject"] = sender, subject
    for key, value in headers.items():
        msg[key.replace("_", "-")] = value
    return msg


def test_inbox_keeps_only_real_replies(monkeypatch):
    monkeypatch.setenv("SENT_IN_INBOX", "0")
    emailed = {"cr@giani.example", "buyer@shop.example", "customercare@mart.example", "dead@shop.example"}
    on_leads = emailed | {"customercare@indiamart.com"}
    decide = lambda m: inbox_tidy.decide(m, "horeca2@dhampurgreen.com", emailed, on_leads)  # noqa: E731
    assert decide(_mail("Somveer <horeca2@dhampurgreen.com>", "Business Proposal")) == "sent_copy"
    assert decide(_mail("cr@giani.example", "Acknowledgement Mail Re: sugar")) == "auto_reply"
    assert decide(_mail("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification",
                        X_Failed_Recipients="dead@shop.example")) == "bounce"
    assert decide(_mail("customercare@mart.example", "BUSINESS REMINDER [TICKET #123]")) == "desk_reply"
    # Stay in the Inbox: real replies, a person at a desk, mail unrelated to outreach.
    assert decide(_mail("buyer@shop.example", "Re: Caramel notes")) is None
    assert decide(_mail("customercare@mart.example", "RE: Stock Dhampur Green")) is None
    assert decide(_mail("customercare@indiamart.com", "Weekly Update on Your Catalog")) is None
    assert decide(_mail("accounts@dhampurgreen.com", "Create a new bill")) is None


def test_all_mail_folder_found_in_any_language():
    class Box:
        def list(self):
            return "OK", [rb'(\HasNoChildren) "/" "INBOX"', rb'(\All \HasNoChildren) "/" "[Gmail]/Alle Nachrichten"']

    assert inbox_tidy._all_mail(Box()) == "[Gmail]/Alle Nachrichten"


def test_business_type_templates_follow_the_kit_too():
    from lead_engine.message_templates import DEFAULT_TEMPLATES

    for key, template in DEFAULT_TEMPLATES.items():
        text = " ".join(template.values())
        assert not BANNED.search(text), (key, BANNED.search(text).group(0))
        assert not re.search(r"\b(wholesome|health-conscious|pure sugar)\b", text, re.I), key


def test_start_here_personas_sort_first(db):
    storage.upsert_lead(Lead(business_name="Kumar Kirana Store", city="Agra, Uttar Pradesh, India",
                             category="convenience", email="kumar@gmail.com"))
    update_all()
    names = [r["business_name"] for r in storage.get_leads(sort="persona")]
    assert names == ["Sharma Bakers", "Kumar Kirana Store"]  # Home Baker (Start here) before Everyday Household (Caution)


def test_funnel_and_approach_per_persona(db):
    from lead_engine import funnel
    from lead_engine.outreach import record_activity

    update_all()
    record_activity(db, "APPROACH", channel="EMAIL", notes="test")
    rows = {r["key"]: r for r in funnel.persona_stats()}
    assert len(rows) == 17 and list(rows)[0] == "home_baker"  # Start here + leads first
    assert rows["home_baker"]["total"] == 1 and rows["home_baker"]["contacted"] == 1
    assert rows["home_baker"]["to_approach"] == 0 and rows["home_baker"]["approached_by"] == {"EMAIL": 1}
    assert rows["nri_home_cook"]["total"] == 0
    assert funnel.funnel_report(30)["by_persona"][0]["key"] == "home_baker"


def test_whatsapp_carries_the_persona_banner(db, monkeypatch):
    from lead_engine import campaigns, quickreply

    update_all()
    lead = storage.get_lead_by_id(db)
    monkeypatch.setenv("QUICKREPLY_PERSONA_MEDIA", "1")
    assert quickreply.persona_media_url(lead).endswith("/assets/personas/08_home_baker.jpg")
    monkeypatch.setenv("QUICKREPLY_PERSONA_MEDIA", "0")
    assert quickreply.persona_media_url(lead) == ""

    uploaded = []
    monkeypatch.setattr(campaigns.whatsapp, "get_provider_status", lambda: {"mode": "mock", "ready": True, "message": ""})
    monkeypatch.setattr(campaigns.whatsapp, "upload_media", lambda path: uploaded.append(path.name) or {"media_id": "m1"})
    monkeypatch.setattr(campaigns.whatsapp, "send_image_template", lambda to, media: {"status": "MOCK"})
    with campaigns._WhatsAppSender("test") as sender:
        sender.send({**lead, "audience": "bakery"}, "919876543210", None)
    assert uploaded == ["08_home_baker.jpg"]


def test_sent_mail_stays_in_sent_only_by_default(monkeypatch):
    monkeypatch.delenv("SENT_IN_INBOX", raising=False)
    sent = _mail("Somveer <horeca2@dhampurgreen.com>", "Business Proposal")
    assert inbox_tidy.decide(sent, "horeca2@dhampurgreen.com", set(), set()) == "sent_copy"
    monkeypatch.setenv("SENT_IN_INBOX", "1")
    assert inbox_tidy.decide(sent, "horeca2@dhampurgreen.com", set(), set()) is None

    class Box:
        def __init__(self):
            self.stored, self.searched = [], []

        def list(self):
            return "OK", [rb'(\HasNoChildren \Sent) "/" "[Gmail]/Sent Mail"']

        def select(self, name):
            self.selected = name

        def uid(self, cmd, *args):
            if cmd == "SEARCH":
                self.searched.append(args[1])
                return "OK", [b"5 6 7"]
            self.stored.append(args)
            return "OK", [b""]

    from datetime import date

    box = Box()
    assert inbox_tidy.hide_sent_from_inbox(box, date(2026, 12, 1)) == 3
    assert box.selected == '"[Gmail]/Sent Mail"' and box.searched == ['"in:inbox after:2026/12/01"']
    assert box.stored == [(b"5,6,7", "-X-GM-LABELS", r"(\Inbox)")]
    box = Box()
    assert inbox_tidy.show_sent_in_inbox(box, date(2026, 12, 1)) == 3
    assert box.stored == [(b"5,6,7", "+X-GM-LABELS", r"(\Inbox)")]


def test_funnel_next_steps_and_follow_up_dates(db):
    from datetime import date, timedelta

    from lead_engine import funnel, messaging
    from lead_engine.outreach import record_activity

    with storage.get_connection() as con:
        con.execute("UPDATE contact_recovery SET phone = '+919876543210' WHERE id = ?", (db,))
        con.commit()
    record_activity(db, "APPROACH", channel="EMAIL", next_follow_up="2020-01-01")  # an old date
    assert storage.count_leads(next_step="email") == 1  # emailed? no: no SENT email logged yet -> 0 emails < 2
    record_activity(db, "APPROACH", channel="EMAIL")  # a new touch moves the old follow-up date on
    outreach = storage.get_connection().execute("SELECT next_follow_up FROM lead_outreach WHERE lead_id = ?", (db,)).fetchone()
    assert outreach[0] >= (date.today() + timedelta(days=funnel.follow_up_days())).isoformat()
    assert storage.count_leads(next_step="email") == 0  # not due any more
    for _ in range(2):
        messaging.log_message(db, "EMAIL", "home_baker", "sharmabakers@gmail.com", "s", "b", "SENT")
    with storage.get_connection() as con:
        con.execute("UPDATE lead_outreach SET next_follow_up = '2020-01-01' WHERE lead_id = ?", (db,))
        con.commit()
    assert storage.count_leads(next_step="call") == 1  # 2 emails unanswered + a phone: call
    record_activity(db, "RESPONSE", channel="EMAIL", outcome="FOLLOW_UP")
    assert storage.count_leads(next_step="reply") == 1
    record_activity(db, "NOTE", notes="Called, sending price list")
    assert storage.count_leads(next_step="reply") == 0  # acted on
    assert [s["key"] for s in funnel.funnel_report(30)["next_steps"]] == ["reply", "call", "email", "first_call"]


def test_big_buyers_and_factories_get_the_business_pitch():
    from lead_engine.messaging import template_key_for

    shop = {"category": "bakery", "business_name": "Raj Bakery", "city": "Agra", "audience": "bakery", "persona": "home_baker"}
    assert template_key_for(shop) == "home_baker"  # a shop: its consumer persona's pitch
    assert template_key_for({**shop, "big_buyer": True}) == "bakery"  # a chain's purchase team: the business pitch
    factory = {"category": "food_industry", "business_name": "Agro Foods", "audience": "manufacturers",
               "persona": "clean_label_purist"}
    assert template_key_for(factory) == "manufacturers"
    assert template_key_for(factory, audience="home_baker") == "home_baker"  # a chosen template still wins
