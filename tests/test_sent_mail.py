from email.message import Message

import pytest

from lead_engine import outreach, sent_mail, storage
from lead_engine.messaging import log_message
from lead_engine.models import Lead


def _sent(to, subject="Sugar supply", msg_id="<m1@gmail>", cc=""):
    msg = Message()
    msg["To"], msg["Subject"], msg["Message-ID"] = to, subject, msg_id
    if cc:
        msg["Cc"] = cc
    return msg


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "s.db")
    storage.init_storage()
    monkeypatch.setattr(sent_mail, "connected_mailboxes", lambda: [
        {"account": "care", "username": "care@dhampurgreen.com", "host": "imap.gmail.com", "password": "x"}])

    def add(name, mail):
        return storage.upsert_lead(Lead(business_name=name, city="Agra", category="bakery", email=mail))

    return {"a": add("A Bakery", "a@bakery.in"), "b": add("B Sweets", "b@sweets.in"),
            "c": add("C Hotel", "c@hotel.in")}


def test_gmail_sent_mail_marks_approached_once(db, monkeypatch):
    log_message(db["c"], "EMAIL", None, "c@hotel.in", "From dashboard", "x", "SENT")
    outreach.record_activity(db["c"], "APPROACH", channel="EMAIL")
    inbox = [_sent("A <a@bakery.in>", cc="team@dhampurgreen.com, stranger@x.com"),
             _sent("c@hotel.in", msg_id="<m2@gmail>")]
    monkeypatch.setattr(sent_mail, "fetch_sent", lambda settings, since: iter(inbox))

    assert sent_mail.sync()["approached"] == 1
    assert outreach.get_outreach(db["a"])["outreach"]["status"] == "APPROACHED"
    assert outreach.get_outreach(db["b"])["outreach"]["status"] == "TO_APPROACH"
    with storage.get_connection() as con:
        assert con.execute("SELECT COUNT(*) FROM outreach_messages WHERE recipient = 'c@hotel.in'").fetchone()[0] == 1
        assert con.execute("SELECT created_by FROM outreach_messages WHERE lead_id = ?", (db["a"],)).fetchone()[0] == "Gmail"
    assert sent_mail.sync()["approached"] == 0


def test_sent_folder_found_by_flag():
    class Box:
        def list(self):
            return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Sent) "/" "[Gmail]/Enviados"']

    assert sent_mail._sent_folder(Box()) == "[Gmail]/Enviados"
