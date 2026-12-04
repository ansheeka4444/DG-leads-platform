import smtplib

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, emailer, message_templates, storage
from lead_engine.whatsapp_storage import init_whatsapp_storage


ENV_KEYS = ("EMAIL_MODE", "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "EMAIL_FROM", "EMAIL_FROM_NAME", "EMAIL_BCC") + tuple(
    f"{key}{sfx}" for sfx in ("_HORECA", "_HORECA2", "_MAILBOX4", "_MAILBOX5")
    for key in ("SMTP_USERNAME", "SMTP_PASSWORD", "EMAIL_FROM", "EMAIL_FROM_NAME")
)  # includes the extra mailboxes, so real ones from .env never leak into tests


class FakeGmail:
    password = "abcdefghijklmnop"
    sent = []

    def __init__(self, host, port, timeout=None):
        assert (host, port) == ("smtp.gmail.com", 587)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        if password != FakeGmail.password:
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

    def send_message(self, msg, to_addrs=None):
        FakeGmail.sent.append((msg, to_addrs))


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "gmail.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setattr(emailer, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(emailer, "OUTBOX_DIR", tmp_path / "outbox")
    monkeypatch.setattr(message_templates, "BANNER_DIR", tmp_path / "banners")
    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeGmail)
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    FakeGmail.sent = []
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()
    with TestClient(api.app) as test_client:
        test_client.tmp = tmp_path
        yield test_client
    for key in ENV_KEYS:  # connect_gmail sets real env vars; never leak them to other tests
        monkeypatch.delenv(key, raising=False)


def test_connect_with_app_password_goes_live(client):
    assert client.get("/outreach/status").json()["email"]["mode"] == "mock"

    r = client.post("/outreach/email/connect", json={"username": "Care@DhampurGreen.com", "password": "abcd efgh ijkl mnop"})
    assert r.status_code == 200, r.text
    status = r.json()
    assert status == {"mode": "smtp", "ready": True, "from": "care@dhampurgreen.com", "account": "care",
                      "message": "Sending as care@dhampurgreen.com via smtp.gmail.com"}
    assert "abcdefghijklmnop" not in r.text  # the password is never sent back

    env = (client.tmp / ".env").read_text()
    assert "EMAIL_MODE=smtp" in env and "SMTP_PASSWORD=abcdefghijklmnop" in env
    assert "SMTP_USERNAME=care@dhampurgreen.com" in env

    test = client.post("/outreach/email/test", json={})
    assert test.status_code == 200 and test.json()["status"] == "SENT"
    msg, to = FakeGmail.sent[0]
    assert to == ["care@dhampurgreen.com"]
    assert msg["From"] == "Team Dhampur Green <care@dhampurgreen.com>"
    assert any(part.get_content_type() == "image/jpeg" for part in msg.walk())


def test_wrong_password_explains_app_passwords(client):
    r = client.post("/outreach/email/connect", json={"username": "care@dhampurgreen.com", "password": "my-normal-password"})
    assert r.status_code == 400
    assert "App Password" in r.json()["detail"]
    assert not (client.tmp / ".env").exists() or "EMAIL_MODE=smtp" not in (client.tmp / ".env").read_text()
    assert client.get("/outreach/status").json()["email"]["mode"] == "mock"


def test_disconnect_returns_to_test_mode(client):
    client.post("/outreach/email/connect", json={"username": "care@dhampurgreen.com", "password": "abcdefghijklmnop"})
    status = client.post("/outreach/email/disconnect").json()
    assert status["mode"] == "mock"
    env = (client.tmp / ".env").read_text()
    assert "EMAIL_MODE=mock" in env and "abcdefghijklmnop" not in env


def test_invalid_inputs(client):
    assert client.post("/outreach/email/connect", json={"username": "not-an-email", "password": "abcdefghijklmnop"}).status_code == 400
    assert client.post("/outreach/email/connect", json={"username": "care@dhampurgreen.com", "password": "short"}).status_code == 400
    assert client.post("/outreach/email/test", json={"to": "nope"}).status_code == 422


def test_three_mailboxes_split_campaign(tmp_path, monkeypatch):
    """horeca@ / horeca2@ connect separately; 'all' splits leads, one email each."""
    from fastapi.testclient import TestClient

    import app as api
    from lead_engine import campaigns, discovery_state, emailer, message_templates, storage
    from lead_engine.models import Lead
    from lead_engine.whatsapp_storage import init_whatsapp_storage

    db = tmp_path / "multi.db"
    monkeypatch.setattr(storage, "DB_PATH", db)
    monkeypatch.setattr(discovery_state, "DB_PATH", db)
    monkeypatch.setattr(emailer, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(message_templates, "BANNER_DIR", tmp_path / "banners")
    monkeypatch.setattr(emailer, "verify_gmail_login", lambda u, p: None)
    monkeypatch.setattr(campaigns, "_launch", lambda target: target())
    monkeypatch.setattr(campaigns, "_sleep", lambda s: None)
    for key in ("SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_USERNAME_HORECA", "SMTP_PASSWORD_HORECA",
                "SMTP_USERNAME_HORECA2", "SMTP_PASSWORD_HORECA2", "SMTP_USERNAME_MAILBOX4", "SMTP_PASSWORD_MAILBOX4",
                "SMTP_USERNAME_MAILBOX5", "SMTP_PASSWORD_MAILBOX5", "EMAIL_FROM", "EMAIL_FROM_HORECA",
                "EMAIL_FROM_HORECA2", "EMAIL_FROM_MAILBOX4", "EMAIL_FROM_MAILBOX5"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("EMAIL_MODE", "smtp")

    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k):
            self.user = None

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, **k):
            pass

        def login(self, user, password):
            self.user = user

        def send_message(self, msg, to_addrs=None):
            sent.append((self.user, msg["From"], msg["To"]))

    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeSMTP)
    storage.init_storage()
    init_whatsapp_storage()
    for i in range(4):
        storage.upsert_lead(Lead(business_name=f"Shop {i} Sweets", city="Patna, Bihar, India", category="confectionery",
                                 email=f"buyer{i}@shop{i}.in", buyer_fit_score=80, buyer_fit_tier="HIGH"))
    with TestClient(api.app) as client:
        for account, address in (("care", "care@dhampurgreen.com"), ("horeca", "horeca@dhampurgreen.com"),
                                 ("horeca2", "horeca2@dhampurgreen.com")):
            r = client.post("/outreach/email/connect",
                            json={"username": address, "password": "abcd efgh ijkl mnop", "account": account})
            assert r.status_code == 200 and r.json()["ready"] is True, r.text
        accounts = client.get("/outreach/email/accounts").json()["accounts"]
        assert [a["connected"] for a in accounts] == [True, True, True, False, False]

        # Replace slot 1 (care@) with another address and fill slot 4.
        client.post("/outreach/email/disconnect", json={"account": "care"})
        r = client.post("/outreach/email/connect",
                        json={"username": "sales@dhampurgreen.com", "password": "abcd efgh ijkl mnop", "account": "care"})
        assert r.json()["from"] == "sales@dhampurgreen.com"
        r = client.post("/outreach/email/connect",
                        json={"username": "export@dhampurgreen.com", "password": "abcd efgh ijkl mnop", "account": "mailbox4"})
        assert r.status_code == 200 and r.json()["ready"] is True
        accounts = client.get("/outreach/email/accounts").json()["accounts"]
        assert [a["address"] for a in accounts if a["ready"]] == [
            "sales@dhampurgreen.com", "horeca@dhampurgreen.com", "horeca2@dhampurgreen.com", "export@dhampurgreen.com"]

        p = client.post("/campaigns/preview", json={"filters": {}, "channel": "email", "sender": "all"}).json()
        assert p["will_send"] == 4
        assert sorted(s["count"] for s in p["by_sender"]) == [1, 1, 1, 1]

        r = client.post("/campaigns", json={"filters": {}, "channel": "email", "sender": "all"})
        assert r.status_code == 202, r.text
        assert len(sent) == 4 and len({to for _, _, to in sent}) == 4          # one email per lead
        assert {user for user, _, _ in sent} == {"sales@dhampurgreen.com", "horeca@dhampurgreen.com",
                                                  "horeca2@dhampurgreen.com", "export@dhampurgreen.com"}
        assert all(user in frm for user, frm, _ in sent)                       # From = the sending mailbox

        # A single mailbox can be chosen too.
        p = client.post("/campaigns/preview",
                        json={"filters": {}, "channel": "email", "sender": "horeca", "skip_already_emailed": False}).json()
        assert [s["account"] for s in p["by_sender"]] == ["horeca"]
        # Each mailbox works individually: leads approached from the other
        # mailboxes still get horeca's email; only horeca's own lead is skipped.
        p = client.post("/campaigns/preview", json={"filters": {}, "channel": "email", "sender": "horeca"}).json()
        assert (p["will_send"], p["skipped"]["already_emailed"]) == (3, 1)
        assert {r["sender"] for r in p["sample"]} == {"horeca"}
        # "Split" still sends one email per lead in total.
        assert client.post("/campaigns/preview", json={"filters": {}, "channel": "email", "sender": "all"}).json()["will_send"] == 0

        # "each": no split. Every lead from every mailbox; the mailbox that
        # already emailed a lead above is not repeated (4 leads x 4 - 4 = 12).
        each = {"filters": {}, "channel": "email", "sender": "each"}
        p = client.post("/campaigns/preview", json=each).json()
        assert (p["will_send"], p["will_reach"]) == (12, 4)
        assert [s["count"] for s in p["by_sender"]] == [3, 3, 3, 3]
        # A lead that replied gets nothing more from the other mailboxes.
        from lead_engine import outreach
        lead_id = p["sample"][0]["lead_id"]
        outreach.record_activity(lead_id, "RESPONSE", channel="EMAIL", outcome="FOLLOW_UP")
        assert client.post("/campaigns/preview", json=each).json()["will_send"] == 9
        assert client.post("/campaigns", json=each).status_code == 202
        pairs = [(user, to) for user, _, to in sent]
        assert len(pairs) == 13 and len(set(pairs)) == 13
        # Everything went out: nothing left, and no immediate follow-up.
        p = client.post("/campaigns/preview", json=each).json()
        assert p["will_send"] == 0 and p["skipped"]["already_emailed"] == 4

        # 4 days later: one follow-up per lead, not one per mailbox, and only once.
        from datetime import datetime, timedelta, timezone
        with storage.get_connection() as con:
            con.execute("UPDATE outreach_messages SET created_at = ?",
                        ((datetime.now(timezone.utc) - timedelta(days=4)).isoformat(),))
            con.commit()
        p = client.post("/campaigns/preview", json=each).json()
        assert p["will_send"] == 3 and p["follow_ups"] == 3
        assert client.post("/campaigns", json=each).json()["sent"] == 3
        assert client.post("/campaigns/preview", json=each).json()["will_send"] == 0

        # The daily limit applies to each mailbox.
        monkeypatch.setenv("EMAIL_DAILY_LIMIT", "2")
        p = client.post("/campaigns/preview", json={**each, "skip_already_emailed": False}).json()
        assert all(s["count"] <= 2 for s in p["by_sender"]) and p["skipped"]["over_daily_limit"] > 0
        monkeypatch.setenv("EMAIL_DAILY_LIMIT", "450")

        # One broken mailbox does not stop the others.
        real = emailer.Mailer.__enter__
        monkeypatch.setattr(campaigns, "MAX_CONSECUTIVE_FAILURES", 2)

        def broken(self):
            if self.account == "care":
                raise RuntimeError("login refused")
            return real(self)

        monkeypatch.setattr(emailer.Mailer, "__enter__", broken)
        before = len(sent)
        r = client.post("/campaigns", json={**each, "skip_already_emailed": False}).json()
        assert r["status"] == "COMPLETED" and "login refused" in r["message"] and r["failed"] == 2
        assert {u for u, _, _ in sent[before:]} == {"horeca@dhampurgreen.com", "horeca2@dhampurgreen.com",
                                                    "export@dhampurgreen.com"}

        # Single lead: one email from each mailbox, the broken one is reported.
        before = len(sent)
        r = client.post(f"/leads/{lead_id}/email", json={"to": "x@shop.in", "subject": "Hello there",
                        "body": "A message long enough", "sender": "each"})
        assert r.status_code == 200 and len(sent) - before == 3 and len(r.json()["failed_from"]) == 1



def test_gmail_closing_the_connection_means_wrong_login(monkeypatch):
    """Gmail drops the connection on a bad login: explain it as a login problem."""
    import smtplib

    import pytest

    from lead_engine import emailer

    class Dropping:
        def __init__(self, *a, **k):
            pass

        def starttls(self, **k):
            pass

        def login(self, user, password):
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

        def quit(self):
            pass

    monkeypatch.setattr(emailer.smtplib, "SMTP", Dropping)
    with pytest.raises(ValueError, match="App Password"):
        emailer.verify_gmail_login("horeca2@dhampurgreen.com", "abcdefghijklmnop")


def test_normal_password_is_rejected_before_contacting_gmail(monkeypatch):
    import pytest

    from lead_engine import emailer

    monkeypatch.setattr(emailer, "verify_gmail_login", lambda u, p: (_ for _ in ()).throw(AssertionError("called")))
    with pytest.raises(ValueError, match="12 characters"):
        emailer.connect_gmail("horeca2@dhampurgreen.com", "MyPass@12345", account="horeca2")


def test_gmail_timeout_reconnects_once_but_5xx_does_not(monkeypatch):
    from email.message import EmailMessage

    calls = []

    class Flaky:
        def __init__(self, error):
            self.error = error

        def send_message(self, msg, to_addrs=None):
            calls.append(self.error)
            if self.error:
                raise self.error

    mailer = emailer.Mailer.__new__(emailer.Mailer)
    mailer.mode = "smtp"
    mailer.cfg = {"from_name": "Team", "from_email": "care@dhampurgreen.com", "bcc": []}
    connections = iter([Flaky(None)])
    monkeypatch.setattr(mailer, "_close", lambda: None, raising=False)
    monkeypatch.setattr(mailer, "_connect", lambda: setattr(mailer, "_smtp", next(connections)), raising=False)

    msg = EmailMessage()
    msg["To"], msg["From"] = "buyer@shop.in", "x@y.in"
    mailer._smtp = Flaky(smtplib.SMTPDataError(451, b"4.4.2 Timeout - closing connection"))
    assert mailer.send(msg)["status"] == "SENT" and len(calls) == 2

    mailer._smtp = Flaky(smtplib.SMTPDataError(550, b"5.1.1 User unknown"))
    with pytest.raises(smtplib.SMTPDataError):
        mailer.send(msg)
    assert len(calls) == 3
