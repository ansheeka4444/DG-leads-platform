"""
Per-lead outreach drafts and email sending (banner + category template).
"""

import os
import re
from datetime import datetime, timezone

from . import emailer, lead_quality
from .audiences import AUDIENCES, audience_label
from .message_templates import (
    fill,
    get_template,
    is_template_key,
    lead_values,
    plain_text_footer,
    render_email_html,
    resolve_banner,
)
from .outreach import record_activity
from .personas import persona_for, persona_label
from .storage import get_connection, get_lead_by_id, init_storage


def banner_url(audience):
    path = resolve_banner(audience)
    version = int(path.stat().st_mtime)
    return f"/outreach/banner/{audience}?v={version}"


_FORM_RE = re.compile(r"contact form \(([^)]*)\):\s*(.+)", re.S | re.I)


def personalise_enquiry(lead, subject, body):
    """Buyers who wrote to us get an answer to what they asked, not a cold intro."""
    match = _FORM_RE.search(lead.get("notes") or "")
    if lead.get("source_name") != lead_quality.INBOUND_FORM or not match:
        return subject, body
    if lead_quality.classify_enquiry(lead["notes"]) in ("shopper", "seller"):
        return subject, body
    when, wrote = match.group(1).strip(), " ".join(match.group(2).split())
    if len(wrote) > 180:
        wrote = wrote[:180].rsplit(" ", 1)[0] + "..."
    greeting, _, rest = body.partition("\n\n")
    opening = (f'You wrote to us through our website on {when}:\n"{wrote}"\n\n'
               "We would like to help with this. Please reply with three details and we will send you the price:\n"
               "- Product and pack size\n- Quantity (per order or per month)\n- Delivery city\n\n")
    rest = re.sub(r"^Greetings from Dhampur Green!\s*", "", rest)
    return f"Your enquiry to Dhampur Green ({when})", f"{greeting}\n\n{opening}{rest}"


def template_key_for(lead, audience=None):
    """Chosen template, else the lead's consumer persona (Communication Kit),
    else its business type (OUTREACH_PERSONAS=0 switches personas off)."""
    if is_template_key(audience):
        return audience
    # Big buyers and factories are pitched as businesses (bulk supply, consistent
    # lots, specs, trade pricing): a consumer persona does not speak to a purchase team.
    if (lead.get("big_buyer") or lead.get("audience") == "manufacturers") and is_template_key(lead.get("audience")):
        return lead["audience"]
    if os.getenv("OUTREACH_PERSONAS", "1").strip() != "0":
        return persona_for(lead)
    return lead.get("audience")


# One-word reply offer: replying is the easiest step a buyer can take.
CTA = "Just reply PRICE for our trade price list, or SAMPLE and we will send you a sample pack."
CTA_WHATSAPP = "Reply PRICE for our trade price list or SAMPLE for a sample pack."
_SIGN_OFF_MARKERS = ("Together, We Grow.", "Warm regards,", "Best regards,", "Regards,")


def with_cta(body, line=CTA):
    """Put the one-word reply offer above the sign-off (once)."""
    if "reply price" in (body or "").lower():
        return body
    for marker in _SIGN_OFF_MARKERS:
        at = body.find(marker)
        if at > 0:
            head = body[:at].rstrip()
            before, _, last = head.rpartition("\n\n")
            if before and re.search(r"reply to this (email|mail)|samples?\?", last, re.I):
                head = before  # the template's own "Reply to this email / samples?" ask: replaced, not doubled
            return f"{head}\n\n{line}\n\n{body[at:]}"
    return f"{body.rstrip()}\n\n{line}"


def split_sign_off(body):
    """-> (greeting line, sign-off block) of an outreach email."""
    greeting = body.split("\n\n", 1)[0]
    for marker in _SIGN_OFF_MARKERS:
        at = body.find(marker)
        if at > 0:
            return greeting, body[at:]
    return greeting, ""


def draft_for_lead(lead, audience=None, sender_name=None):
    """Template for the lead's persona (or business type), filled with its details."""
    template = get_template(template_key_for(lead, audience))
    values = lead_values(lead, sender_name)
    email_to = lead_quality.best_email(lead, lead_quality.load_context())[0]
    subject, email_body = personalise_enquiry(
        lead, fill(template["email_subject"], values), fill(template["email_body"], values))
    return {
        "lead_id": lead["id"],
        "audience": template["audience"],
        "audience_label": template["label"],
        "email_to": email_to if emailer.is_valid_email(email_to) else "",
        "email_subject": subject,
        "email_body": with_cta(email_body),
        "whatsapp_body": with_cta(fill(template["whatsapp_body"], values), CTA_WHATSAPP),
        "whatsapp_number": lead.get("whatsapp_number") or "",
        "banner_url": banner_url(template["audience"]),
        "persona": persona_for(lead),
        "persona_label": persona_label(persona_for(lead)),
    }


def preview_html(audience, body):
    return render_email_html(body, banner_url(audience))


def log_message(lead_id, channel, audience, recipient, subject, body, status,
                error=None, provider_id=None, created_by=None, campaign_id=None, sender=None):
    init_storage()
    if sender is None and channel == "EMAIL":
        sender = emailer.DEFAULT_ACCOUNT
    with get_connection() as con:
        con.execute(
            "INSERT INTO outreach_messages (lead_id, channel, audience, recipient, subject, body, status, "
            "error, provider_id, created_by, created_at, campaign_id, sender) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (lead_id, channel, audience, recipient, subject, body, status, error, provider_id, created_by,
             datetime.now(timezone.utc).isoformat(), campaign_id, sender),
        )
        con.commit()
    if status == "SENT" and channel == "EMAIL":
        clear_resent_failures(lead_id)


def clear_resent_failures(lead_id=None):
    """Drop FAILED email entries whose lead + address was later emailed
    successfully (a dropped connection, retried later): the lead got its email,
    so the failure is only noise. Campaign failure counts are recounted.
    -> how many entries were removed."""
    init_storage()
    where = "f.channel = 'EMAIL' AND f.status = 'FAILED' AND EXISTS (SELECT 1 FROM outreach_messages s " \
            "WHERE s.lead_id = f.lead_id AND s.channel = 'EMAIL' AND s.status = 'SENT' " \
            "AND LOWER(s.recipient) = LOWER(f.recipient))"
    params = ()
    if lead_id is not None:
        where += " AND f.lead_id = ?"
        params = (lead_id,)
    with get_connection() as con:
        rows = con.execute(f"SELECT f.id, f.campaign_id FROM outreach_messages f WHERE {where}", params).fetchall()
        if not rows:
            return 0
        con.executemany("DELETE FROM outreach_messages WHERE id = ?", [(r["id"],) for r in rows])
        for campaign_id in {r["campaign_id"] for r in rows if r["campaign_id"]}:
            left = con.execute("SELECT COUNT(*) FROM outreach_messages WHERE campaign_id = ? AND channel = 'EMAIL' "
                               "AND status = 'FAILED'", (campaign_id,)).fetchone()[0]
            con.execute(
                "UPDATE email_campaigns SET failed = ?, status = CASE WHEN status = 'FAILED' AND ? = 0 "
                "THEN 'COMPLETED' ELSE status END WHERE id = ? AND UPPER(channel) = 'EMAIL'",
                (left, left, campaign_id))
        con.commit()
    return len(rows)


def build_lead_email(to, subject, body, audience):
    """MIME email with the business-type banner embedded inline."""
    banner_path = resolve_banner(audience)
    html_template = render_email_html(body, "{banner_src}", title=subject)
    return emailer.build_message(
        to, subject.strip(), body.strip() + plain_text_footer(), html_template, banner_path.read_bytes()
    )


def mark_shared_address(lead_id, address, subject, created_by=None):
    """Chain branches often share one email (e.g. customercare@spencers.in).
    One delivered email reaches all of them, so every other not-yet-approached
    lead with this address moves to Approached too. Returns how many."""
    address = (address or "").strip().lower()
    if not address:
        return 0
    init_storage()
    with get_connection() as con:
        rows = con.execute(
            """
            SELECT l.id FROM contact_recovery l LEFT JOIN lead_outreach o ON o.lead_id = l.id
            WHERE l.id <> ? AND COALESCE(o.status, 'TO_APPROACH') = 'TO_APPROACH'
              AND (LOWER(TRIM(COALESCE(l.email, ''))) = ? OR LOWER(TRIM(COALESCE(o.contact_email, ''))) = ?)
            """,
            (lead_id, address, address),
        ).fetchall()
        lead = con.execute("SELECT business_name FROM contact_recovery WHERE id = ?", (lead_id,)).fetchone()
    name = lead["business_name"] if lead else "another branch"
    for row in rows:
        record_activity(
            row["id"], "APPROACH", channel="EMAIL",
            notes=f"Reached through the shared address {address} (email '{subject}' sent for {name})",
            created_by=created_by,
        )
    return len(rows)


def record_email_outcome(lead_id, to, subject, audience, status, created_by=None, campaign_id=None):
    """A delivered email is a real approach: move the lead to Approached."""
    source = f"campaign #{campaign_id}" if campaign_id else f"{audience_label(audience, short=True)} template"
    if status == "SENT":
        result = record_activity(
            lead_id, "APPROACH", channel="EMAIL",
            notes=f"Email sent to {to}: {subject} ({source}, {audience_label(audience, short=True)} pitch + banner)",
            created_by=created_by,
        )
        mark_shared_address(lead_id, to, subject, created_by)
        return result
    return record_activity(
        lead_id, "NOTE",
        notes=f"Test email generated for {to} (not delivered): {subject}",
        created_by=created_by,
    )


def send_lead_email(lead_id, to, subject, body, audience=None, created_by=None, sender=None):
    lead = get_lead_by_id(lead_id)
    if lead is None:
        raise LookupError("Lead not found")
    to = (to or "").strip()
    if not emailer.is_valid_email(to):
        raise ValueError("Enter a valid recipient email address")
    if not (subject or "").strip() or not (body or "").strip():
        raise ValueError("Subject and message are required")

    from .email_quality import check_many

    sendable, reason = check_many([to])[to]
    if not sendable:
        raise ValueError(f"Not sent: {to} looks undeliverable ({reason}). Find another email for this lead.")
    to = sendable  # typo-fixed (e.g. gamil.com -> gmail.com)
    key = template_key_for(lead, audience)
    message = build_lead_email(to, subject, body, key)

    sender = emailer.account_key(sender)
    try:
        result = emailer.deliver(message, lead_id=lead_id, account=sender)
    except Exception as exc:
        log_message(lead_id, "EMAIL", key, to, subject, body, "FAILED", error=str(exc)[:500], created_by=created_by,
                    sender=sender)
        raise

    log_message(lead_id, "EMAIL", key, to, subject, body, result["status"], provider_id=result.get("provider_id"),
                created_by=created_by, sender=sender)
    outreach = record_email_outcome(lead_id, to, subject, key, result["status"], created_by=created_by)
    return {**result, **outreach}


def message_history(lead_id, limit=20):
    init_storage()
    with get_connection() as con:
        rows = con.execute(
            "SELECT id, channel, audience, recipient, subject, status, error, created_by, created_at "
            "FROM outreach_messages WHERE lead_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
            (int(lead_id), int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]
