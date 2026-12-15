"""
Automated Delight Foods email funnel, under the name "Team Delight Foods".

Sends only from Delight Foods' own mailboxes (Mailbox 1-5 in gmail.py, e.g. support@delightfoods.com,
connected with Login with Google). It never uses the Dhampur Green mailboxes (care@ / horeca@) or their
.env SMTP settings; with no Delight mailbox connected, nothing is sent.

Send-from mode (Studio): "split" = one email per lead, shared across the connected mailboxes (the one with
most room today); "every" = each lead gets the email from every connected mailbox; "mailboxN" = only that one.
Each mailbox has its own daily limit.

Sequence per lead with an email address:
    step 1  persona email with the persona banner (inline image) and a one-word reply offer
    step 2  4 days later, a short note in the same thread
    step 3  6 days after that, the last note; then the lead leaves the sequence
A reply stops the sequence: SAMPLE / CATALOGUE / PRICE -> "interested", STOP -> never email again,
anything else -> "replied". Auto-replies are ignored. A bounce ("Address not found") takes that address off
the lead for good (remove_email), so it is never emailed again.

Guard rails
  * a daily limit per mailbox (default 40) and sending hours (10:00-19:00), shared by every process
  * each send claims the lead first (SQLite), so two servers running this never double-send
  * DELIGHT_EMAIL_MODE=mock in .env writes .eml files instead of sending

python -m lead_engine.delight_foods.mailer --test you@example.com    send step 1 of a persona to yourself
"""

import argparse
import email
import imaplib
import logging
import os
import re
import smtplib
import threading
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from html import escape
from urllib.parse import quote

from .. import emailer, reply_tracker
from . import fit, config, gmail, outreach, personas, store, visuals

log = logging.getLogger("delight.mailer")

FROM_NAME = "Team Delight Foods"
GAPS_DAYS = {1: 4, 2: 6}           # days to wait after step N before step N+1
LAST_STEP = 3
EXTRA_COLUMNS = {"email_step": "INTEGER DEFAULT 0", "next_email_at": "TEXT", "unsubscribed": "INTEGER DEFAULT 0",
                 "email_claim": "TEXT", "first_subject": "TEXT", "first_message_id": "TEXT",
                 "email_priority": "INTEGER DEFAULT 0",
                 # hand-sent from Gmail (manual.py); such a lead is not started on the automatic sequence
                 "manual_step": "INTEGER DEFAULT 0", "manual_next_at": "TEXT", "manual_subject": "TEXT",
                 "manual_at": "TEXT", "email_mailbox": "INTEGER"}
INTEREST = re.compile(r"\b(sample|catalogue|catalog|price|prices|rate|rates|interested|quote|call me|send)\b", re.I)
STOP = re.compile(r"\b(stop|unsubscribe|not interested|remove me|don'?t (email|mail)|no thanks)\b", re.I)


# ------------------------------------------------------------------ setup / settings

def init():
    store.init()
    with store.connect() as con:
        have = {r[1] for r in con.execute("PRAGMA table_info(leads)")}
        for col, kind in EXTRA_COLUMNS.items():
            if col not in have:
                con.execute(f"ALTER TABLE leads ADD COLUMN {col} {kind}")
        con.execute("CREATE INDEX IF NOT EXISTS ix_leads_email_due ON leads(email_step, next_email_at)")


SEND_MODES = ("split", "every") + tuple(f"mailbox{n}" for n in gmail.SLOTS)


def settings():
    slots = gmail.connected_slots()
    mode = store.get_setting("email_send_mode", "split")
    return {"auto": bool(store.get_setting("email_auto", False)),
            "send_mode": mode if mode in SEND_MODES else "split",
            # what one day can send: every mailbox's limit (split) / the smallest (every) / that one
            "daily_limit": _per_day(mode, slots),
            "start_hour": int(store.get_setting("email_start_hour", 10)),
            "end_hour": int(store.get_setting("email_end_hour", 19))}


def _per_day(mode, slots):
    if not slots:
        return 0
    if mode == "every":
        return min(gmail.limit(s) for s in slots)
    if mode.startswith("mailbox"):
        n = int(mode[7:])
        return gmail.limit(n) if n in slots else 0
    return sum(gmail.limit(s) for s in slots)


def save_settings(auto=None, daily_limit=None, send_mode=None, mailbox_limits=None):
    """daily_limit (old "Email all" prompt) = emails per day per mailbox, for every connected mailbox."""
    if auto is not None:
        store.set_setting("email_auto", bool(auto))
    if send_mode is not None:
        if send_mode not in SEND_MODES:
            raise ValueError("Unknown send-from choice.")
        store.set_setting("email_send_mode", send_mode)
    if daily_limit is not None:
        slots = gmail.connected_slots() or list(gmail.SLOTS)
        mode = send_mode or store.get_setting("email_send_mode", "split")
        per = int(daily_limit)
        if mode == "split" and gmail.connected_slots():
            per = max(1, -(-per // len(slots)))  # the day's total shared across the mailboxes
        for slot in slots:
            gmail.set_limit(slot, per)
    for slot, value in (mailbox_limits or {}).items():
        gmail.set_limit(int(slot), value)
    return status()


def _mode():
    return os.getenv("DELIGHT_EMAIL_MODE", "smtp").strip().lower()


def slot_config(slot):
    addr = gmail.address(slot)
    return {"slot": int(slot), "account": f"mailbox{int(slot)}", "from_email": addr, "username": addr,
            "host": "smtp.gmail.com", "port": 587, "oauth": True, "own": True, "mode": _mode(),
            "reply_to": [addr], "ready": True}


def pick_slots(mode=None, prefer=None):
    """Mailboxes to send the next email from, by the send-from mode, among those with room left today."""
    mode = mode or settings()["send_mode"]
    open_slots = [s for s in gmail.connected_slots() if gmail.left_today(s) > 0]
    if mode == "every":
        return open_slots
    if str(mode).startswith("mailbox"):
        n = int(str(mode)[7:])
        return [n] if n in open_slots else []
    if prefer in open_slots:
        return [prefer]  # follow-ups go from the mailbox that sent the first email
    return sorted(open_slots, key=lambda s: -gmail.left_today(s))[:1]


def smtp_settings(account=None):
    """Config of one Delight mailbox: account "mailboxN" / N, or the best one for a single email."""
    if account and str(account) not in ("split", "every"):
        slot = int(str(account).replace("mailbox", ""))
        if not gmail.connected(slot):
            raise ValueError(f"Mailbox {slot} is not connected.")
        return slot_config(slot)
    slots = pick_slots("split") or gmail.connected_slots()
    if not slots:
        raise ValueError("No Delight Foods mailbox is connected. Leads page > Delight mailboxes > Login with Google.")
    return slot_config(slots[0])


def _reply_address():
    slots = gmail.connected_slots()
    return gmail.address(slots[0]) if slots else config.email()


def mailbox_options():
    return [{"value": f"mailbox{b['slot']}", "slot": b["slot"], "address": b["address"], "ready": b["connected"] and b["left"] > 0,
             "connected": b["connected"], "left": b["left"], "limit": b["limit"],
             "label": f"{b['label']} · {b['address']}" if b["connected"] else f"{b['label']} · not connected"}
            for b in gmail.boxes()]


def render_html(text, slug, business, banner=True, reply_to=None):
    """HTML email from plain text: blank line = new paragraph, lines starting with "- " = bullet points;
    the persona banner on top and the persona's buttons below."""
    p = personas.get(slug) or personas.get("corporate-gifting")
    b2b = p["type"] == "b2b"
    reply_to = reply_to or config.email()
    page = f"{config.STORE_URL}/?utm_source=email&utm_medium=outreach&utm_campaign={slug}"
    if b2b and slug != "retail-partners":
        page = f"{config.STORE_URL}/pages/bulk-orders?utm_source=email&utm_medium=outreach&utm_campaign={slug}"
    blocks = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        bullets = [l for l in lines if l.lstrip().startswith(("- ", "• "))]
        if bullets:
            head = [l for l in lines if l not in bullets]
            if head:
                blocks.append(f'<p style="margin:0 0 8px">{"<br>".join(escape(l) for l in head)}</p>')
            blocks.append('<ul style="margin:0 0 14px;padding-left:22px">' +
                          "".join(f'<li style="margin:0 0 4px">{escape(l.lstrip()[2:])}</li>' for l in bullets) + "</ul>")
        else:
            blocks.append(f'<p style="margin:0 0 14px">{"<br>".join(escape(l) for l in lines)}</p>')
    sample = f"mailto:{reply_to}?subject={quote('SAMPLE - ' + business)}&body={quote('Please send a tasting box.')}"
    cta = (f'<a href="{escape(sample)}" style="background:{p["color"]};color:#fff;text-decoration:none;padding:12px 20px;'
           f'border-radius:8px;font-weight:600;display:inline-block;margin-right:8px">Get a free tasting box</a>' if b2b else "") + \
          (f'<a href="{escape(page)}" style="background:#fff;color:{p["color"]};text-decoration:none;padding:11px 19px;'
           f'border:2px solid {p["color"]};border-radius:8px;font-weight:600;display:inline-block">'
           f'{"See the range" if b2b else "Shop the picks"}</a>')
    img = ('<img src="cid:banner" width="600" alt="' + escape(p["headline"]) +
           '" style="width:100%;max-width:600px;display:block;border-radius:10px 10px 0 0">') if banner else ""
    return f"""<!doctype html><html><body style="margin:0;background:#f6f1ee;font-family:Segoe UI,Arial,sans-serif;color:#2a1420">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:20px 10px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;background:#fff;border-radius:10px">
<tr><td>{img}</td></tr><tr><td style="padding:26px 28px 10px;font-size:15px;line-height:1.6">{"".join(blocks)}</td></tr>
<tr><td style="padding:0 28px 28px">{cta}</td></tr></table></td></tr></table></body></html>"""


def custom_message(to, subject, text, slug, business, account=None, sender_name=FROM_NAME, in_reply_to=None, cfg=None):
    """A hand-edited email (Studio > Email with banner), persona banner inline."""
    cfg = cfg or smtp_settings(account)
    msg = EmailMessage()
    msg["From"] = formataddr((sender_name or FROM_NAME, cfg["from_email"]))
    msg["Reply-To"] = ", ".join(formataddr((sender_name or FROM_NAME, a)) for a in cfg["reply_to"])
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=cfg["from_email"].split("@")[-1] or "delightfoods.com")
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(text)
    msg.add_alternative(render_html(text, slug, business, True, ",".join(cfg["reply_to"])), subtype="html")
    path = visuals.banner(slug, "email")
    msg.get_payload()[1].add_related(path.read_bytes(), "image", "jpeg", cid="<banner>")
    return msg, cfg


def imap_boxes():
    """Inboxes replies arrive in: every connected Delight mailbox (never the Dhampur ones)."""
    return [{"slot": s, "host": "imap.gmail.com", "username": gmail.address(s), "oauth": True}
            for s in gmail.connected_slots()]


def mailbox():
    slots = gmail.connected_slots()
    s = settings()
    return {"address": ", ".join(gmail.address(x) for x in slots), "reply_to": _reply_address(), "mode": _mode(),
            "ready": bool(slots), "own": True, "boxes": gmail.boxes(), "send_mode": s["send_mode"]}


def sent_today():
    return sum(gmail.sent_today(x) for x in gmail.SLOTS)


# ------------------------------------------------------------------ the emails

def _first_name(lead):
    name = (lead.get("contact_name") or "").strip().split(" ")[0]
    return name if name and len(name) > 1 else ""


def compose(lead, step, banner=None):
    """(subject, text, html) for this lead and step."""
    slug = lead.get("persona") or "corporate-gifting"
    p = personas.get(slug)
    m = outreach.messages(lead)
    b2b = p["type"] == "b2b"
    reply_to = _reply_address()
    page = f"{config.STORE_URL}/?utm_source=email&utm_medium=outreach&utm_campaign={slug}"
    if b2b and slug != "retail-partners":
        page = f"{config.STORE_URL}/pages/bulk-orders?utm_source=email&utm_medium=outreach&utm_campaign={slug}"
    hello = f"Dear {_first_name(lead) or 'Sir / Madam'}," if b2b else f"Hi {_first_name(lead) or 'there'},"
    business = lead.get("business_name") or "your business"
    if step == 1:
        subject, text = m["subject"], m["email"]
    elif step == 2:
        subject = f"Re: {lead.get('first_subject') or m['subject']}"
        text = (f"{hello}\n\nA quick follow-up on my note about {p['label'].lower()} picks from Delight Foods"
                f"{' for ' + business if b2b else ''}.\n\n"
                + ("Reply SAMPLE and we will send a free tasting box, or CATALOGUE for our trade list."
                   if b2b else f"Our {p['label']} picks are here: {page}")
                + f"\n\n{personas.SIGN_OFF.format(phone=config.phone(), email=config.email())}")
    else:
        subject = f"Re: {lead.get('first_subject') or m['subject']}"
        text = (f"{hello}\n\nThis is my last note so I don't crowd your inbox. If {p['label'].lower()} picks "
                f"from Delight Foods are ever useful{' for ' + business if b2b else ''}, just reply to this email "
                f"or WhatsApp {config.phone()}.\n\n{personas.SIGN_OFF.format(phone=config.phone(), email=config.email())}")
    text += "\n\nReply STOP and we will not email you again."

    paras = "".join(f"<p style=\"margin:0 0 14px\">{escape(block).replace(chr(10), '<br>')}</p>"
                    for block in text.split("\n\n"))
    sample = (f"mailto:{reply_to}?subject={quote('SAMPLE - ' + business)}&body={quote('Please send a tasting box.')}")
    cta = (f'<a href="{escape(sample)}" style="background:{p["color"]};color:#fff;text-decoration:none;padding:12px 20px;'
           f'border-radius:8px;font-weight:600;display:inline-block;margin-right:8px">Get a free tasting box</a>' if b2b else "") + \
          (f'<a href="{escape(page)}" style="background:#fff;color:{p["color"]};text-decoration:none;padding:11px 19px;'
           f'border:2px solid {p["color"]};border-radius:8px;font-weight:600;display:inline-block">'
           f'{"See the range" if b2b else "Shop the picks"}</a>')
    banner = '<img src="cid:banner" width="600" alt="' + escape(p["headline"]) + \
             '" style="width:100%;max-width:600px;display:block;border-radius:10px 10px 0 0">' if (banner or (banner is None and step == 1)) else ""
    html = f"""<!doctype html><html><body style="margin:0;background:#f6f1ee;font-family:Segoe UI,Arial,sans-serif;color:#2a1420">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:20px 10px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;background:#fff;border-radius:10px">
<tr><td>{banner}</td></tr><tr><td style="padding:26px 28px 10px;font-size:15px;line-height:1.6">{paras}</td></tr>
<tr><td style="padding:0 28px 28px">{cta}</td></tr></table></td></tr></table></body></html>"""
    return subject, text, html


def build_message(lead, step, to=None, banner=None, cfg=None):
    cfg = cfg or smtp_settings()
    subject, text, html = compose(lead, step, banner)
    msg = EmailMessage()
    msg["From"] = formataddr((FROM_NAME, cfg["from_email"]))
    msg["Reply-To"] = ", ".join(formataddr((FROM_NAME, a)) for a in cfg["reply_to"])
    msg["To"] = to or lead["email"]
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=cfg["from_email"].split("@")[-1] or "delightfoods.com")
    if step > 1 and lead.get("first_message_id"):
        msg["In-Reply-To"] = lead["first_message_id"]
        msg["References"] = lead["first_message_id"]
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    if banner or (banner is None and step == 1):
        path = visuals.banner(lead.get("persona") or "corporate-gifting", "email")
        msg.get_payload()[1].add_related(path.read_bytes(), "image", "jpeg", cid="<banner>")
    return msg


def _deliver(msg, cfg=None):
    cfg = cfg or smtp_settings()
    if cfg["mode"] != "smtp":
        outbox = config.DATA_DIR / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        (outbox / f"delight_{int(time.time() * 1000)}.eml").write_bytes(bytes(msg))
        return "mock"
    with smtplib.SMTP(cfg["host"], cfg["port"], timeout=40) as smtp:
        smtp.starttls()
        if cfg["oauth"]:
            auth = gmail.xoauth2(cfg["slot"])
            smtp.ehlo()
            smtp.auth("XOAUTH2", lambda challenge=None: auth if challenge is None else "")
        else:
            smtp.login(cfg["username"], cfg["password"])
        smtp.send_message(msg)
    return "smtp"


def send_test(to, persona="festive-gifting", step=1, account=None):
    lead = {"persona": persona, "business_name": "Test Business", "contact_name": "Test", "email": to}
    cfg = smtp_settings(account)
    msg = build_message(lead, step, to=to, cfg=cfg)
    msg.replace_header("Subject", "[TEST] " + msg["Subject"])
    return {"to": to, "via": _deliver(msg, cfg), "subject": msg["Subject"], "from": cfg["from_email"]}


# ------------------------------------------------------------------ who is due

def due(limit=50):
    now = store.now()
    fit.refresh(missing_only=True)
    candidates = store.rows(
        "SELECT * FROM leads WHERE email IS NOT NULL AND email != '' AND COALESCE(unsubscribed,0)=0 "
        "AND status IN ('new','contacted') AND COALESCE(email_step,0) < ? "
        "AND (next_email_at IS NULL OR next_email_at <= ?) "
        "AND (COALESCE(email_step,0) > 0 OR next_email_at IS NULL) "
        "AND (COALESCE(email_step,0) > 0 OR COALESCE(delight_fit,0) >= ?) "
        "AND (COALESCE(email_step,0) > 0 OR COALESCE(manual_step,0) = 0) "
        "ORDER BY COALESCE(email_step,0) DESC, COALESCE(email_priority,0) DESC, (source='landing_page') DESC, "
        "COALESCE(delight_fit,0) DESC, score DESC, id LIMIT ?",
        (LAST_STEP, now, fit.FIT_MIN, max(400, limit * 40)))
    # One address = one sequence: chains (many branches, one email) must get a single email.
    owner = {}
    for r in store.rows("SELECT LOWER(email) e, MIN(id) id FROM leads WHERE (COALESCE(email_step,0) > 0 OR COALESCE(manual_step,0) > 0) "
                        "AND email IS NOT NULL AND email != '' GROUP BY LOWER(email)"):
        owner[r["e"]] = r["id"]
    out, picked, dead = [], set(), dead_emails()
    for lead in candidates:
        if lead["email_step"] and not lead["next_email_at"]:
            continue  # sequence finished or stopped
        if not emailer.is_valid_email(lead["email"]):
            continue
        addr = lead["email"].strip().lower()
        if addr in dead:
            continue
        if addr in picked or owner.get(addr, lead["id"]) != lead["id"]:
            continue  # this address already has (or is getting) its email via another lead
        picked.add(addr)
        out.append(lead)
        if len(out) >= limit:
            break
    return out


def _claim(lead_id):
    stale = (datetime.now() - timedelta(minutes=30)).isoformat(timespec="seconds")
    with store.connect() as con:
        cur = con.execute("UPDATE leads SET email_claim=? WHERE id=? AND (email_claim IS NULL OR email_claim < ?)",
                          (store.now(), lead_id, stale))
        return cur.rowcount == 1


def send_step(lead, mode=None):
    """Send the lead's next step from the mailbox(es) the send-from mode picks. None = no room / busy."""
    step = (lead.get("email_step") or 0) + 1
    slots = pick_slots(mode, prefer=lead.get("email_mailbox"))
    if not slots or not _claim(lead["id"]):
        return None
    first, errors = None, []
    for slot in slots:
        cfg = slot_config(slot)
        try:
            msg = build_message(lead, step, cfg=cfg)
            _deliver(msg, cfg)
        except Exception as exc:
            errors.append(exc)
            store.log_activity(lead["id"], "email", "failed", f"step {step} from {cfg['from_email']}: {exc}"[:300])
            continue
        gmail.record(slot, lead["id"])
        store.log_activity(lead["id"], "email", "sent", f"step {step} from {cfg['from_email']}: {msg['Subject']}"[:300])
        first = first or (slot, msg)
    if not first:
        with store.connect() as con:
            con.execute("UPDATE leads SET email_claim=NULL WHERE id=?", (lead["id"],))
        raise errors[0]
    slot, msg = first
    nxt = (datetime.now() + timedelta(days=GAPS_DAYS[step])).isoformat(timespec="seconds") if step in GAPS_DAYS else None
    with store.connect() as con:
        con.execute("UPDATE leads SET email_step=?, next_email_at=?, email_claim=NULL, "
                    "first_subject=COALESCE(first_subject, ?), first_message_id=COALESCE(first_message_id, ?), "
                    "email_mailbox=COALESCE(email_mailbox, ?) WHERE id=?",
                    (step, nxt, msg["Subject"], msg["Message-ID"], slot, lead["id"]))
    return step


def queue_all(persona=None, status=None, kind=None, q=None, source_scope="fit", dry_run=False):
    """'Email all': put every matching Delight-fit lead with an email at the front of the queue.
    The autopilot then sends them at the daily limit, inside sending hours (never all at once)."""
    init()
    fit.refresh(missing_only=True)
    where = ["email IS NOT NULL", "email != ''", "COALESCE(unsubscribed,0)=0", "COALESCE(email_step,0)=0",
             "status IN ('new','contacted')", "COALESCE(delight_fit,0) >= ?"]
    params = [fit.FIT_MIN]
    for col, val in (("persona", persona), ("status", status), ("kind", kind)):
        if val:
            where.append(f"{col}=?")
            params.append(val)
    if q:
        where.append("(business_name LIKE ? OR contact_name LIKE ? OR city LIKE ? OR email LIKE ?)")
        params += [f"%{q}%"] * 4
    if source_scope == "shopify":
        where.append("source='shopify_orders'")
    elif source_scope == "website":
        where.append("source='landing_page'")
    clause = " AND ".join(where)
    found = store.rows(f"SELECT id, LOWER(email) e FROM leads WHERE {clause}", params)
    emailed = {r["e"] for r in store.rows("SELECT DISTINCT LOWER(email) e FROM leads WHERE COALESCE(email_step,0) > 0 "
                                          "AND email IS NOT NULL")}
    addresses = {r["e"] for r in found if r["e"] not in emailed}
    if not dry_run and found:
        with store.connect() as con:
            con.execute(f"UPDATE leads SET email_priority=1 WHERE {clause}", params)
    s = settings()
    per_day = max(1, s["daily_limit"])  # leads per day at the current send-from mode
    return {"leads": len(found), "addresses": len(addresses), "queued": not dry_run,
            "daily_limit": s["daily_limit"], "days": -(-len(addresses) // per_day), "auto": s["auto"]}


def send_now(lead_id):
    """Send this lead's next persona email (with its banner) right away, from the Studio."""
    init()
    lead = store.one("SELECT * FROM leads WHERE id=?", (lead_id,))
    if not lead:
        raise ValueError("Lead not found")
    if not lead.get("email") or not emailer.is_valid_email(lead["email"]):
        raise ValueError("This lead has no valid email address")
    if lead.get("unsubscribed"):
        raise ValueError("This lead asked not to be emailed (STOP)")
    if (lead.get("email_step") or 0) >= LAST_STEP:
        raise ValueError("All 3 emails have already been sent to this lead")
    other = store.one("SELECT id FROM leads WHERE LOWER(email)=LOWER(?) AND id!=? AND COALESCE(email_step,0) > 0",
                      (lead["email"], lead_id))
    if other:
        raise ValueError(f"This address was already emailed through lead #{other['id']} (same company)")
    if not gmail.connected_slots():
        raise ValueError("No Delight Foods mailbox is connected (Leads page > Delight mailboxes).")
    step = send_step(lead)
    if step is None:
        raise ValueError("No mailbox has room left today, or this lead is being emailed right now")
    return {"step": step, "to": lead["email"]}


def run_batch(max_send=5, pause=20, force=False):
    """Send up to `max_send` due emails now, inside the daily limit and sending hours."""
    s = settings()
    if not gmail.connected_slots():
        return {"sent": 0, "reason": "No Delight Foods mailbox connected"}
    hour = datetime.now().hour
    if not force and not (s["start_hour"] <= hour < s["end_hour"]):
        return {"sent": 0, "reason": f"Outside sending hours ({s['start_hour']}:00-{s['end_hour']}:00)"}
    if not pick_slots(s["send_mode"]):
        return {"sent": 0, "reason": "Today's limit is reached"}
    sent, failed = 0, 0
    for lead in due(max_send):
        if not pick_slots(s["send_mode"], prefer=lead.get("email_mailbox")):
            break
        try:
            if send_step(lead, s["send_mode"]):
                sent += 1
                time.sleep(pause)
        except Exception as exc:
            failed += 1
            log.warning("delight email to lead %s failed: %s", lead["id"], exc)
            if isinstance(exc, smtplib.SMTPAuthenticationError):
                break
    return {"sent": sent, "failed": failed}


# ------------------------------------------------------------------ dead addresses (bounced)

DEAD_KEY = "delight_dead_emails"
BOUNCE_SENDERS = ("mailer-daemon@", "postmaster@")
_ADDR = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def dead_emails():
    return {a.lower() for a in (store.get_setting(DEAD_KEY, {}) or {})}


def remove_email(address, reason="bounced", detail=""):
    """Take an address that cannot receive mail off every Delight lead (lead, phone and history stay)."""
    address = (address or "").strip().lower().rstrip(".,>")
    if not address:
        return 0
    dead = store.get_setting(DEAD_KEY, {}) or {}
    dead[address] = {"reason": reason, "detail": detail[:200], "at": store.now()}
    store.set_setting(DEAD_KEY, dead)
    leads = store.rows("SELECT id FROM leads WHERE LOWER(email)=?", (address,))
    for lead in leads:
        with store.connect() as con:
            con.execute("UPDATE leads SET email='', next_email_at=NULL, manual_next_at=NULL, "
                        "notes=TRIM(COALESCE(notes,'') || ' [email removed: ' || ? || ' ' || ? || ']') WHERE id=?",
                        (address, reason, lead["id"]))
        store.log_activity(lead["id"], "email", "email_removed", f"{address}: {reason} {detail}"[:300])
    return len(leads)


def sync_dhampur_bounces():
    """Read-only: addresses that already bounced in the Dhampur engine are dead for Delight too."""
    import sqlite3
    try:
        con = sqlite3.connect(f"file:{outreach.DHAMPUR_DB}?mode=ro", uri=True)
        try:
            found = [r[0].lower() for r in con.execute(
                "SELECT email FROM removed_emails WHERE reason IN ('bounced','dead_domain','invalid')")]
        finally:
            con.close()
    except Exception as exc:
        log.warning("dhampur bounce list: %s", exc)
        return 0
    have = {r["e"] for r in store.rows("SELECT DISTINCT LOWER(email) e FROM leads WHERE email IS NOT NULL AND email!=''")}
    removed = 0
    for address in found:
        if address in have:
            removed += remove_email(address, "bounced", "(already bounced for another sender)")
    return removed


def _bounce_targets(head, body_text, known):
    hits = {a.strip().lower() for a in (head.get("X-Failed-Recipients", "") or "").split(",") if "@" in a}
    if not hits:
        hits = {a.lower() for a in _ADDR.findall(body_text or "") if a.lower() in known}
    return {h for h in hits if h in known}


# ------------------------------------------------------------------ replies

def _text_part(raw):
    msg = email.message_from_bytes(raw)
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/plain":
            try:
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
            except Exception:
                return ""
    return ""


def check_replies(days=14):
    """Read (never change) the Delight mailboxes' inboxes; update Delight leads that answered."""
    boxes = imap_boxes()
    if not boxes:
        return {"checked": 0, "reason": "mailbox not connected"}
    emailed = {r["email"].lower(): r for r in store.rows(
        "SELECT id, email, status FROM leads WHERE (COALESCE(email_step,0) > 0 OR COALESCE(manual_step,0) > 0) "
        "AND email IS NOT NULL")}
    if not emailed:
        return {"checked": 0, "updated": 0}
    since = datetime.now() - timedelta(days=days)
    seen = set(store.get_setting("email_seen_replies", []) or [])
    updated, checked, bounced = 0, 0, sync_dhampur_bounces()
    known = {r["e"] for r in store.rows("SELECT DISTINCT LOWER(email) e FROM leads WHERE email IS NOT NULL AND email!=''")}
    for imap in boxes:
        try:
            box = imaplib.IMAP4_SSL(imap["host"], 993, timeout=30)
        except OSError as exc:
            log.warning("delight replies: %s", exc)
            continue
        try:
            auth = gmail.xoauth2(imap["slot"]).encode()
            box.authenticate("XOAUTH2", lambda _: auth)
            box.select("INBOX", readonly=True)
            typ, data = box.search(None, f'(SINCE "{since:%d-%b-%Y}")')
            ids = (data[0] or b"").split()[-1500:] if typ == "OK" else []
            for start in range(0, len(ids), 200):
                typ, parts = box.fetch(b",".join(ids[start:start + 200]), "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT MESSAGE-ID "
                                       "AUTO-SUBMITTED PRECEDENCE X-AUTOREPLY X-AUTORESPOND X-FAILED-RECIPIENTS)])")
                for part in parts if typ == "OK" else []:
                    if not (isinstance(part, tuple) and len(part) == 2):
                        continue
                    head = email.message_from_bytes(part[1])
                    sender = parseaddr(head.get("From", ""))[1].lower()
                    mid = head.get("Message-ID", "")
                    if sender.startswith(BOUNCE_SENDERS) and mid not in seen:
                        seen.add(mid)
                        num = part[0].split()[0]
                        typ2, body = box.fetch(num, "(BODY.PEEK[]<0.30000>)")
                        raw = body[0][1].decode("utf-8", "replace") if typ2 == "OK" and body and isinstance(body[0], tuple) else ""
                        for address in _bounce_targets(head, raw, known):
                            bounced += remove_email(address, "bounced", "Address not found")
                        continue
                    if sender not in emailed or mid in seen:
                        continue
                    checked += 1
                    seen.add(mid)
                    if reply_tracker.is_automatic(head):
                        continue
                    num = part[0].split()[0]
                    typ2, body = box.fetch(num, "(BODY.PEEK[]<0.20000>)")
                    text = _text_part(body[0][1]) if typ2 == "OK" and body and isinstance(body[0], tuple) else ""
                    first = "\n".join(l for l in text.splitlines() if not l.startswith(">"))[:1500]
                    subject = reply_tracker._decode(head.get("Subject", ""))
                    lead = emailed[sender]
                    if STOP.search(f"{subject} {first}"):
                        store.update_lead(lead["id"], status="lost")
                        with store.connect() as con:
                            con.execute("UPDATE leads SET unsubscribed=1, next_email_at=NULL, manual_next_at=NULL WHERE id=?", (lead["id"],))
                        store.log_activity(lead["id"], "email", "unsubscribed", subject[:200])
                    else:
                        status = "interested" if INTEREST.search(f"{subject} {first}") else "replied"
                        if lead["status"] not in ("interested", "won"):
                            store.update_lead(lead["id"], status=status)
                        with store.connect() as con:
                            con.execute("UPDATE leads SET next_email_at=NULL, manual_next_at=NULL WHERE id=?", (lead["id"],))
                        store.log_activity(lead["id"], "email", "reply", f"{status}: {subject}"[:300])
                    updated += 1
        finally:
            try:
                box.logout()
            except Exception:
                pass
    store.set_setting("email_seen_replies", list(seen)[-3000:])
    store.set_setting("email_last_reply_check", store.now())
    return {"checked": checked, "updated": updated, "bounced": bounced}


# ------------------------------------------------------------------ status / background

def status():
    init()
    s = settings()
    steps = {r["step"]: r["n"] for r in store.rows(
        "SELECT COALESCE(email_step,0) step, COUNT(*) n FROM leads WHERE email IS NOT NULL AND email!='' GROUP BY step")}
    return {**s, "mailbox": mailbox(), "sent_today": sent_today(),
            "ready_to_start": len(due(500)),
            "with_email": sum(steps.values()), "by_step": steps,
            "unsubscribed": store.one("SELECT COUNT(*) n FROM leads WHERE unsubscribed=1")["n"],
            "last_reply_check": store.get_setting("email_last_reply_check"),
            "recent": store.rows("SELECT a.created_at, a.action, a.detail, l.business_name, l.contact_name, l.persona "
                                 "FROM activities a JOIN leads l ON l.id=a.lead_id WHERE a.channel='email' "
                                 "ORDER BY a.id DESC LIMIT 12")}


class AutoMailer:
    """Every 10 minutes: send the next few due emails (when switched on); every 30: read replies."""

    def __init__(self, interval=600):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None
        self._last_reply = 0

    def start(self):
        init()
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="delight-mailer", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        self._stop.wait(60)
        while not self._stop.is_set():
            try:
                if time.time() - self._last_reply > 1800:
                    self._last_reply = time.time()
                    check_replies()
                if settings()["auto"]:
                    run_batch()
            except Exception as exc:
                log.warning("delight mailer: %s", exc)
            self._stop.wait(self.interval)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", metavar="EMAIL")
    ap.add_argument("--persona", default="festive-gifting")
    args = ap.parse_args()
    init()
    if args.test:
        print(send_test(args.test, args.persona))
    else:
        print(status())
