"""
What did the buyer say? Reads the text of every buyer reply once and moves
the lead along the funnel by itself:

  asks for price / sample / quotation / catalogue / quantity  -> Interested
  "not interested", "remove me", "stop emailing" ...          -> Not interested
  anything else                                               -> stays Follow up

Only the buyer's own words count: the quoted original email below the reply
("On ... wrote:", "-----Original Message-----", "> " lines) is cut off, so
our own "Reply PRICE" line never marks a lead. An outcome a person set by
hand is never changed. Runs after every reply check; REPLY_INTENT=0 turns it off.

    python -m lead_engine.reply_intent
"""

import email
import imaplib
import json
import os
import re
from datetime import datetime, timezone
from email.header import decode_header, make_header

from .inbox_tidy import _all_mail
from .outreach import record_activity
from .reply_tracker import connected_mailboxes
from .storage import get_connection, init_storage

NOT_INTERESTED = re.compile(
    r"\b(not interested|no thanks|no thank you|not required|not needed|no requirement|"
    r"(do not|don'?t) (need|want|require|contact|email|mail)|remove (me|us|my|our)|"
    r"stop (mailing|emailing|sending)|unsubscribe|not looking|already (have|tied|using) (a )?(supplier|vendor))\b", re.I)
INTERESTED = re.compile(
    r"\b(price|prices|pricing|price ?list|rates?|quotation|quote|samples?|catalog(ue)?|brochure|moq|"
    r"minimum order|interested|requirements?|send (me|us) (the )?(details|more|info)|share (the )?(details|price|rates?)|"
    r"call me|contact me|whats ?app me|call (us|back)|place an? order|kgs?|tons?|tonnes?|quintals?|bulk|"
    r"distributor(ship)?|dealership|supply|set ?up a (call|meeting)|let'?s (meet|talk|discuss|connect)|"
    r"keen|meet(ing)?|please (call|share|send))\b"
    # no word boundary after these: mail apps often glue the signature on ("exploreRegards")
    r"|happy to (explore|discuss|connect|talk)|looping in|loop(ed)? in|forward(ed|ing)? (this|it) to", re.I)
# "Thank you for reaching out, we will get back to you" / "write to xyz@ for proposals": a desk, not a buyer.
ACKNOWLEDGEMENT = re.compile(
    r"(we will (get back|respond|revert|reply)|as soon as possible|within \d+ (working )?(hours|days)|"
    r"(share|send|write|mail|email)[^.]{0,80}\bat\s+\S+@\S+|reach (us|out) (at|on)\s+\S+@)", re.I)
# Where the quoted original starts when it shares a line with the reply.
INLINE_QUOTE = re.compile(
    r"(\bon\s.{3,120}?wrote:|-{2,}\s*original message\s*-{2,}|\bfrom:\s.{0,120}?dhampurgreen|\bsent from my\s)", re.I)
QUOTE_START = re.compile(
    r"^(on .{3,200}wrote:?|-+ ?original message ?-+|from: .*|sent from my .*|-----+|_{5,})\s*$", re.I)


def enabled():
    return os.getenv("REPLY_INTENT", "1").strip() != "0"


def own_words(text):
    """The reply without the quoted email under it."""
    lines = []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if QUOTE_START.match(stripped):
            break
        if stripped.startswith(">"):
            continue
        lines.append(line)
    words = re.sub(r"\s+", " ", " ".join(lines)).strip()
    cut = INLINE_QUOTE.search(words)
    return words[:cut.start()].strip() if cut else words


def intent(text):
    """-> 'NOT_INTERESTED', 'INTERESTED' or None, from the buyer's own words."""
    words = own_words(text)
    if NOT_INTERESTED.search(words):
        return "NOT_INTERESTED"
    if INTERESTED.search(words) and not ACKNOWLEDGEMENT.search(words):
        return "INTERESTED"
    return None


def _subject(message):
    try:
        return str(make_header(decode_header(message.get("Subject", ""))))
    except Exception:
        return message.get("Subject", "")


def body_text(message):
    """Plain text of an email (HTML stripped when there is no text part)."""
    plain, html = [], []
    for part in message.walk():
        if part.get_content_maintype() != "text" or part.get_filename():
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            continue
        (plain if part.get_content_subtype() == "plain" else html).append(text)
    if plain:
        return "\n".join(plain)
    text = "\n".join(html)
    text = re.sub(r"(?is)<(blockquote|style|script).*?</\1>", " ", text)  # quoted mail / code
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", text)
    return re.sub(r"<[^>]+>", " ", text)


def _pending(con):
    """Buyer replies not read yet, on leads still at Follow up."""
    con.execute("CREATE TABLE IF NOT EXISTS reply_intents (message_id TEXT PRIMARY KEY, lead_id INTEGER, "
                "intent TEXT, snippet TEXT, checked_at TEXT)")
    return con.execute(
        "SELECT e.message_id, e.lead_id FROM reply_events e JOIN lead_outreach o ON o.lead_id = e.lead_id "
        "WHERE e.kind = 'reply' AND COALESCE(o.outcome, 'FOLLOW_UP') = 'FOLLOW_UP' "
        "AND e.message_id NOT IN (SELECT message_id FROM reply_intents)").fetchall()


def _fetch(box, message_id):
    if not message_id.startswith("<"):
        return None  # no real Message-ID was recorded (hash): cannot look it up
    typ, data = box.uid("SEARCH", None, "HEADER", "Message-ID", f'"{message_id}"')
    uids = (data[0] or b"").split() if typ == "OK" else []
    if not uids:
        return None
    typ, parts = box.uid("FETCH", uids[-1], "(BODY.PEEK[])")
    for part in parts or []:
        if isinstance(part, tuple) and len(part) == 2:
            return email.message_from_bytes(part[1])
    return None


def check(dry_run=False):
    """Read every pending buyer reply once -> counts per intent (dry_run: only report)."""
    init_storage()
    counts = {"checked": 0, "INTERESTED": 0, "NOT_INTERESTED": 0, "unclear": 0, "not_found": 0, "seen": []}
    if not enabled():
        return counts
    with get_connection() as con:
        pending = {r["message_id"]: r["lead_id"] for r in _pending(con)}
    if not pending:
        return counts
    found = {}
    for settings in connected_mailboxes():
        todo = [m for m in pending if m not in found]
        if not todo:
            break
        box = imaplib.IMAP4_SSL(settings["host"], 993, timeout=60)
        try:
            box.login(settings["username"], settings["password"])
            folder = _all_mail(box)  # replies may be archived: search all mail
            box.select(f'"{folder}"' if folder else "INBOX", readonly=True)
            for message_id in todo:
                message = _fetch(box, message_id)
                if message is not None:
                    found[message_id] = message
        except (imaplib.IMAP4.error, OSError):
            continue
        finally:
            try:
                box.logout()
            except Exception:
                pass
    now = datetime.now(timezone.utc).isoformat()
    for message_id, lead_id in pending.items():
        message = found.get(message_id)
        if message is None:
            counts["not_found"] += 1
            continue
        counts["checked"] += 1
        words = own_words(body_text(message))
        result = intent(words)
        snippet = words[:160]
        if dry_run:
            counts["seen"].append((lead_id, result or "UNCLEAR", snippet))
            counts[result or "unclear"] += 1
            continue
        with get_connection() as con:
            con.execute("INSERT OR REPLACE INTO reply_intents VALUES (?, ?, ?, ?, ?)",
                        (message_id, lead_id, result or "UNCLEAR", snippet, now))
            con.commit()
            outcome = con.execute("SELECT outcome FROM lead_outreach WHERE lead_id = ?", (lead_id,)).fetchone()
        if result and outcome and (outcome[0] or "FOLLOW_UP") == "FOLLOW_UP":
            label = "asked for price / sample / details" if result == "INTERESTED" else "said not interested"
            record_activity(lead_id, "RESPONSE", channel="EMAIL", outcome=result,
                            notes=f"Reply {label} (read automatically): “{snippet}”")
            counts[result] += 1
            if result == "INTERESTED":
                from .price_list import auto_send

                if auto_send(lead_id, words):  # PRICE_LIST_AUTO=1: answer price / sample requests
                    counts["price_list_sent"] = counts.get("price_list_sent", 0) + 1
        elif not result:
            counts["unclear"] += 1
    return counts



if __name__ == "__main__":
    import sys

    print(json.dumps(check(dry_run="--dry-run" in sys.argv), indent=1, ensure_ascii=False))
