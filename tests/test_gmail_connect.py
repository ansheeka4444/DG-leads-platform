import smtplib

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, emailer, message_templates, storage
from lead_engine.whatsapp_storage import init_whatsapp_storage


ENV_KEYS = ("EMAIL_MODE", "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "EMAIL_FROM", "EMAIL_FROM_NAME", "EMAIL_BCC")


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
    assert status == {"mode": "smtp", "ready": True, "from": "care@dhampurgreen.com",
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
