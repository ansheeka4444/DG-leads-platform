"""
Website contact-form enquiries -> inbound leads.

dhampurgreen.com (Shopify) emails every contact-form message to the outreach
mailbox ("New customer message on ..." with Name / Email / Phone / Body).
This reads ONLY those notification emails, read-only, and sorts each one:

  buyer     bulk / wholesale / distributor / price / hamper / shop needs
            -> imported as an inbound lead (source "Website", hot)
  supplier  someone offering to sell to Dhampur Green -> skipped
  support   shopper order / delivery / refund questions -> skipped
  spam      SEO, web design, loans ... -> skipped
  other     general messages -> skipped (counted, visible in the stats)

Each message is processed once (inbox_messages table). Enquiries older than
FOLLOW_UP_WINDOW_DAYS are imported without a follow-up for today.
"""

import email
import imaplib
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from .inbound import save_inbound
from .outreach import update_outreach
from .reply_tracker import _decode, connected_mailboxes, imap_settings
from .storage import get_connection, init_storage

SHOPIFY_QUERY = '(FROM "shopify.com" SUBJECT "New customer message")'
FOLLOW_UP_WINDOW_DAYS = 30
DEFAULT_IMPORT_DAYS = 365

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS inbox_messages (
    message_id TEXT PRIMARY KEY,
    kind TEXT,
    lead_id INTEGER,
    received_at TEXT,
    processed_at TEXT
)
"""


def _re(words):
    return re.compile(r"\b(" + "|".join(words) + r")\b", re.I)


SPAM_RE = _re([
    r"seo", r"backlinks?", r"web ?site design", r"web ?development", r"website redesign", r"digital marketing",
    r"google first page", r"first page of google", r"app development", r"guest post", r"crypto", r"casino",
    r"loan", r"social media marketing", r"lead generation services", r"ranking", r"domain", r"hosting",
    r"bitcoin", r"investment opportunity", r"marketing agency", r"increase (your )?sales",
    r"3pl", r"fulfil+ment (center|centre|services)", r"pick, pack", r"counterfeits?", r"job", r"vacancy",
    r"resume", r"electrician", r"loading contract", r"loding",
])
SUPPLIER_RE = _re([
    r"we manufacture", r"we are (a |an )?(leading )?(manufacturer|supplier|exporter)s?", r"manufacturing unit",
    r"we supply", r"supplier of", r"vendor registration", r"your procurement", r"our products", r"we offer",
    r"we provide", r"we are exporters?", r"packaging (solutions|material)", r"onboard (us|our)", r"empanel",
    r"product samples and lab", r"sourcing sugarcane", r"farmer producer", r"\bfpo\b", r"we produce",
    r"our (factory|plant|mill)", r"become your (supplier|vendor)",
])
SUPPORT_RE = _re([
    r"my order", r"order (id|no|number|#)", r"not (yet )?(received|delivered)", r"delivery", r"refund",
    r"tracking", r"damaged", r"cancel", r"return", r"wrong (item|product)", r"payment (failed|deducted)",
    r"coupon", r"discount code", r"invoice for (my|order)", r"replace(ment)?", r"courier", r"shipped",
])
BUYER_RE = _re([
    r"bulk", r"wholesale", r"wholesaler", r"distributors?(hip)?", r"dealers?(hip)?", r"franchise", r"stockist",
    r"quotation", r"quote", r"price list", r"rates?", r"pricing", r"per kg", r"\d+\s?(kg|kgs|tons?|tonnes?|mt|quintals?)",
    r"tonnes?", r"quintals?", r"corporate", r"gifting", r"hampers?", r"export", r"import", r"requirement",
    r"b2b", r"my (shop|store)", r"our (shop|store|restaurant|hotel|bakery|cafe|outlet)", r"supermarket",
    r"retail(er)?", r"restaurant", r"hotel", r"bakery", r"sweets?", r"catering", r"caterers?", r"gst",
    r"purchase", r"buy in", r"want to (buy|purchase|order)", r"looking for", r"interested in (buying|your)",
    r"sample", r"monthly", r"regular (supply|order)", r"business enquiry", r"tie[ -]?up", r"partnership",
    r"required?", r"need", r"factory", r"sachets?", r"using your products?", r"i want", r"cafe", r"horeca",
    r"invert", r"syrup", r"molasses", r"treacle",
])
# Clear B2B signals that win over order / delivery words.
STRONG_BUYER_RE = _re([
    r"bulk", r"wholesale", r"wholesaler", r"distributors?(hip)?", r"dealers?(hip)?", r"franchise", r"quotation",
    r"price list", r"\d+\s?(kg|kgs|tons?|tonnes?|mt|quintals?)", r"tonnes?", r"quintals?", r"corporate",
    r"hampers?", r"factory", r"horeca", r"b2b", r"export",
])
PRODUCT_RE = _re([r"jaggery", r"gur", r"brown sugar", r"demerara", r"khandsari", r"sulphur[ -]?free", r"sugar",
                  r"honey", r"syrup", r"hampers?", r"gift"])
COMPANY_RE = re.compile(
    r"(?:\bfrom|\bat|\bon behalf of|\bm/s\.?|\bcompany(?: name)?\s*[:\-])\s+((?:[A-Z0-9][\w&.'\-]*\s?){1,7})",
)


# Business type from what the enquirer wrote (picks the outreach template).
AUDIENCE_HINTS = (
    ("wholesale", _re([r"wholesale", r"wholesaler", r"distributors?(hip)?", r"dealers?(hip)?", r"stockist",
                       r"franchise", r"trader", r"super ?stockist"])),
    ("manufacturers", _re([r"factory", r"manufactur\w*", r"biscuits?", r"cookies", r"invert", r"production"])),
    ("confectioners", _re([r"sweets?", r"mithai", r"halwai", r"confection\w*", r"chocolates?"])),
    ("bakery", _re([r"bakery", r"bakers?", r"cakes?", r"pastry"])),
    ("caterers", _re([r"caterers?", r"catering", r"banquet", r"events?"])),
    ("chefs_horeca", _re([r"cafe", r"restaurant", r"hotel", r"horeca", r"dishes", r"kitchen", r"sachets?"])),
    ("dairy_beverages", _re([r"dairy", r"ice ?cream", r"juice", r"beverages?", r"tea", r"coffee"])),
    ("retail", _re([r"my (shop|store)", r"supermarket", r"retail(er)?", r"kirana", r"grocery", r"mart"])),
)


def audience_for(text):
    for key, pattern in AUDIENCE_HINTS:
        if pattern.search(text or ""):
            return key
    return "other"


def is_place_name(text):
    """'Bihar', 'Uttar Pradesh', 'Mumbai' ... are locations, not company names."""
    from .india_locations import INDIA_LOCATIONS

    value = (text or "").strip().lower()
    places = {s.lower() for s in INDIA_LOCATIONS} | {c.lower() for cities in INDIA_LOCATIONS.values() for c in cities}
    return value in places or value in {"india", "delhi ncr", "ncr", "abroad", "dubai", "usa", "uk"}


def classify(text):
    """-> 'buyer' | 'supplier' | 'support' | 'spam' | 'other'."""
    if SPAM_RE.search(text):
        return "spam"
    buyer = BUYER_RE.search(text)
    supplier = SUPPLIER_RE.search(text)
    # "We manufacture biscuits and need 2 tonnes of sugar" is a buyer.
    needs = re.search(r"\b(need|required?|requirement|looking for|want|purchase|quotation|price|rates?)\b",
                      text, re.I)
    if supplier and not needs:
        return "supplier"
    if SUPPORT_RE.search(text) and not STRONG_BUYER_RE.search(text):
        return "support"
    if buyer:
        return "buyer"
    return "other"


def _field(lines, label):
    for i, line in enumerate(lines):
        if line.rstrip(":").strip().lower() == label.lower():
            value = lines[i + 1] if i + 1 < len(lines) else ""
            return "" if value.rstrip(":").lower() in ("email", "phone", "body", "name", "country code") else value
        if line.lower().startswith(label.lower() + ":") and len(line) > len(label) + 1:
            return line.split(":", 1)[1].strip()
    return ""


def parse_contact_form(raw_message):
    """Shopify contact-form notification -> dict (None if it is not one)."""
    msg = email.message_from_bytes(raw_message) if isinstance(raw_message, bytes) else raw_message
    body = ""
    for part in msg.walk():
        kind = part.get_content_type()
        if kind not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True) or b""
        text = payload.decode(part.get_content_charset() or "utf-8", "replace")
        if kind == "text/html":
            text = BeautifulSoup(text, "html.parser").get_text("\n")
        if not body or kind == "text/plain":
            body = text
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    if not any(l.lower().startswith("name") for l in lines):
        return None
    try:
        start = next(i for i, l in enumerate(lines) if l.rstrip(":").lower() == "body") + 1
    except StopIteration:
        start = len(lines)
    text_lines = []
    for line in lines[start:]:
        if set(line) <= {"-"} or "spam filtering for contact forms" in line.lower():
            break
        text_lines.append(line)
    message = " ".join(text_lines).strip()
    try:
        received = parsedate_to_datetime(msg.get("Date"))
    except Exception:
        received = datetime.now(timezone.utc)
    if received.tzinfo is None:
        received = received.replace(tzinfo=timezone.utc)
    company = ""
    match = COMPANY_RE.search(message)
    if match:
        company = re.split(r"\s(?:based|located|in|we|and|is|are)\b", match.group(1).strip())[0].strip(" .,")
        if is_place_name(company):
            company = ""
    return {
        "message_id": (msg.get("Message-ID") or "").strip(),
        "received": received,
        "name": _field(lines, "Name"),
        "email": _field(lines, "Email"),
        "phone": _field(lines, "Phone"),
        "country": _field(lines, "Country Code"),
        "message": message,
        "company": company if 3 <= len(company) <= 80 else "",
        "products": sorted({m.lower() for m in PRODUCT_RE.findall(message)}),
    }


def _fetch(settings, since):
    box = imaplib.IMAP4_SSL(settings["host"], 993, timeout=60)
    try:
        box.login(settings["username"], settings["password"])
        box.select("INBOX", readonly=True)
        typ, data = box.search(None, f'{SHOPIFY_QUERY[:-1]} SINCE "{since:%d-%b-%Y}")')
        if typ != "OK":
            return
        ids = (data[0] or b"").split()
        for start in range(0, len(ids), 50):
            typ, parts = box.fetch(b",".join(ids[start:start + 50]), "(BODY.PEEK[])")
            if typ != "OK":
                continue
            for part in parts:
                if isinstance(part, tuple) and len(part) == 2:
                    yield part[1]
    finally:
        try:
            box.logout()
        except Exception:
            pass


def process(enquiry, con):
    """Classify and (for buyers) import one parsed enquiry. Returns the kind or None if seen."""
    message_id = enquiry["message_id"] or f"{enquiry['email']}|{enquiry['received'].isoformat()}"
    if con.execute("SELECT 1 FROM inbox_messages WHERE message_id = ?", (message_id,)).fetchone():
        return None
    kind = classify(f"{enquiry['message']} {enquiry['company']}")
    lead_id = None
    if kind == "buyer" and (enquiry["email"] or enquiry["phone"]):
        try:
            result = save_inbound({
                "source": "Website",
                "external_id": message_id,
                "name": enquiry["name"],
                "company": enquiry["company"],
                "phone": enquiry["phone"],
                "email": enquiry["email"],
                "product": ", ".join(enquiry["products"]),
                "audience": audience_for(enquiry["message"]),
                "message": f"Website contact form ({enquiry['received']:%d %b %Y}): {enquiry['message'][:800]}",
            })
            lead_id = result["lead_id"]
            age = (datetime.now(timezone.utc) - enquiry["received"]).days
            if age > FOLLOW_UP_WINDOW_DAYS and result.get("created"):
                update_outreach(lead_id, created_by="Website", next_follow_up=None)
        except ValueError:
            kind = "other"
    con.execute(
        "INSERT OR IGNORE INTO inbox_messages (message_id, kind, lead_id, received_at, processed_at) VALUES (?, ?, ?, ?, ?)",
        (message_id, kind, lead_id, enquiry["received"].isoformat(), datetime.now(timezone.utc).isoformat()),
    )
    con.commit()
    return kind


def sync(days=3):
    """Import new contact-form enquiries from the last ``days`` days."""
    init_storage()
    boxes = connected_mailboxes()
    if not boxes:
        return {"status": "OFF", "message": "Connect Gmail (Message templates page) to import website enquiries"}
    counts = Counter()
    errors = []
    with get_connection() as con:
        con.execute(CREATE_TABLE)
        con.commit()
        for settings in boxes:  # Shopify may notify any of the connected mailboxes
            try:
                for raw in _fetch(settings, date.today() - timedelta(days=days)):
                    enquiry = parse_contact_form(raw)
                    if enquiry is None:
                        continue
                    kind = process(enquiry, con)
                    if kind:
                        counts[kind] += 1
            except (imaplib.IMAP4.error, OSError) as exc:
                errors.append(f"{settings['username']}: {str(exc)[:150]}")
        if errors and not sum(counts.values()):
            return {"status": "ERROR", "message": "Could not read the mailbox: " + "; ".join(errors)}
    return {
        "status": "OK",
        "message": (f"{counts['buyer']} buyer enquiries imported; skipped {counts['supplier']} supplier pitches, "
                    f"{counts['support']} order/support messages, {counts['spam']} spam, {counts['other']} other"),
        **{k: counts[k] for k in ("buyer", "supplier", "support", "spam", "other")},
    }


def stats():
    init_storage()
    with get_connection() as con:
        con.execute(CREATE_TABLE)
        rows = con.execute(
            "SELECT kind, COUNT(*) AS n, MAX(received_at) AS latest FROM inbox_messages GROUP BY kind"
        ).fetchall()
        last30 = con.execute(
            "SELECT COUNT(*) FROM inbox_messages WHERE kind = 'buyer' AND received_at >= ?",
            ((datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),),
        ).fetchone()[0]
    by_kind = {r["kind"]: r["n"] for r in rows}
    return {
        "enabled": bool(connected_mailboxes()),
        "by_kind": by_kind,
        "total": sum(by_kind.values()),
        "buyers_last_30_days": last30,
        "latest": max((r["latest"] for r in rows if r["latest"]), default=None),
    }
