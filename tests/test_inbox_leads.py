"""Website contact-form enquiries -> inbound leads."""

from email.message import EmailMessage

import pytest

from lead_engine import discovery_state, inbox_leads, storage
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.mark.parametrize("text,kind", [
    ("Please share price list for 500 kg jaggery for our sweets shop", "buyer"),
    ("We want distributorship of Dhampur Green products in Kanpur", "buyer"),
    ("Need 200 Diwali hampers for corporate gifting", "buyer"),
    ("We manufacture biscuits and need 2 tonnes brown sugar monthly, send quotation", "buyer"),
    ("We are a leading manufacturer of jaggery cubes. Share vendor registration details", "supplier"),
    ("My order 1043 is not delivered yet, please help", "support"),
    ("We can get your website on the first page of Google with SEO", "spam"),
    ("Hello, nice products", "other"),
])
def test_classify(text, kind):
    assert inbox_leads.classify(text) == kind


def shopify_email(name, mail, phone, body, msg_id="<a1@shopify>", date="Fri, 27 Nov 2026 18:26:00 +0530"):
    msg = EmailMessage()
    msg["From"] = "Shopify <mailer@shopify.com>"
    msg["Subject"] = "New customer message on 27 November 2026 at 6:26 pm"
    msg["Message-ID"] = msg_id
    msg["Date"] = date
    msg.set_content(
        "You received a new message from your online store's contact form.\n"
        f"Country Code:\nIN\nName:\n{name}\nEmail:\n{mail}\nPhone:\n{phone}\nBody:\n{body}\n"
        "-----------------------------------------------------------------\n"
        "You can enable spam filtering for contact forms in online store preferences.\n"
    )
    return msg.as_bytes()


def test_parse_contact_form():
    raw = shopify_email("Ravi Gupta", "ravi@guptasweets.in", "+91 98765 43210",
                        "Hi, I am from Gupta Sweets in Lucknow. Need 300 kg jaggery monthly.")
    e = inbox_leads.parse_contact_form(raw)
    assert (e["name"], e["email"], e["phone"]) == ("Ravi Gupta", "ravi@guptasweets.in", "+91 98765 43210")
    assert e["company"] == "Gupta Sweets"
    assert e["message"].startswith("Hi, I am from Gupta Sweets")
    assert "jaggery" in e["products"]


@pytest.fixture
def db(tmp_path, monkeypatch):
    db_path = tmp_path / "inbox_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_USERNAME", "care@dhampurgreen.com")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    storage.init_storage()
    init_whatsapp_storage()
    return db_path


def test_sync_imports_buyers_only_once(db, monkeypatch):
    mails = [
        shopify_email("Ravi Gupta", "ravi@guptasweets.in", "9876543210", "Need 300 kg jaggery monthly for our sweets shop", "<1@s>"),
        shopify_email("Pranali", "p@fpo.in", "9811111111", "We are a leading manufacturer of jaggery. Vendor registration please", "<2@s>"),
        shopify_email("Old Buyer", "old@shop.in", "9822222222", "Bulk price list for brown sugar please", "<3@s>",
                      date="Mon, 01 Jun 2026 10:00:00 +0530"),
    ]
    monkeypatch.setattr(inbox_leads, "_fetch", lambda settings, since: iter(mails))
    result = inbox_leads.sync(days=365)
    assert (result["buyer"], result["supplier"]) == (2, 1)
    with storage.get_connection() as con:
        leads = {r["business_name"]: r for r in con.execute(
            "SELECT l.business_name, l.source_name, o.next_follow_up FROM contact_recovery l "
            "JOIN lead_outreach o ON o.lead_id = l.id").fetchall()}
    assert set(leads) == {"Ravi Gupta", "Old Buyer"}
    assert leads["Ravi Gupta"]["source_name"] == "Website"
    assert leads["Old Buyer"]["next_follow_up"] is None  # old enquiry: no follow-up flood
    assert inbox_leads.sync(days=365)["buyer"] == 0  # processed once
    assert inbox_leads.stats()["by_kind"] == {"buyer": 2, "supplier": 1}
