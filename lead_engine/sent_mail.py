"""
Emails the team sent straight from Gmail (not through the dashboard).

Reads the Sent folder of every connected mailbox READ-ONLY, headers only
(To / Cc / Subject / Date). A lead whose address was written to there and is
still "To approach" moves to Approached, and the email is logged so replies
to it are tracked like any dashboard email. Emails the dashboard sent itself
are already recorded and are skipped. Each (message, address) is handled once.
"""

import email
import imaplib
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import getaddresses

from .outreach import record_activity
from .reply_tracker import _decode, connected_mailboxes
from .storage import get_connection, init_storage

LOOKBACK_DAYS = 30
MAX_MESSAGES = 2000
SENT_NAMES = ("[Gmail]/Sent Mail", "[Google Mail]/Sent Mail", "Sent", "Sent Items", "Sent Mail")
OWN_DOMAINS = ("dhampurgreen.com",)

CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS sent_mail_events (
    message_id TEXT NOT NULL,
    address TEXT NOT NULL,
    lead_id INTEGER,
    created_at TEXT,
    PRIMARY KEY (message_id, address)
)
"""


def _sent_folder(box):
    """Name of the Sent folder (Gmail marks it \\Sent; its name depends on the language)."""
    typ, folders = box.list()
    names = []
    for line in folders or []:
        text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
        match = re.match(r'\((?P<flags>[^)]*)\)\s+"[^"]*"\s+(?P<name>.+)$', text)
        if not match:
            continue
        name = match["name"].strip().strip('"')
        if "\\sent" in match["flags"].lower():
            return name
        names.append(name)
    return next((n for n in SENT_NAMES if n in names), None)


def fetch_sent(settings, since):
    """Yield header-only messages from the Sent folder since ``since``."""
    box = imaplib.IMAP4_SSL(settings["host"], 993, timeout=30)
    try:
        box.login(settings["username"], settings["password"])
        folder = _sent_folder(box)
        if not folder:
            return
        typ, _ = box.select(f'"{folder}"', readonly=True)
        if typ != "OK":
            return
        typ, data = box.search(None, f'(SINCE "{since:%d-%b-%Y}")')
        if typ != "OK":
            return
        ids = (data[0] or b"").split()[-MAX_MESSAGES:]
        for start in range(0, len(ids), 200):
            typ, parts = box.fetch(b",".join(ids[start:start + 200]),
                                   "(BODY.PEEK[HEADER.FIELDS (TO CC BCC SUBJECT DATE MESSAGE-ID)])")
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


def _lead_addresses(con):
    """address -> lead ids (lead email and outreach contact email)."""
    found = {}
    for row in con.execute(
        "SELECT l.id, LOWER(TRIM(COALESCE(l.email, ''))) AS a, LOWER(TRIM(COALESCE(o.contact_email, ''))) AS b "
        "FROM contact_recovery l LEFT JOIN lead_outreach o ON o.lead_id = l.id "
        "WHERE COALESCE(l.archived, 0) = 0"
    ):
        for address in {row["a"], row["b"]} - {""}:
            found.setdefault(address, []).append(row["id"])
    return found


def _dashboard_sent(con):
    return {r[0] for r in con.execute(
        "SELECT DISTINCT LOWER(TRIM(recipient)) FROM outreach_messages WHERE channel = 'EMAIL' AND status = 'SENT'")}


def apply_message(con, message, mailbox, leads, already_sent, own):
    """Mark the not-yet-approached leads this sent email went to; -> count."""
    subject = _decode(message.get("Subject", ""))[:150] or "(no subject)"
    message_id = (message.get("Message-ID") or "").strip() or f"{message.get('Date')}|{subject}"
    recipients = {a.lower().strip() for _, a in getaddresses(
        [message.get(h, "") for h in ("To", "Cc", "Bcc")]) if a}
    marked = 0
    for address in sorted(recipients):
        if address in own or address.split("@")[-1] in OWN_DOMAINS or address in already_sent:
            continue
        lead_ids = leads.get(address)
        if not lead_ids:
            continue
        new = con.execute("INSERT OR IGNORE INTO sent_mail_events VALUES (?, ?, ?, ?)",
                          (message_id, address, lead_ids[0], datetime.now(timezone.utc).isoformat())).rowcount
        con.commit()
        if not new:
            continue
        for lead_id in lead_ids:
            stage = con.execute("SELECT COALESCE(status, 'TO_APPROACH') FROM lead_outreach WHERE lead_id = ?",
                                (lead_id,)).fetchone()
            if stage and stage[0] != "TO_APPROACH":
                continue
            con.execute(
                "INSERT INTO outreach_messages (lead_id, channel, audience, recipient, subject, body, status, "
                "created_by, created_at, sender) VALUES (?, 'EMAIL', NULL, ?, ?, NULL, 'SENT', 'Gmail', ?, ?)",
                (lead_id, address, subject, datetime.now(timezone.utc).isoformat(), mailbox["account"]),
            )
            con.commit()
            record_activity(lead_id, "APPROACH", channel="EMAIL", created_by="Gmail",
                            notes=f"Email sent from Gmail ({mailbox['username']}) to {address}: {subject}")
            marked += 1
    return marked


def sync(days=LOOKBACK_DAYS):
    """Scan every connected mailbox's Sent folder -> {'approached': n, ...}."""
    init_storage()
    boxes = connected_mailboxes()
    result = {"approached": 0, "scanned": 0, "errors": []}
    if not boxes:
        return result
    own = {b["username"].lower() for b in boxes}
    since = date.today() - timedelta(days=days)
    with get_connection() as con:
        con.execute(CREATE_EVENTS)
        leads = _lead_addresses(con)
        already_sent = _dashboard_sent(con)
        for mailbox in boxes:
            try:
                for message in fetch_sent(mailbox, since):
                    result["scanned"] += 1
                    result["approached"] += apply_message(con, message, mailbox, leads, already_sent, own)
            except (imaplib.IMAP4.error, OSError) as exc:
                result["errors"].append(f"{mailbox['username']}: {str(exc)[:150]}")
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Mark leads emailed from Gmail as Approached")
    parser.add_argument("--days", type=int, default=LOOKBACK_DAYS)
    print(sync(days=parser.parse_args().days))
