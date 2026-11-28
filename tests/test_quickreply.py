"""QuickReply WhatsApp: template sends, campaigns, webhook (all simulated)."""

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import campaigns, discovery_state, emailer, message_templates, outreach, quickreply, storage
from lead_engine.models import Lead
from lead_engine.whatsapp_storage import init_whatsapp_storage


class Resp:
    def __init__(self, payload, status=200):
        self.payload, self.status_code, self.text = payload, status, str(payload)

    def json(self):
        return self.payload


class FakeQR:
    def __init__(self, reply=None, status=200):
        self.calls, self.reply, self.status = [], reply or {"id": "msg-1", "status": "SENT"}, status

    def post(self, url, params=None, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "json": json, "headers": headers})
        return Resp(self.reply, self.status)


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "qr_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setattr(emailer, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(message_templates, "BANNER_DIR", tmp_path / "banners")
    monkeypatch.setattr(campaigns, "_launch", lambda target: target())
    monkeypatch.setattr(campaigns, "_sleep", lambda s: None)
    monkeypatch.delenv("WHATSAPP_MODE", raising=False)
    for key, value in {"QUICKREPLY_CLIENT_ID": "cid", "QUICKREPLY_SECRET_KEY": "sk", "QUICKREPLY_TEMPLATE_ID": "tpl-9",
                       "QUICKREPLY_TEMPLATE_PARAMS": "{greeting_name},{city}", "QUICKREPLY_MEDIA_URL": "",
                       "QUICKREPLY_BUTTON_PARAM": "", "QUICKREPLY_WEBHOOK_TOKEN": "tok"}.items():
        monkeypatch.setenv(key, value)
    fake = FakeQR()
    monkeypatch.setattr(quickreply.requests, "post", fake.post)
    storage.init_storage()
    init_whatsapp_storage()
    storage.upsert_lead(Lead(business_name="Agarwal Sweets", city="Patna, Bihar, India", category="confectionery",
                             phone="+919876543210", buyer_fit_score=80, buyer_fit_tier="HIGH"))
    with TestClient(api.app) as c:
        c.fake = fake
        yield c


def test_e164():
    assert quickreply.e164("98765 43210") == "+919876543210"
    assert quickreply.e164("+91 98765-43210") == "+919876543210"
    assert quickreply.e164("123") == ""


def test_status_lists_missing(monkeypatch):
    monkeypatch.setenv("QUICKREPLY_SECRET_KEY", "")
    monkeypatch.setenv("QUICKREPLY_TEMPLATE_ID", "")
    st = quickreply.status()
    assert st["ready"] is False and st["missing"] == ["secret key", "template ID"]


def test_single_send_uses_template_and_logs(client):
    r = client.post("/leads/1/whatsapp/send", json={"created_by": "Kunal"})
    assert r.status_code == 200, r.text
    call = client.fake.calls[0]
    assert call["params"] == {"templateId": "tpl-9"}
    assert call["headers"]["client-id"] == "cid" and call["headers"]["secret-key"] == "sk"
    assert call["json"]["to"] == "+919876543210"
    assert call["json"]["params"] == ["Agarwal Sweets Team", "Patna"]
    lead = client.get("/leads/1").json()
    assert lead["outreach_status"] == "APPROACHED" and lead["last_channel"] == "WHATSAPP"


def test_whatsapp_error_is_reported(client):
    client.fake.reply, client.fake.status = {"id": "m", "state": "NOT_SENT", "reason": "Number not on WhatsApp"}, 400
    r = client.post("/leads/1/whatsapp/send", json={})
    assert r.status_code == 400 and "Number not on WhatsApp" in r.json()["detail"]


def test_campaign_sends_through_quickreply(client):
    from lead_engine.whatsapp_storage import get_connection as wa_con  # noqa: F401
    r = client.post("/whatsapp/consent/1", json={"consent_status": "OPTED_IN", "consent_confirmed": True, "consent_source": "WhatsApp chat",
                                                 "consent_evidence": "Asked for price list on WhatsApp"})
    assert r.status_code == 200, r.text
    preview = client.post("/campaigns/preview", json={"filters": {}, "channel": "whatsapp"}).json()
    assert preview["mode"] == "quickreply" and preview["ready"] is True and preview["will_send"] == 1
    r = client.post("/campaigns", json={"filters": {}, "channel": "whatsapp"})
    assert r.status_code == 202, r.text
    assert len(client.fake.calls) == 1


def test_webhook_delivery_and_reply(client):
    client.post("/leads/1/whatsapp/send", json={})
    assert client.post("/integrations/quickreply/webhook?token=bad", json={}).status_code == 403
    r = client.post("/integrations/quickreply/webhook?token=tok", json={"id": "msg-1", "event": "READ"})
    assert r.json()["updated"] == 1
    client.post("/integrations/quickreply/webhook?token=tok",
                json={"phone": "+919876543210", "name": "Ravi", "message": {"text": "Please send price list"}})
    state = outreach.get_outreach(1)["outreach"]
    assert state["status"] == "REVERTED" and state["outcome"] == "FOLLOW_UP"
    # Unknown number -> new inbound lead
    r = client.post("/integrations/quickreply/webhook?token=tok",
                    json={"phone": "+919000011111", "name": "New Buyer", "message": "Bulk jaggery rate?"})
    assert r.json()["created"] is True


def test_settings_saved(client):
    st = client.post("/integrations/quickreply/settings", json={"template_id": "tpl-new"}).json()
    assert st["template_id"] == "tpl-new"
