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
    assert st["ready"] is False and st["missing"] == ["secret key", "template ID or audience template mapping"]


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


def test_verify_never_sends(client, monkeypatch):
    client.fake.reply, client.fake.status = {"error": "Bad Request: params are missing"}, 400
    r = client.post("/integrations/quickreply/verify").json()
    assert (r["login"], r["template"]) == (True, True)
    assert client.fake.calls[-1]["json"] == {}  # no recipient: nothing can go out
    client.fake.reply = {"error": "Bad Request: Template not found"}
    r = client.post("/integrations/quickreply/verify").json()
    assert (r["login"], r["template"]) == (True, False)
    client.fake.reply, client.fake.status = {"error": "Unauthorized"}, 401
    assert client.post("/integrations/quickreply/verify").json()["login"] is False
    client.fake.status = 503
    assert client.post("/integrations/quickreply/verify").json()["login"] is False


def test_test_send_and_network_error(client, monkeypatch):
    r = client.post("/integrations/quickreply/test", json={"phone": "98765 43210"})
    assert r.status_code == 200 and r.json()["to"] == "+919876543210"

    def down(*a, **k):
        raise quickreply.requests.ConnectionError("x")

    monkeypatch.setattr(quickreply.requests, "post", down)
    assert client.post("/leads/1/whatsapp/send", json={}).status_code == 400


def test_double_send_and_read_status_still_counts_as_messaged(client):
    assert client.post("/leads/1/whatsapp/send", json={}).status_code == 200
    hook = "/integrations/quickreply/webhook?token=tok"
    assert client.post(hook, json={"id": "msg-1", "event": "READ"}).json()["updated"] == 1
    assert client.post(hook, json={"id": "msg-1", "event": "DELIVERED"}).json()["updated"] == 0  # late event
    assert client.post("/leads/1/whatsapp/send", json={}).status_code == 409
    assert campaigns.sent_last_24h("whatsapp") == 1
    assert 1 in campaigns._already_contacted("whatsapp")[0]


def test_agent_messages_and_duplicates_are_not_replies(client):
    hook = "/integrations/quickreply/webhook?token=tok"
    client.post("/leads/1/whatsapp/send", json={})
    client.post(hook, json={"id": "a1", "phone": "+919876543210", "messageBy": "AGENT", "payload": {"text": "hi"}})
    client.post(hook, json={"id": "a2", "phone": "+919876543210", "event": "FAILED"})
    assert outreach.get_outreach(1)["outreach"]["status"] == "APPROACHED"
    msg = {"id": "u1", "phone": "+919876543210", "messageBy": "USER", "payload": {"_type": "USER_TEXT", "text": "Rate?"}}
    client.post(hook, json=msg)
    assert outreach.get_outreach(1)["outreach"]["status"] == "REVERTED"
    assert client.post(hook, json=msg).json()["ignored"] == "duplicate"


def test_stop_opts_out(client):
    hook = "/integrations/quickreply/webhook?token=tok"
    r = client.post(hook, json={"id": "s1", "phone": "+919876543210", "messageBy": "USER", "payload": {"text": "STOP"}})
    assert r.json()["opted_out"] is True
    assert outreach.get_outreach(1)["outreach"]["outcome"] == "NOT_INTERESTED"
    assert client.post("/leads/1/whatsapp/send", json={}).status_code == 409


def test_template_per_business_type(client):
    st = client.post("/integrations/quickreply/settings", json={"templates": {"confectioners": "tpl-sweets", "bakery": ""}}).json()
    assert st["templates"] == {"confectioners": "tpl-sweets"}
    client.post("/leads/1/whatsapp/send", json={})
    assert client.fake.calls[-1]["params"] == {"templateId": "tpl-sweets"}
    assert client.post("/integrations/quickreply/settings", json={"templates": {"bakery": "a;b=c"}}).status_code == 422
    quickreply.os.environ.pop("QUICKREPLY_TEMPLATES", None)
    assert quickreply.template_for({"audience": "confectioners"}) == "tpl-9"


def test_bulk_permission_only_for_people_who_contacted_us(client):
    def add(name, phone, text):
        return storage.upsert_lead(Lead(business_name=name, city="India", category="wholesale", phone=phone, source_name="Website",
                                        buyer_fit_score=85, buyer_fit_tier="HIGH", notes=f"Website contact form (1 Nov 2026): {text}"))

    buyer = add("Buyer", "+919000000001", "I want distributorship in Jaipur")
    add("Shopper", "+919000000002", "where is my order, not received")
    body = {"filters": {}, "channel": "whatsapp"}
    p = client.post("/campaigns/preview", json=body).json()
    assert p["will_send"] == 0 and p["permission_candidates"] == 1  # not the map lead, not the shopper
    ask = {"filters": {}, "evidence": "Tick box on the contact form", "confirmed": False}
    assert client.post("/campaigns/whatsapp-permission", json=ask).status_code == 422
    assert client.post("/campaigns/whatsapp-permission", json={**ask, "confirmed": True}).json() == {"recorded": 1}
    p = client.post("/campaigns/preview", json=body).json()
    assert p["will_send"] == 1 and p["permission_candidates"] == 0 and p["sample"][0]["lead_id"] == buyer
    assert client.post("/campaigns", json=body).status_code == 202
    assert len(client.fake.calls) == 1
