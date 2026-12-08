"""
Email reply tracking: closes the gap between "emailed" and "replied".

Reads the outreach mailbox (the same Gmail / Workspace login used for
sending, over IMAP) READ-ONLY and only message headers (sender, subject,
date) - nothing is marked as read and no message bodies are downloaded.

For every message from an address we emailed:
  - a real reply      -> lead moves to Replied (outcome "Follow up"),
                         follow-up date = today, so someone answers it
  - "unsubscribe"     -> Replied / Not interested (no more outreach)
  - out-of-office, automatic ticket -> noted only, the lead stays Approached
  - customer care desk -> noted only: a ticket answer is not a buyer's reply
  - bounce (mailer-daemon, X-Failed-Recipients) -> noted as bounced
Each message is handled once (reply_events table).
"""

import email
import hashlib
import imaplib
import json
import os
import re
import threading
from datetime import date, datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

from .emailer import ACCOUNTS, DEFAULT_ACCOUNT, email_settings
from .email_cleanup import clean as clean_emails
from .lead_quality import email_desk
from .outreach import CLOSED_OUTCOMES, record_activity
from .storage import get_connection, init_storage

STATE_KEY = "reply_tracker"
LOOKBACK_DAYS = 21
MAX_MESSAGES = 1500
AUTO_REPLY_RE = re.compile(
    r"^(automatic reply|auto[- ]?reply|auto:|out of (the )?office|autoreply|away from|on leave|vacation)"
    r"|\bticket (received|id\b|no\b|number|created)|ticket has been (created|received)|acknowledg(e)?ment"
    r"|^thank(s| you) for (contacting|writing|reaching)|case (closure|number)|self service portal", re.I
)


def is_automatic(message):
    """Headers that mail systems put on messages no person wrote."""
    auto = (message.get("Auto-Submitted") or "").strip().lower()
    precedence = (message.get("Precedence") or "").strip().lower()
    return bool((auto and auto != "no") or precedence in ("auto_reply", "bulk", "junk", "list")
                or message.get("X-Autoreply") or message.get("X-Autorespond"))
UNSUBSCRIBE_RE = re.compile(r"\b(unsubscribe|remove me|stop (sending|emailing)|do not (contact|email))\b", re.I)
BOUNCE_SENDERS = ("mailer-daemon", "postmaster", "mail delivery")

CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS reply_events (
    message_id TEXT PRIMARY KEY,
    lead_id INTEGER,
    kind TEXT,
    created_at TEXT
)
"""


def check_minutes():
    try:
        return max(5, int(os.getenv("REPLY_CHECK_MINUTES", "15")))
    except ValueError:
        return 15


def imap_settings(account=DEFAULT_ACCOUNT):
    s = email_settings(account)
    host = os.getenv("IMAP_HOST", "").strip()
    if not host:
        smtp = s["host"].lower()
        host = "imap.gmail.com" if "gmail" in smtp or "google" in smtp else re.sub(r"^smtp\.", "imap.", smtp)
    return {
        "account": s["account"],
        "host": host,
        "username": s["username"],
        "password": s["password"],
        "enabled": s["mode"] == "smtp" and bool(s["username"] and s["password"]),
    }


def connected_mailboxes():
    """IMAP settings of every connected sending mailbox (care, horeca, horeca2)."""
    return [cfg for cfg in (imap_settings(a) for a in ACCOUNTS) if cfg["enabled"]]


def _decode(value):
    try:
        return str(make_header(decode_header(value or ""))).strip()
    except Exception:
        return (value or "").strip()


def _state(con, value=None):
    if value is None:
        row = con.execute("SELECT value FROM integration_state WHERE key = ?", (STATE_KEY,)).fetchone()
        return json.loads(row["value"]) if row and row["value"] else None
    con.execute(
        "INSERT INTO integration_state (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (STATE_KEY, json.dumps(value), datetime.now(timezone.utc).isoformat()),
    )
    con.commit()


def status():
    init_storage()
    boxes = connected_mailboxes()
    with get_connection() as con:
        last = _state(con)
    return {
        "enabled": bool(boxes),
        "mailbox": ", ".join(b["username"] for b in boxes),
        "check_minutes": check_minutes(),
        "last_result": last,
    }


def _emailed_addresses(con):
    """address -> (lead_id, first send time) for every lead we emailed."""
    sent = {}
    for row in con.execute(
        "SELECT LOWER(TRIM(recipient)) AS address, lead_id, MIN(created_at) AS first_sent "
        "FROM outreach_messages WHERE channel = 'EMAIL' AND status = 'SENT' AND COALESCE(recipient, '') <> '' "
        "GROUP BY address, lead_id"
    ):
        sent.setdefault(row["address"], (row["lead_id"], row["first_sent"]))
    return sent


def fetch_headers(settings, since):
    """Yield parsed header-only messages from INBOX since ``since`` (read-only)."""
    box = imaplib.IMAP4_SSL(settings["host"], 993, timeout=30)
    try:
        box.login(settings["username"], settings["password"])
        box.select("INBOX", readonly=True)
        typ, data = box.search(None, f'(SINCE "{since:%d-%b-%Y}")')
        if typ != "OK":
            return
        ids = (data[0] or b"").split()[-MAX_MESSAGES:]
        for start in range(0, len(ids), 200):
            chunk = b",".join(ids[start:start + 200])
            typ, parts = box.fetch(
                chunk, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID X-FAILED-RECIPIENTS "
                "AUTO-SUBMITTED PRECEDENCE X-AUTOREPLY X-AUTORESPOND)])"
            )
            if typ != "OK":
                continue
            for part in parts:
                if isinstance(part, tuple) and len(part) == 2:
                    yield email.message_from_bytes(part[1])
    finally:
        try:
            box.logout()
        except Exception:
            pass


def classify(message):
    """-> (kind, sender address(es), subject, when, message id)."""
    sender = parseaddr(message.get("From", ""))[1].lower()
    subject = _decode(message.get("Subject", ""))
    try:
        when = parsedate_to_datetime(message.get("Date"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
    except Exception:
        when = None
    raw_id = (message.get("Message-ID") or "").strip()
    message_id = raw_id or hashlib.sha1(f"{sender}|{message.get('Date')}|{subject}".encode()).hexdigest()

    failed = message.get("X-Failed-Recipients", "")
    if failed or any(s in sender or s in (message.get("From", "").lower()) for s in BOUNCE_SENDERS):
        addresses = [a.lower() for _, a in getaddresses([failed]) if a]
        return "bounce", addresses, subject, when, message_id
    if UNSUBSCRIBE_RE.search(subject):
        return "unsubscribe", [sender], subject, when, message_id
    if AUTO_REPLY_RE.search(subject) or is_automatic(message):
        return "auto_reply", [sender], subject, when, message_id
    if email_desk(sender) == "wrong_desk":
        return "desk_reply", [sender], subject, when, message_id
    return "reply", [sender], subject, when, message_id


def _after_send(when, first_sent):
    if when is None or not first_sent:
        return True
    try:
        sent = datetime.fromisoformat(first_sent)
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=timezone.utc)
        return when >= sent - timedelta(minutes=5)
    except ValueError:
        return True


def undo_false_reply(con, lead_id):
    """Back to Approached when every "reply" of the lead turned out to be a
    ticket. Anything a person recorded on the lead is left alone."""
    state = con.execute("SELECT status, outcome FROM lead_outreach WHERE lead_id = ?", (lead_id,)).fetchone()
    if not state or (state["status"], state["outcome"]) != ("REVERTED", "FOLLOW_UP"):
        return False
    real = con.execute("SELECT 1 FROM reply_events WHERE lead_id = ? AND kind IN ('reply', 'unsubscribe')",
                       (lead_id,)).fetchone()
    manual = con.execute("SELECT 1 FROM lead_activities WHERE lead_id = ? AND activity_type = 'RESPONSE' "
                         "AND NOT (COALESCE(notes, '') LIKE 'Replied by email:%' AND created_by IS NULL)",
                         (lead_id,)).fetchone()
    if real or manual:
        return False
    con.execute("UPDATE lead_activities SET activity_type = 'NOTE', outcome = NULL, "
                "notes = 'Ticket / customer care, not a buyer reply: ' || substr(notes, 19) "
                "WHERE lead_id = ? AND activity_type = 'RESPONSE'", (lead_id,))
    con.execute("UPDATE lead_outreach SET status = 'APPROACHED', outcome = NULL, responded_at = NULL, updated_at = ? "
                "WHERE lead_id = ?", (datetime.now(timezone.utc).isoformat(), lead_id))
    con.commit()
    return True


def apply_message(con, sent, kind, addresses, subject, when, message_id):
    """Record one classified message; returns the kind applied or None."""
    seen = con.execute("SELECT kind, lead_id FROM reply_events WHERE message_id = ?", (message_id,)).fetchone()
    if seen:
        # Counted as a buyer's reply before tickets were recognised: correct it.
        if seen["kind"] == "reply" and kind in ("auto_reply", "desk_reply"):
            con.execute("UPDATE reply_events SET kind = ? WHERE message_id = ?", (kind, message_id))
            con.commit()
            return "corrected" if undo_false_reply(con, seen["lead_id"]) else None
        return None
    match = next(((a, sent[a]) for a in addresses if a in sent), None)
    if match is None or not _after_send(when, match[1][1]):
        return None
    address, (lead_id, _first) = match
    con.execute(
        "INSERT INTO reply_events (message_id, lead_id, kind, created_at) VALUES (?, ?, ?, ?)",
        (message_id, lead_id, kind, datetime.now(timezone.utc).isoformat()),
    )
    con.commit()

    outreach = con.execute("SELECT status, outcome FROM lead_outreach WHERE lead_id = ?", (lead_id,)).fetchone()
    status_, outcome = (outreach["status"], outreach["outcome"]) if outreach else ("TO_APPROACH", None)
    short = subject[:120] or "(no subject)"
    today = date.today().isoformat()

    if kind == "bounce":
        record_activity(lead_id, "NOTE", channel="EMAIL",
                        notes=f"Email bounced: {address} does not accept mail - find another contact")
    elif kind == "auto_reply":
        record_activity(lead_id, "NOTE", channel="EMAIL", notes=f"Auto-reply received: {short}")
    elif kind == "desk_reply":
        record_activity(lead_id, "NOTE", channel="EMAIL",
                        notes=f"Customer care answered (not a buyer): {short} - read it, it may name the purchase contact")
    elif kind == "unsubscribe":
        record_activity(lead_id, "RESPONSE", channel="EMAIL", outcome="NOT_INTERESTED",
                        notes=f"Unsubscribe request by email: {short}")
    elif status_ != "REVERTED":
        record_activity(lead_id, "RESPONSE", channel="EMAIL", outcome="FOLLOW_UP", next_follow_up=today,
                        notes=f"Replied by email: {short} - answer it from {address}'s thread in the mailbox")
    elif outcome not in CLOSED_OUTCOMES:
        record_activity(lead_id, "NOTE", channel="EMAIL", next_follow_up=today,
                        notes=f"New email reply: {short}")
    else:
        record_activity(lead_id, "NOTE", channel="EMAIL", notes=f"New email reply: {short}")
    return kind


def check_replies(days=LOOKBACK_DAYS):
    init_storage()
    boxes = connected_mailboxes()
    counts = {"reply": 0, "unsubscribe": 0, "auto_reply": 0, "desk_reply": 0, "corrected": 0,
              "bounce": 0, "scanned": 0}
    errors = []
    with get_connection() as con:
        con.execute(CREATE_EVENTS)
        if not boxes:
            result = {"status": "OFF", "message": "Connect Gmail (Message templates page) to track replies",
                      "at": datetime.now(timezone.utc).isoformat()}
            _state(con, result)
            return result
        sent = _emailed_addresses(con)
        since = date.today() - timedelta(days=days)
        for settings in boxes:  # replies can arrive in any of the sending mailboxes
            try:
                for message in fetch_headers(settings, since):
                    counts["scanned"] += 1
                    applied = apply_message(con, sent, *classify(message))
                    if applied:
                        counts[applied] += 1
            except (imaplib.IMAP4.error, OSError) as exc:
                text = str(exc)
                hint = (" - in Gmail settings make sure IMAP access is on" if "imap" in text.lower()
                        or "auth" in text.lower() else "")
                errors.append(f"{settings['username']}: {text[:150]}{hint}")
        if errors and not counts["scanned"]:
            result = {"status": "ERROR", "message": "Could not read the mailbox: " + "; ".join(errors),
                      "at": datetime.now(timezone.utc).isoformat()}
            _state(con, result)
            return result
        result = {
            "status": "OK",
            "message": (f"{counts['reply']} new replies, {counts['unsubscribe']} unsubscribes, "
                        f"{counts['bounce']} bounces, {counts['auto_reply'] + counts['desk_reply']} tickets / auto-replies "
                        f"(checked {counts['scanned']} emails in {len(boxes)} mailbox{'es' if len(boxes) > 1 else ''})"
                        + (f"; problems: {'; '.join(errors)}" if errors else "")),
            "at": datetime.now(timezone.utc).isoformat(),
            **counts,
        }
        _state(con, result)
    if counts["bounce"]:
        clean_emails()  # a bounced address comes off its leads right away
    return result


class AutoCheck:
    """Background thread that checks for replies every REPLY_CHECK_MINUTES."""

    def __init__(self):
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="reply-tracker", daemon=True)
        self._thread.start()

    def _run(self):
        self._stop.wait(45)  # let the app finish starting
        while not self._stop.is_set():
            if connected_mailboxes():
                try:
                    check_replies()
                except Exception:
                    pass  # never kill the thread
                try:
                    from .reply_intent import check as read_replies  # Interested / Not interested from the text

                    read_replies()
                except Exception:
                    pass
                try:
                    from .sent_mail import sync as sent_sync  # emails sent straight from Gmail

                    sent_sync()
                except Exception:
                    pass
                try:
                    from . import inbox_tidy  # Inbox = real replies only (after they are recorded)

                    if inbox_tidy.enabled():
                        inbox_tidy.tidy()
                except Exception:
                    pass
                try:
                    from .messaging import clear_resent_failures  # failed, then sent fine later

                    clear_resent_failures()
                except Exception:
                    pass
                try:
                    from .inbox_leads import sync  # website contact-form enquiries

                    sync(days=3)
                except Exception:
                    pass
                try:
                    from .learning import train  # re-learn which buyer types reply

                    train()
                except Exception:
                    pass
                try:
                    from .lead_quality import update_all  # new leads and contacts get a reply chance

                    update_all()
                    from .personas import update_all as file_personas  # and a persona

                    file_personas()
                except Exception:
                    pass
            self._stop.wait(check_minutes() * 60)

    def stop(self):
        self._stop.set()
