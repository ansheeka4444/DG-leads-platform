"""
Keep the outreach mailboxes' Inbox for real replies only.

Every email the team sends is also shown in the Inbox (the owner wants to
see all outgoing mail there): Gmail files mail sent over SMTP under Sent only,
so the sent messages get the Inbox label too (they stay in Sent as well).
SENT_IN_INBOX=0 switches back to keeping sent mail out of the Inbox.
Every campaign also brings back out-of-office replies, ticket
acknowledgements and bounces. For every connected Gmail mailbox this:

  - shows every sent email in the Inbox as well (SENT_IN_INBOX, default on);
    with SENT_IN_INBOX=0 our own sent copies are taken out of the Inbox
  - moves auto-replies, ticket / customer-care answers and bounces about
    outreach emails to the labels "Outreach/Auto-replies" and
    "Outreach/Bounces" (out of the Inbox)
  - leaves real replies, and every mail that has nothing to do with outreach
    (colleagues, orders, accounts...), in the Inbox

Nothing is deleted or marked as read: archived mail stays in All Mail and
under its label. The reply tracker has already recorded every message on its
lead before this runs. INBOX_TIDY=0 in .env switches it off.
"""

import email
import imaplib
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import getaddresses, parseaddr

from .reply_tracker import classify, connected_mailboxes
from .storage import get_connection, init_storage

STATE_KEY = "inbox_tidy"
LABELS = {"auto_reply": "Outreach/Auto-replies", "desk_reply": "Outreach/Auto-replies", "bounce": "Outreach/Bounces"}
HEADERS = ("FROM TO CC SUBJECT DATE MESSAGE-ID X-FAILED-RECIPIENTS AUTO-SUBMITTED PRECEDENCE "
           "X-AUTOREPLY X-AUTORESPOND")
DEFAULT_DAYS = 3
FIRST_RUN_DAYS = 90


def enabled():
    return os.getenv("INBOX_TIDY", "1").strip() != "0"


def sent_in_inbox():
    return os.getenv("SENT_IN_INBOX", "1").strip() != "0"


def outreach_addresses(con):
    """-> (addresses we emailed, addresses on leads), lower case."""
    emailed = {r[0] for r in con.execute(
        "SELECT LOWER(TRIM(recipient)) FROM outreach_messages WHERE channel = 'EMAIL' AND COALESCE(recipient, '') <> ''")}
    try:
        emailed.update(r[0] for r in con.execute("SELECT address FROM sent_mail_events"))
    except Exception:
        pass  # Sent-folder scan has not run yet
    on_leads = set(emailed)
    for sql in ("SELECT LOWER(TRIM(email)) FROM contact_recovery WHERE COALESCE(email, '') <> ''",
                "SELECT LOWER(TRIM(contact_email)) FROM lead_outreach WHERE COALESCE(contact_email, '') <> ''"):
        on_leads.update(r[0] for r in con.execute(sql))
    return emailed, on_leads


_TICKET_RE = re.compile(r"(ticket|\[#)", re.I)


def decide(message, mailbox_address, emailed, on_leads):
    """-> None (leave it), 'sent_copy', 'auto_reply', 'desk_reply' or 'bounce'."""
    sender = parseaddr(message.get("From", ""))[1].lower()
    if sender == mailbox_address.lower():
        return None if sent_in_inbox() else "sent_copy"
    kind, addresses, subject, *_ = classify(message)
    if kind not in LABELS:
        return None  # a real reply, or ordinary mail
    if kind == "bounce":
        failed = {a.lower() for _, a in getaddresses([message.get("X-Failed-Recipients", "")]) if a}
        return "bounce" if failed & on_leads else None
    if not any(a in emailed for a in addresses):
        return None  # e.g. IndiaMART account notices: we never emailed them
    if kind == "desk_reply" and not _TICKET_RE.search(subject or ""):
        return None  # a person at the desk wrote back (may name the buyer): stays in the Inbox
    return kind


def _folder(box, flag):
    """A Gmail special folder by its flag (the name depends on the account language)."""
    typ, folders = box.list()
    for line in folders or []:
        text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
        flags, _, rest = text.partition(")")
        if flag in flags.lower():
            return rest.rsplit(' "/" ', 1)[-1].strip().strip('"')
    return None


def _all_mail(box):
    """Gmail's All Mail folder (flag \\All)."""
    return _folder(box, "\\all")


def show_sent_in_inbox(box, since):
    """Give every email sent since ``since`` the Inbox label -> how many."""
    sent = _folder(box, "\\sent")
    if not sent:
        return 0
    box.select(f'"{sent}"')
    typ, data = box.uid("SEARCH", "X-GM-RAW", f'"-in:inbox after:{since:%Y/%m/%d}"')
    uids = (data[0] or b"").split() if typ == "OK" else []
    for start in range(0, len(uids), 300):
        box.uid("STORE", b",".join(uids[start:start + 300]), "+X-GM-LABELS", "(\\Inbox)")
    return len(uids)


def _is_gmail(box):
    typ, caps = box.capability()
    return typ == "OK" and b"X-GM-EXT-1" in (caps[0] or b"")


def tidy_mailbox(settings, since, known, sent_since=None):
    """-> counts of what was moved in this mailbox (``known`` = outreach_addresses(con))."""
    counts = {"sent_copy": 0, "auto_reply": 0, "desk_reply": 0, "bounce": 0, "checked": 0, "sent_to_inbox": 0}
    box = imaplib.IMAP4_SSL(settings["host"], 993, timeout=120)
    try:
        box.login(settings["username"], settings["password"])
        if not _is_gmail(box):
            return {**counts, "skipped": "not a Gmail mailbox"}
        for label in set(LABELS.values()):
            try:
                box.create(f'"{label}"')
            except imaplib.IMAP4.error:
                pass  # already there
        box.select("INBOX")  # read-write: labels change, nothing is deleted
        typ, data = box.uid("SEARCH", None, f'(SINCE "{since:%d-%b-%Y}")')
        uids = (data[0] or b"").split() if typ == "OK" else []
        moves = {}
        for start in range(0, len(uids), 200):
            typ, parts = box.uid("FETCH", b",".join(uids[start:start + 200]), f"(UID BODY.PEEK[HEADER.FIELDS ({HEADERS})])")
            if typ != "OK":
                continue
            for part in parts:
                if not (isinstance(part, tuple) and len(part) == 2):
                    continue
                counts["checked"] += 1
                head = part[0].decode(errors="replace")
                uid = head.split("UID ", 1)[1].split()[0].rstrip(")") if "UID " in head else None
                action = decide(email.message_from_bytes(part[1]), settings["username"], *known)
                if uid and action:
                    moves.setdefault(action, []).append(uid)
        archive = _all_mail(box) if moves else None
        if moves and not archive:
            return {**counts, "skipped": "All Mail folder not found"}
        for action, ids in moves.items():
            for start in range(0, len(ids), 300):
                chunk = ",".join(ids[start:start + 300])
                if action in LABELS:
                    box.uid("STORE", chunk, "+X-GM-LABELS", f'("{LABELS[action]}")')
                # Gmail ignores removing \Inbox while INBOX is selected; moving to
                # All Mail is Gmail's "Archive": labels and the Sent copy stay.
                typ, _ = box.uid("MOVE", chunk, f'"{archive}"')
                if typ != "OK":
                    raise imaplib.IMAP4.error(f"Gmail refused to archive ({typ})")
            counts[action] += len(ids)
        if sent_in_inbox():
            counts["sent_to_inbox"] = show_sent_in_inbox(box, sent_since or since)
    finally:
        try:
            box.logout()
        except Exception:
            pass
    return counts


def tidy(days=None):
    """Tidy every connected mailbox -> summary (also kept for the dashboard)."""
    init_storage()
    boxes = connected_mailboxes()
    with get_connection() as con:
        row = con.execute("SELECT value FROM integration_state WHERE key = ?", (STATE_KEY,)).fetchone()
        first_run = row is None
        # The first run with "sent mail in the Inbox" also brings back the sent
        # copies earlier runs archived.
        sent_first = first_run or not json.loads(row[0]).get("sent_in_inbox")
        known = outreach_addresses(con)
    days = days or (FIRST_RUN_DAYS if first_run else DEFAULT_DAYS)
    since = date.today() - timedelta(days=days)
    sent_since = date.today() - timedelta(days=max(days, FIRST_RUN_DAYS if sent_first else DEFAULT_DAYS))
    result = {"at": datetime.now(timezone.utc).isoformat(), "days": days, "mailboxes": {}, "errors": [],
              "sent_in_inbox": sent_in_inbox()}
    for settings in boxes:
        try:
            result["mailboxes"][settings["username"]] = tidy_mailbox(settings, since, known, sent_since)
        except (imaplib.IMAP4.error, OSError) as exc:
            result["errors"].append(f"{settings['username']}: {str(exc)[:150]}")
    moved = sum(c.get(k, 0) for c in result["mailboxes"].values() for k in ("sent_copy", "auto_reply", "desk_reply", "bounce"))
    shown = sum(c.get("sent_to_inbox", 0) for c in result["mailboxes"].values())
    result["message"] = (f"Inbox tidied: {shown} sent emails shown in the Inbox, {moved} auto-replies / bounces "
                         f"moved to Outreach labels in {len(result['mailboxes'])} mailbox(es); real replies stay")
    with get_connection() as con:
        con.execute(
            "INSERT INTO integration_state (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (STATE_KEY, json.dumps(result), result["at"]),
        )
        con.commit()
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Keep only real replies in the outreach Inboxes")
    parser.add_argument("--days", type=int, default=None)
    print(json.dumps(tidy(parser.parse_args().days), indent=1))
