"""
QuickReply.ai WhatsApp sending (Dhampur Green's WhatsApp Business provider).

Sends an APPROVED WhatsApp template from the Dhampur Green number through
POST https://app.quickreply.ai/api/whatsapp/send-template?templateId=...
(headers client-id / secret-key). Docs:
https://docs.quickreply.ai/developer/apis/send-template-api

.env
  QUICKREPLY_CLIENT_ID, QUICKREPLY_SECRET_KEY   Settings > Developers > API credentials
  QUICKREPLY_TEMPLATE_ID                         template > 3 dots > Copy Template Id
  QUICKREPLY_TEMPLATE_PARAMS                     body variables in order, e.g. {greeting_name},{city} (empty = none)
  QUICKREPLY_MEDIA_URL                           public image URL for image templates
  QUICKREPLY_BUTTON_PARAM                        dynamic website-button suffix, if any
  QUICKREPLY_WEBHOOK_TOKEN                       secret for the delivery / reply webhook

Delivery (DELIVERED / READ) and customer replies arrive on the webhook
(QuickReply Settings > Webhooks -> https://<your dashboard>/integrations/quickreply/webhook?token=...).
"""

import os
import re

import requests
from dotenv import load_dotenv

from .config import PROJECT_ROOT
from .message_templates import fill, lead_values

load_dotenv(PROJECT_ROOT / ".env")

SEND_URL = "https://app.quickreply.ai/api/whatsapp/send-template"
TIMEOUT = 30


class QuickReplyError(RuntimeError):
    pass


def audience_templates():
    """QUICKREPLY_TEMPLATES=bakery=ID;retail=ID -> one template per business type."""
    pairs = (p.split("=", 1) for p in os.getenv("QUICKREPLY_TEMPLATES", "").split(";") if "=" in p)
    return {k.strip(): v.strip() for k, v in pairs if k.strip() and v.strip()}


def template_for(lead):
    """The lead's business-type template, else the default one."""
    return audience_templates().get(lead.get("audience") or "") or config()["template_id"]


PERSONA_MEDIA_BASE = "https://raw.githubusercontent.com/ansheeka4444/DG-leads-platform/main/assets/personas/"


def persona_media_url(lead):
    """Public link to the lead's persona banner, sent as the template's header
    image. Only for an image-header template: switch on with
    QUICKREPLY_PERSONA_MEDIA=1 (a text-only template rejects a media link)."""
    if os.getenv("QUICKREPLY_PERSONA_MEDIA", "0").strip() != "1":
        return ""
    from .personas import PERSONAS, persona_for

    meta = PERSONAS.get(persona_for(lead))
    if not meta:
        return ""
    base = os.getenv("PERSONA_MEDIA_BASE", PERSONA_MEDIA_BASE).strip()
    return base.rstrip("/") + "/" + meta["image"].name


def config():
    params = os.getenv("QUICKREPLY_TEMPLATE_PARAMS", "")
    return {
        "client_id": os.getenv("QUICKREPLY_CLIENT_ID", "").strip(),
        "secret_key": os.getenv("QUICKREPLY_SECRET_KEY", "").strip(),
        "template_id": os.getenv("QUICKREPLY_TEMPLATE_ID", "").strip(),
        "params": [p.strip() for p in params.split(",") if p.strip()],
        "media_url": os.getenv("QUICKREPLY_MEDIA_URL", "").strip(),
        "button_param": os.getenv("QUICKREPLY_BUTTON_PARAM", "").strip(),
        "webhook_token": os.getenv("QUICKREPLY_WEBHOOK_TOKEN", "").strip(),
    }


def status():
    c = config()
    templates = audience_templates()
    missing = [label for key, label in (("client_id", "client ID"), ("secret_key", "secret key")) if not c[key]]
    if not c["template_id"] and not templates:
        missing.append("template ID or audience template mapping")
    return {
        "provider": "quickreply",
        "configured": bool(c["client_id"]),
        "ready": not missing,
        "missing": missing,
        "template_id": c["template_id"],
        "templates": templates,
        "params": c["params"],
        "message": ("QuickReply ready: approved template sends from the Dhampur Green WhatsApp number"
                    if not missing else "QuickReply needs: " + ", ".join(missing)),
    }


def _headers(c):
    return {"client-id": c["client_id"], "secret-key": c["secret_key"], "Content-Type": "application/json"}


def _probe(template_id, c):
    """POST without a recipient or variables: QuickReply checks the login and
    the template first, and nothing can be sent. -> (HTTP status, reason)."""
    response = requests.post(SEND_URL, params={"templateId": template_id}, json={}, headers=_headers(c), timeout=TIMEOUT)
    try:
        reason = str(response.json().get("error") or response.json().get("reason") or "")
    except ValueError:
        reason = response.text[:200]
    return response.status_code, reason


def verify():
    """Check the login and the template ID with QuickReply without sending."""
    c = config()
    result = {"login": False, "template": False, "message": ""}
    if not (c["client_id"] and c["secret_key"]):
        return {**result, "message": "Client ID and secret key are needed"}
    mapped_templates = audience_templates()
    template_ids = list(dict.fromkeys(([c["template_id"]] if c["template_id"] else []) + list(mapped_templates.values())))
    try:
        code, reason = _probe(template_ids[0] if template_ids else "login-check-only", c)
    except requests.RequestException:
        return {**result, "message": "Could not reach QuickReply, check the internet connection"}
    if code == 401:
        return {**result, "message": "QuickReply rejected the client ID / secret key"}
    if code >= 500 or code == 429:
        return {**result, "message": f"QuickReply is not answering right now (HTTP {code}), try again"}
    result["login"] = True
    if not template_ids:
        return {**result, "message": "Login works. Add a default template ID or audience template mapping to start sending"}
    if "template not found" in reason.lower():
        return {**result, "message": "Login works, but QuickReply does not know this template ID. Copy it again: Templates > 3 dots > Copy Template ID"}
    from .audiences import audience_label

    unknown = []
    for audience, template in mapped_templates.items():
        try:
            if "template not found" in _probe(template, c)[1].lower():
                unknown.append(audience_label(audience, short=True))
        except requests.RequestException:
            return {**result, "message": "Could not reach QuickReply, check the internet connection"}
    if unknown:
        return {**result, "message": "QuickReply does not know the template ID for: " + ", ".join(unknown)}
    return {**result, "template": True, "message": f"Login and {len(template_ids)} template(s) found: ready to send a test"}


def e164(phone):
    """Indian mobile -> +91XXXXXXXXXX (QuickReply wants E.164, no spaces)."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    return f"+{digits}" if len(digits) >= 11 else ""


def build_body(lead, to):
    c = config()
    values = lead_values(lead)
    body = {
        "to": e164(to),
        # Some approved templates have no body variables. An empty configured
        # list must stay empty; silently injecting a greeting makes QuickReply
        # reject those sends with "There are extra params".
        "params": [fill(p, values) for p in c["params"]],
        "name": (lead.get("contact_person") or lead.get("business_name") or "")[:100],
    }
    email = lead.get("contact_email") or lead.get("email")
    if email:
        body["email"] = email
    media = persona_media_url(lead) or c["media_url"]
    if media:
        body["link"] = media
    if c["button_param"]:
        body["button_params"] = [fill(c["button_param"], values)]
    return body


def send_template(lead, to, session=None):
    """Send the approved template to one number -> {'status': 'SENT', 'id': ...}."""
    c = config()
    st = status()
    if not st["ready"]:
        raise QuickReplyError(st["message"])
    body = build_body(lead, to)
    if not body["to"]:
        raise QuickReplyError("Not a valid WhatsApp number")
    try:
        response = (session or requests).post(
            SEND_URL, params={"templateId": template_for(lead)}, json=body, headers=_headers(c), timeout=TIMEOUT)
    except requests.Timeout:
        # It may have gone out: never retried automatically.
        raise QuickReplyError("QuickReply did not answer in time. Check the chat in QuickReply before sending again")
    except requests.RequestException:
        raise QuickReplyError("Could not reach QuickReply, check the internet connection")
    try:
        data = response.json()
    except ValueError:
        data = {"error": response.text[:300]}
    if response.status_code == 401:
        raise QuickReplyError("QuickReply rejected the client ID / secret key (Unauthorized)")
    if response.status_code != 200 or data.get("state") == "NOT_SENT" or data.get("error"):
        reason = data.get("reason") or data.get("error") or f"HTTP {response.status_code}"
        if "button_params" in str(reason):
            reason += " - set QUICKREPLY_BUTTON_PARAM for the template's dynamic website button"
        raise QuickReplyError(f"QuickReply did not send: {reason}")
    return {"status": "SENT", "id": data.get("id"), "to": body["to"], "params": body["params"]}


# ------------------------------------------------------------------ webhook

def _tail10(phone):
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 10 else ""


def _message_text(payload):
    for key in ("message", "text", "body", "payload", "content"):
        value = payload.get(key)
        if isinstance(value, dict):
            value = value.get("text") or value.get("body") or value.get("caption")
        if isinstance(value, str) and value.strip():
            return value.strip()[:500]
    return ""


_ORDER = {"SENT": 1, "DELIVERED": 2, "READ": 3}
STOP_RE = re.compile(r"^\s*(stop|unsubscribe|opt[ -]?out|remove me|band karo|mat bhejo|stop promotions?)\b", re.I)


def handle_webhook(payload):
    """Delivery events update the message log; customer messages move the
    lead to Replied (or create an inbound lead for unknown numbers)."""
    from datetime import date

    from .inbound import save_inbound
    from .outreach import record_activity
    from .storage import get_connection, init_storage

    init_storage()
    event = str(payload.get("event") or "").upper()
    if event in _ORDER and payload.get("id"):
        # Events can arrive out of order: never go back from READ to DELIVERED.
        lower = [s for s, rank in _ORDER.items() if rank < _ORDER[event]] + [event]
        with get_connection() as con:
            cur = con.execute(
                "UPDATE outreach_messages SET status = ? WHERE provider_id = ? AND channel = 'WHATSAPP' "
                f"AND status IN ({', '.join('?' for _ in lower)})",
                (event, str(payload["id"]), *lower),
            )
            con.commit()
        return {"ok": True, "updated": cur.rowcount, "event": event}
    # Only what the customer wrote is a reply: not our agents, bots or other events.
    author = str(payload.get("messageBy") or "").upper()
    if event or (author and author != "USER"):
        return {"ok": True, "ignored": event or author}
    if payload.get("id"):  # QuickReply may deliver the same message twice
        with get_connection() as con:
            con.execute("CREATE TABLE IF NOT EXISTS quickreply_events (id TEXT PRIMARY KEY, received_at TEXT)")
            new = con.execute("INSERT OR IGNORE INTO quickreply_events VALUES (?, datetime('now'))",
                              (str(payload["id"]),)).rowcount
            con.commit()
        if not new:
            return {"ok": True, "ignored": "duplicate"}

    phone = payload.get("phone") or payload.get("from") or payload.get("to") or ""
    tail = _tail10(phone)
    if not tail:
        return {"ok": True, "ignored": "no phone"}
    text = _message_text(payload)
    with get_connection() as con:
        row = con.execute(
            """
            SELECT l.id, COALESCE(o.status, 'TO_APPROACH') AS status, o.outcome
            FROM contact_recovery l LEFT JOIN lead_outreach o ON o.lead_id = l.id
            WHERE substr(replace(replace(replace(COALESCE(l.phone, ''), '+', ''), ' ', ''), '-', ''), -10) = ?
               OR substr(replace(replace(replace(COALESCE(o.contact_phone, ''), '+', ''), ' ', ''), '-', ''), -10) = ?
               OR substr(COALESCE(l.whatsapp, ''), -10) = ?
            ORDER BY l.id LIMIT 1
            """,
            (tail, tail, tail),
        ).fetchone()
    note = f"Replied on WhatsApp: {text}" if text else "Replied on WhatsApp"
    if row is None:
        result = save_inbound({"source": "Inbound", "external_id": f"quickreply:{payload.get('id') or tail}",
                               "name": payload.get("name") or "", "phone": e164(phone),
                               "email": payload.get("email") or "", "message": f"WhatsApp chat: {text}"})
        return {"ok": True, "lead_id": result["lead_id"], "created": result["created"]}
    if STOP_RE.match(text):
        from .whatsapp_storage import set_lead_consent

        set_lead_consent(row["id"], "OPTED_OUT", "WhatsApp reply", text)
        record_activity(row["id"], "RESPONSE", channel="WHATSAPP", outcome="NOT_INTERESTED",
                        notes=f"Asked to stop on WhatsApp: {text}", created_by="QuickReply")
        return {"ok": True, "lead_id": row["id"], "opted_out": True}
    if row["status"] != "REVERTED" and row["outcome"] not in ("NOT_INTERESTED", "CONVERTED"):
        record_activity(row["id"], "RESPONSE", channel="WHATSAPP", outcome="FOLLOW_UP",
                        next_follow_up=date.today().isoformat(), notes=note, created_by="QuickReply")
    else:
        record_activity(row["id"], "NOTE", channel="WHATSAPP", notes=note, created_by="QuickReply")
    return {"ok": True, "lead_id": row["id"]}
