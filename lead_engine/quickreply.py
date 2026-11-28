"""
QuickReply.ai WhatsApp sending (Dhampur Green's WhatsApp Business provider).

Sends an APPROVED WhatsApp template from the Dhampur Green number through
POST https://app.quickreply.ai/api/whatsapp/send-template?templateId=...
(headers client-id / secret-key). Docs:
https://docs.quickreply.ai/developer/apis/send-template-api

.env
  QUICKREPLY_CLIENT_ID, QUICKREPLY_SECRET_KEY   Settings > Developers > API credentials
  QUICKREPLY_TEMPLATE_ID                         template > 3 dots > Copy Template Id
  QUICKREPLY_TEMPLATE_PARAMS                     body variables in order, e.g. {greeting_name},{city}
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


def config():
    params = os.getenv("QUICKREPLY_TEMPLATE_PARAMS", "{greeting_name}")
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
    missing = [label for key, label in (("client_id", "client ID"), ("secret_key", "secret key"),
                                        ("template_id", "template ID")) if not c[key]]
    return {
        "provider": "quickreply",
        "configured": bool(c["client_id"]),
        "ready": not missing,
        "missing": missing,
        "template_id": c["template_id"],
        "params": c["params"],
        "message": ("QuickReply ready: approved template sends from the Dhampur Green WhatsApp number"
                    if not missing else "QuickReply needs: " + ", ".join(missing)),
    }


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
        "params": [fill(p, values) for p in c["params"]] or [values["greeting_name"]],
        "name": (lead.get("contact_person") or lead.get("business_name") or "")[:100],
    }
    email = lead.get("contact_email") or lead.get("email")
    if email:
        body["email"] = email
    if c["media_url"]:
        body["link"] = c["media_url"]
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
    response = (session or requests).post(
        SEND_URL,
        params={"templateId": c["template_id"]},
        json=body,
        headers={"client-id": c["client_id"], "secret-key": c["secret_key"], "Content-Type": "application/json"},
        timeout=TIMEOUT,
    )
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


def handle_webhook(payload):
    """Delivery events update the message log; customer messages move the
    lead to Replied (or create an inbound lead for unknown numbers)."""
    from datetime import date

    from .inbound import save_inbound
    from .outreach import record_activity
    from .storage import get_connection, init_storage

    init_storage()
    event = str(payload.get("event") or "").upper()
    if event in ("SENT", "DELIVERED", "READ") and payload.get("id"):
        with get_connection() as con:
            cur = con.execute(
                "UPDATE outreach_messages SET status = ? WHERE provider_id = ? AND channel = 'WHATSAPP'",
                (event, str(payload["id"])),
            )
            con.commit()
        return {"ok": True, "updated": cur.rowcount, "event": event}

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
    if row["status"] != "REVERTED" and row["outcome"] not in ("NOT_INTERESTED", "CONVERTED"):
        record_activity(row["id"], "RESPONSE", channel="WHATSAPP", outcome="FOLLOW_UP",
                        next_follow_up=date.today().isoformat(), notes=note, created_by="QuickReply")
    else:
        record_activity(row["id"], "NOTE", channel="WHATSAPP", notes=note, created_by="QuickReply")
    return {"ok": True, "lead_id": row["id"]}
