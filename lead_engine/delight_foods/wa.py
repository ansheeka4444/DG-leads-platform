"""
Automatic WhatsApp for Delight Foods business (B2B) leads, through Meta's WhatsApp Cloud API.

One message per lead: an approved MARKETING template "delight_trade_intro" with the persona banner as
its picture, the lead's first name and the persona pitch, and SAMPLE / CATALOGUE / STOP quick replies.
WhatsApp only allows business-started chats through an approved template, so there are no follow-ups;
the team carries on the chat once the lead answers.

Guard rails
  * only business leads with Delight fit >= 50 and an Indian mobile number; each number once
  * a daily limit (default 30) and sending hours (10:00-19:00)
  * never a lead that wrote STOP (to email or WhatsApp) or is marked lost / won
  * each send claims the lead first (SQLite), so two processes never double-send

Setup (Studio > Channels > WhatsApp): Phone number ID, WhatsApp Business Account ID and a permanent
access token from Meta (WhatsApp Manager / developers.facebook.com > WhatsApp > API Setup).
Replies (STOP / SAMPLE) are read through the webhook /webhook/whatsapp once the Studio has a public URL.
"""

import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime

import requests

from . import fit, personas, store, visuals

log = logging.getLogger("delight.wa")

GRAPH = "https://graph.facebook.com/v23.0"
TEMPLATE = "delight_trade_intro"
LANGUAGE = "en"
BODY = ("Namaste {{1}}, this is Team Delight Foods. {{2}}\n\n"
        "Reply SAMPLE and we will send a free tasting box, or CATALOGUE for our trade price list. "
        "Reply STOP if you do not want WhatsApp messages from us.")
FOOTER = "Delight Foods · delightfoods.com"
EXTRA_COLUMNS = {"wa_status": "TEXT", "wa_sent_at": "TEXT", "wa_message_id": "TEXT", "wa_claim": "TEXT"}
MOBILE = re.compile(r"^91[6-9]\d{9}$")
INTEREST = re.compile(r"\b(sample|catalogue|catalog|price|prices|rate|rates|interested|quote|call me|send)\b", re.I)
STOP = re.compile(r"\b(stop|unsubscribe|not interested|remove me|don'?t (message|msg|text)|no thanks)\b", re.I)
TIMEOUT = 30


# ------------------------------------------------------------------ setup / settings

def init():
    store.init()
    with store.connect() as con:
        have = {r[1] for r in con.execute("PRAGMA table_info(leads)")}
        for col, kind in {**EXTRA_COLUMNS, "unsubscribed": "INTEGER DEFAULT 0"}.items():
            if col not in have:
                con.execute(f"ALTER TABLE leads ADD COLUMN {col} {kind}")


def cfg():
    saved = store.get_setting("wa_cfg", {}) or {}
    return {"token": os.getenv("DELIGHT_WA_TOKEN", "").strip() or saved.get("token", ""),
            "phone_number_id": os.getenv("DELIGHT_WA_PHONE_ID", "").strip() or saved.get("phone_number_id", ""),
            "waba_id": os.getenv("DELIGHT_WA_WABA_ID", "").strip() or saved.get("waba_id", ""),
            "app_secret": os.getenv("DELIGHT_WA_APP_SECRET", "").strip() or saved.get("app_secret", ""),
            "number": saved.get("number", ""), "name": saved.get("name", "")}


def connected():
    c = cfg()
    return bool(c["token"] and c["phone_number_id"])


def settings():
    return {"auto": bool(store.get_setting("wa_auto", False)),
            "daily_limit": int(store.get_setting("wa_daily_limit", 30)),
            "start_hour": int(store.get_setting("wa_start_hour", 10)),
            "end_hour": int(store.get_setting("wa_end_hour", 19))}


def save_settings(auto=None, daily_limit=None):
    if auto is not None:
        store.set_setting("wa_auto", bool(auto))
    if daily_limit is not None:
        # Meta lets a new number start ~250 business-started chats a day.
        store.set_setting("wa_daily_limit", max(0, min(int(daily_limit), 250)))
    return status()


def verify_token():
    token = store.get_setting("wa_verify_token")
    if not token:
        token = secrets.token_urlsafe(16)
        store.set_setting("wa_verify_token", token)
    return token


# ------------------------------------------------------------------ Meta Graph API

def _graph(method, path, c=None, **kw):
    c = c or cfg()
    headers = kw.pop("headers", {})
    headers.setdefault("Authorization", "Bearer " + c["token"])
    try:
        r = requests.request(method, f"{GRAPH}/{path.lstrip('/')}", headers=headers, timeout=TIMEOUT, **kw)
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not reach Meta: {exc}")
    try:
        data = r.json()
    except ValueError:
        data = {}
    if not r.ok:
        err = data.get("error", {}) if isinstance(data, dict) else {}
        exc = RuntimeError(err.get("error_user_msg") or err.get("message") or f"Meta error {r.status_code}")
        exc.code = err.get("code")
        raise exc
    return data


def connect(token, phone_number_id, waba_id="", app_secret=""):
    """Check the details with Meta, then save them."""
    c = {"token": token.strip(), "phone_number_id": phone_number_id.strip(), "waba_id": waba_id.strip(),
         "app_secret": app_secret.strip()}
    if not (c["token"] and c["phone_number_id"]):
        raise ValueError("Phone number ID and access token are both needed.")
    info = _graph("GET", f"{c['phone_number_id']}?fields=display_phone_number,verified_name,quality_rating", c)
    c["number"] = info.get("display_phone_number", "")
    c["name"] = info.get("verified_name", "")
    old = store.get_setting("wa_cfg", {}) or {}
    if not c["app_secret"]:
        c["app_secret"] = old.get("app_secret", "")
    store.set_setting("wa_cfg", c)
    store.set_setting("wa_media", {})
    return status()


def disconnect():
    store.set_setting("wa_cfg", {})
    store.set_setting("wa_auto", False)
    store.set_setting("wa_media", {})
    return status()


def template_status():
    c = cfg()
    if not (connected() and c["waba_id"]):
        return {"state": "MISSING", "reason": "Add the WhatsApp Business Account ID to create the template."}
    data = _graph("GET", f"{c['waba_id']}/message_templates?name={TEMPLATE}&fields=name,status,language,rejected_reason")
    found = [t for t in data.get("data", []) if t.get("name") == TEMPLATE]
    if not found:
        return {"state": "NONE", "reason": "Template not created yet."}
    t = found[0]
    return {"state": t.get("status", "UNKNOWN"), "reason": t.get("rejected_reason") or ""}


def _upload_example(path):
    """Resumable upload of the example header picture; returns the handle Meta wants in the template."""
    c = cfg()
    dbg = _graph("GET", f"debug_token?input_token={c['token']}")
    app_id = (dbg.get("data") or {}).get("app_id")
    if not app_id:
        raise RuntimeError("Meta did not say which app this token belongs to.")
    data = path.read_bytes()
    session = _graph("POST", f"{app_id}/uploads?file_length={len(data)}&file_type=image/jpeg&file_name={path.name}")
    up = _graph("POST", session["id"], headers={"Authorization": "OAuth " + c["token"], "file_offset": "0"}, data=data)
    return up["h"]


def create_template():
    """Submit delight_trade_intro for Meta's review (usually approved in minutes to a few hours)."""
    c = cfg()
    if not c["waba_id"]:
        raise ValueError("Add the WhatsApp Business Account ID first.")
    current = template_status()
    if current["state"] not in ("NONE", "MISSING"):
        return current
    example = _upload_example(visuals.banner("corporate-gifting", "square"))
    pitch = _pitch({"persona": "corporate-gifting"})
    _graph("POST", f"{c['waba_id']}/message_templates", json={
        "name": TEMPLATE, "language": LANGUAGE, "category": "MARKETING",
        "components": [
            {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": [example]}},
            {"type": "BODY", "text": BODY, "example": {"body_text": [["Rahul", pitch]]}},
            {"type": "FOOTER", "text": FOOTER},
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "SAMPLE"},
                                            {"type": "QUICK_REPLY", "text": "CATALOGUE"},
                                            {"type": "QUICK_REPLY", "text": "STOP"}]}]})
    return template_status()


def _media_id(persona):
    """Upload the persona's square banner once; Meta keeps media for 30 days, reuse it for 25."""
    cache = store.get_setting("wa_media", {}) or {}
    hit = cache.get(persona)
    if hit and time.time() - hit[1] < 25 * 86400:
        return hit[0]
    c = cfg()
    path = visuals.banner(persona, "square")
    with open(path, "rb") as fh:
        data = _graph("POST", f"{c['phone_number_id']}/media", data={"messaging_product": "whatsapp"},
                      files={"file": (path.name, fh, "image/jpeg")})
    cache[persona] = [data["id"], time.time()]
    store.set_setting("wa_media", cache)
    return data["id"]


# ------------------------------------------------------------------ the message

def number(raw):
    """International digits for an Indian mobile, else None (landlines cannot get WhatsApp)."""
    for part in re.split(r"[,;/|]", str(raw or "")):
        d = re.sub(r"\D", "", part)
        if len(d) == 11 and d.startswith("0"):
            d = d[1:]
        if len(d) == 10:
            d = "91" + d
        if MOBILE.match(d):
            return d
    return None


def _clean(text, limit=400):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def _pitch(lead):
    p = personas.get(lead.get("persona") or "corporate-gifting")
    return _clean(p.get("email_hook") or p.get("sub") or p["headline"])


def _first_name(lead):
    name = (lead.get("contact_name") or "").strip().split(" ")[0]
    return _clean(name, 30) if len(name) > 1 else "ji"


def preview(lead):
    return BODY.replace("{{1}}", _first_name(lead)).replace("{{2}}", _pitch(lead)) + "\n\n" + FOOTER


def _send(to, lead):
    c = cfg()
    persona = lead.get("persona") or "corporate-gifting"
    data = _graph("POST", f"{c['phone_number_id']}/messages", json={
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "template",
        "template": {"name": TEMPLATE, "language": {"code": LANGUAGE}, "components": [
            {"type": "header", "parameters": [{"type": "image", "image": {"id": _media_id(persona)}}]},
            {"type": "body", "parameters": [{"type": "text", "text": _first_name(lead)},
                                            {"type": "text", "text": _pitch(lead)}]}]}})
    msgs = data.get("messages") or []
    if not msgs:
        raise RuntimeError("Meta did not accept the message.")
    return msgs[0].get("id")


def send_test(to, persona="corporate-gifting"):
    to_num = number(to)
    if not to_num:
        raise ValueError("Enter an Indian mobile number, e.g. 9650894449.")
    if not connected():
        raise ValueError("Connect WhatsApp first.")
    mid = _send(to_num, {"persona": persona, "contact_name": "Test"})
    return {"sent": True, "to": to_num, "message_id": mid}


# ------------------------------------------------------------------ who gets it

def _sent_numbers():
    return {n for n in (number(r["phone"]) for r in store.rows(
        "SELECT phone FROM leads WHERE wa_status IS NOT NULL AND phone IS NOT NULL")) if n}


def due(limit=20):
    init()
    fit.refresh(missing_only=True)
    rows = store.rows(
        "SELECT * FROM leads WHERE kind='b2b' AND wa_status IS NULL AND wa_claim IS NULL "
        "AND COALESCE(unsubscribed,0)=0 AND status NOT IN ('lost','won') AND phone IS NOT NULL AND phone!='' "
        "AND COALESCE(delight_fit,0) >= ? "
        "ORDER BY (email IS NULL OR email='') DESC, (source='landing_page') DESC, COALESCE(delight_fit,0) DESC, "
        "score DESC, id", (fit.FIT_MIN,))
    taken, picked = _sent_numbers(), []
    for lead in rows:
        to = number(lead["phone"])
        if not to or to in taken:
            continue
        taken.add(to)
        picked.append({**lead, "wa_to": to})
        if len(picked) >= limit:
            break
    return picked


def eligible_count():
    return len(due(100000))


def sent_today():
    return store.one("SELECT COUNT(*) n FROM activities WHERE channel='whatsapp' AND action='sent' "
                     "AND created_at >= ?", (datetime.now().strftime("%Y-%m-%d"),))["n"]


def _claim(lead_id):
    stamp = store.now()
    with store.connect() as con:
        cur = con.execute("UPDATE leads SET wa_claim=? WHERE id=? AND wa_status IS NULL AND wa_claim IS NULL",
                          (stamp, lead_id))
        return cur.rowcount == 1


def send_lead(lead):
    """Send to one lead (already chosen by due() or by the person); returns the new wa_status."""
    to = lead.get("wa_to") or number(lead.get("phone"))
    if not to:
        raise ValueError("This lead has no Indian mobile number.")
    if lead.get("unsubscribed"):
        raise ValueError("This lead asked not to be contacted.")
    if lead.get("wa_status"):
        raise ValueError("This lead already got the WhatsApp message.")
    if to in _sent_numbers():
        raise ValueError("This number already got the message through another lead.")
    if not _claim(lead["id"]):
        raise ValueError("This lead is being sent right now.")
    try:
        mid = _send(to, lead)
    except Exception as exc:
        code = getattr(exc, "code", None)
        with store.connect() as con:
            if code == 131026:     # number not on WhatsApp: never retry
                con.execute("UPDATE leads SET wa_status='failed', wa_claim=NULL WHERE id=?", (lead["id"],))
                store.log_activity(lead["id"], "whatsapp", "failed", str(exc)[:200])
                return "failed"
            con.execute("UPDATE leads SET wa_claim=NULL WHERE id=?", (lead["id"],))
        raise
    with store.connect() as con:
        con.execute("UPDATE leads SET wa_status='sent', wa_sent_at=?, wa_message_id=?, wa_claim=NULL WHERE id=?",
                    (store.now(), mid, lead["id"]))
    store.log_activity(lead["id"], "whatsapp", "sent", f"{TEMPLATE} → +{to}")
    return "sent"


def send_now(lead_id):
    init()
    lead = store.one("SELECT * FROM leads WHERE id=?", (lead_id,))
    if not lead:
        raise ValueError("Lead not found.")
    if not connected():
        raise ValueError("Connect WhatsApp first (Channels > WhatsApp).")
    return {"status": send_lead(dict(lead))}


def run_batch(max_send=5, pause=8, force=False):
    init()
    s = settings()
    if not connected():
        return {"sent": 0, "reason": "WhatsApp not connected"}
    if not force:
        if not s["auto"]:
            return {"sent": 0, "reason": "autopilot off"}
        if not (s["start_hour"] <= datetime.now().hour < s["end_hour"]):
            return {"sent": 0, "reason": "outside sending hours"}
    room = s["daily_limit"] - sent_today()
    if room <= 0:
        return {"sent": 0, "reason": "daily limit reached"}
    sent, failed, errors = 0, 0, []
    for lead in due(min(max_send, room)):
        try:
            result = send_lead(lead)
            sent += result == "sent"
            failed += result == "failed"
        except Exception as exc:
            errors.append(str(exc)[:150])
            if len(errors) >= 3:
                break
        time.sleep(pause)
    return {"sent": sent, "failed": failed, "errors": errors}


# ------------------------------------------------------------------ replies (webhook)

def check_signature(raw, header):
    secret = cfg()["app_secret"]
    if not secret:
        return True
    want = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header or "")


def _leads_for(wa_number):
    tail = wa_number[-10:]
    return [r for r in store.rows("SELECT id, phone, status FROM leads WHERE phone LIKE ?", (f"%{tail}%",))
            if number(r["phone"]) == wa_number]


def handle_webhook(payload):
    init()
    handled = 0
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for st in value.get("statuses", []):
                if st.get("status") == "failed":
                    with store.connect() as con:
                        con.execute("UPDATE leads SET wa_status='failed' WHERE wa_message_id=?", (st.get("id"),))
            for msg in value.get("messages", []):
                text = (msg.get("text", {}).get("body") or msg.get("button", {}).get("text")
                        or msg.get("interactive", {}).get("button_reply", {}).get("title") or "")
                for lead in _leads_for(str(msg.get("from", ""))):
                    handled += 1
                    if STOP.search(text):
                        store.update_lead(lead["id"], status="lost")
                        with store.connect() as con:
                            con.execute("UPDATE leads SET unsubscribed=1, wa_status='stopped', next_email_at=NULL "
                                        "WHERE id=?", (lead["id"],))
                        store.log_activity(lead["id"], "whatsapp", "unsubscribed", text[:200])
                    else:
                        new = "interested" if INTEREST.search(text) else "replied"
                        if lead["status"] not in ("interested", "won"):
                            store.update_lead(lead["id"], status=new)
                        with store.connect() as con:
                            con.execute("UPDATE leads SET wa_status='replied', next_email_at=NULL WHERE id=?",
                                        (lead["id"],))
                        store.log_activity(lead["id"], "whatsapp", "reply", f"{new}: {text}"[:300])
    return {"handled": handled}


# ------------------------------------------------------------------ status / background

def status():
    init()
    c = cfg()
    try:
        template = template_status() if connected() else {"state": "MISSING", "reason": ""}
    except Exception as exc:
        template = {"state": "ERROR", "reason": str(exc)[:200]}
    counts = {r["s"]: r["n"] for r in store.rows(
        "SELECT COALESCE(wa_status,'') s, COUNT(*) n FROM leads WHERE wa_status IS NOT NULL GROUP BY s")}
    return {**settings(), "connected": connected(), "number": c["number"], "name": c["name"],
            "phone_number_id": c["phone_number_id"], "waba_id": c["waba_id"], "has_app_secret": bool(c["app_secret"]),
            "template": template, "template_name": TEMPLATE, "sent_today": sent_today(),
            "eligible": eligible_count(), "counts": counts, "verify_token": verify_token(),
            "preview": preview({"persona": "corporate-gifting", "contact_name": "Rahul"}),
            "recent": store.rows("SELECT a.created_at, a.action, a.detail, l.business_name, l.persona "
                                 "FROM activities a JOIN leads l ON l.id=a.lead_id WHERE a.channel='whatsapp' "
                                 "AND a.action IN ('sent','failed','reply','unsubscribed') ORDER BY a.id DESC LIMIT 10")}


class AutoWhatsApp:
    """Every 10 minutes, when switched on: send the next few WhatsApp intros."""

    def __init__(self, interval=600):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        init()
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="delight-wa", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        self._stop.wait(90)
        while not self._stop.is_set():
            try:
                if settings()["auto"] and connected():
                    run_batch()
            except Exception as exc:
                log.warning("delight whatsapp: %s", exc)
            self._stop.wait(self.interval)
