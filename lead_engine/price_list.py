"""
Send the price list to a buyer who replied, in the same email thread.

The PDF (assets/price_list/Dhampur_Green_Price_List.pdf) is built from the
products and prices on dhampurgreen.com (Shopify's public products.json); the
prices in it are the website's retail prices, and the email asks for products,
monthly quantity and delivery city so the team can send a trade quotation.

The reply goes from the mailbox that emailed the lead, as "Re: <our subject>"
under their reply (In-Reply-To / References), so it reads as an answer, not a
new campaign. A lead gets the price list once (``force`` to send again) and
never after "not interested".

PRICE_LIST_AUTO=1 in .env sends it by itself to every reply that asks for
price / rates / quotation / sample (reply_intent marks them Interested).
"""

import os
import re
import sqlite3

from . import emailer
from .config import PROJECT_ROOT
from .outreach import record_activity
from .storage import get_connection, get_lead_by_id, init_storage

PDF = PROJECT_ROOT / "assets" / "price_list" / "Dhampur_Green_Price_List.pdf"
TEMPLATE_KEY = "price_list"
ASKS_FOR_PRICE = re.compile(r"\b(price|prices|pricing|rates?|quotation|quote|samples?|catalog(ue)?|moq|cost)\b", re.I)

BODY = """{greeting}

Thank you for your reply. Please find our price list attached: these are our prices on dhampurgreen.com.

For {name} we offer trade prices on bulk packs. To send you a quotation and a sample pack, could you share:
- the products you are interested in (jaggery, jaggery powder, desi khand, brown sugar, syrups ...)
- your monthly quantity
- your delivery city

Prefer WhatsApp? Message us on {phone} and we will reply there.

Warm regards,
Team Dhampur Green
Dhampur Green · Unrefined since 1933
Call / WhatsApp {phone} · {phone_2} · care@dhampurgreen.com"""


def auto_enabled():
    return os.getenv("PRICE_LIST_AUTO", "0").strip() == "1"


def thread(lead_id):
    """Where to answer: our last delivered email to the lead and their last reply."""
    with get_connection() as con:
        ours = con.execute(
            "SELECT recipient, subject, provider_id, COALESCE(sender, 'care') AS sender FROM outreach_messages "
            "WHERE lead_id = ? AND channel = 'EMAIL' AND status IN ('SENT', 'DELIVERED', 'READ') "
            "AND COALESCE(audience, '') <> ? ORDER BY created_at DESC, id DESC LIMIT 1",
            (int(lead_id), TEMPLATE_KEY)).fetchone()
        try:
            theirs = con.execute(
                "SELECT message_id FROM reply_events WHERE lead_id = ? AND kind = 'reply' "
                "ORDER BY created_at DESC LIMIT 1", (int(lead_id),)).fetchone()
        except sqlite3.OperationalError:
            theirs = None  # the reply tracker has not run yet
    if not ours:
        return None
    return {"to": ours["recipient"], "subject": ours["subject"] or "Dhampur Green price list",
            "our_id": ours["provider_id"], "reply_id": theirs["message_id"] if theirs else None,
            "mailbox": ours["sender"]}


def already_sent(lead_id):
    with get_connection() as con:
        return con.execute("SELECT 1 FROM outreach_messages WHERE lead_id = ? AND audience = ? AND status = 'SENT'",
                           (int(lead_id), TEMPLATE_KEY)).fetchone() is not None


def build(lead, where):
    """The reply email with the PDF attached."""
    name = lead.get("business_name") or "your business"
    person = (lead.get("contact_person") or "").strip()
    greeting = f"Dear {person}," if person else f"Dear {name} Team,"
    body = BODY.format(greeting=greeting, name=name, phone=os.getenv("OUTREACH_PHONE_1", "+91 96508 94449"),
                       phone_2=os.getenv("OUTREACH_PHONE_2", "+91 98183 62962"))
    references = " ".join(i for i in (where["our_id"], where["reply_id"]) if i and i.startswith("<"))
    message = emailer.build_reply_message(where["to"], where["subject"], body,
                                          (where["reply_id"] if (where["reply_id"] or "").startswith("<") else where["our_id"]))
    if references:
        del message["References"]
        message["References"] = references
    message.add_attachment(PDF.read_bytes(), maintype="application", subtype="pdf",
                           filename="Dhampur_Green_Price_List.pdf")
    return message, body


def send(lead_id, created_by=None, force=False):
    """Send the price list to one lead -> {status, message}."""
    from .messaging import log_message

    init_storage()
    lead = get_lead_by_id(lead_id)
    if lead is None:
        raise LookupError("Lead not found")
    if not PDF.exists():
        raise ValueError("The price list PDF is missing (assets/price_list)")
    if lead.get("outreach_outcome") == "NOT_INTERESTED":
        raise ValueError("This lead said it is not interested")
    if not force and already_sent(lead_id):
        raise ValueError("The price list was already sent to this lead")
    where = thread(lead_id)
    if not where:
        raise ValueError("No email was sent to this lead yet, so there is no thread to answer")
    message, body = build(lead, where)
    try:
        result = emailer.deliver(message, lead_id=lead_id, account=where["mailbox"])
    except Exception as exc:
        log_message(lead_id, "EMAIL", TEMPLATE_KEY, where["to"], message["Subject"], body, "FAILED",
                    error=str(exc)[:500], created_by=created_by, sender=where["mailbox"])
        raise
    log_message(lead_id, "EMAIL", TEMPLATE_KEY, where["to"], message["Subject"], body, result["status"],
                provider_id=result.get("provider_id"), created_by=created_by, sender=where["mailbox"])
    if result["status"] == "SENT":
        record_activity(lead_id, "NOTE", channel="EMAIL", created_by=created_by,
                        notes=f"Price list sent to {where['to']} in the email thread - waiting for products / quantity")
    return {"status": result["status"], "to": where["to"], "mailbox": where["mailbox"],
            "message": f"Price list sent to {where['to']}" if result["status"] == "SENT"
            else f"Test mode: price list saved, not delivered ({where['to']})"}


def auto_send(lead_id, words):
    """Called for a reply read as Interested: send when it asks for price / sample."""
    if not auto_enabled() or not ASKS_FOR_PRICE.search(words or "") or already_sent(lead_id):
        return None
    try:
        return send(lead_id, created_by="Auto: price list")
    except Exception:
        return None
