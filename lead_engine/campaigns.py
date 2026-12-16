"""
Bulk outreach campaigns ("Email all" / "WhatsApp all").

One click messages every lead that matches the dashboard filters. Each lead
gets the content of its own business type with the banner:

- email:    the business-type email template, banner embedded inline, sent
            through the connected Gmail account (EMAIL_MODE=smtp).
- whatsapp: the Meta-approved image template sent through the WhatsApp
            Business Cloud API (WHATSAPP_MODE=real) with the business-type
            banner as its header - only to leads with recorded opt-in, as
            WhatsApp's Business Messaging Policy requires.

Delivered messages move the lead to Approached; test modes deliver nothing.

Safety: a pause between messages, a rolling 24-hour limit per channel
(EMAIL_DAILY_LIMIT / WHATSAPP_DAILY_LIMIT), one campaign at a time, one
message per address, never to leads marked Not interested / Order placed,
optional skip of leads already contacted on the channel, and a stop after 5
failures in a row.
"""

import json
import math
import os
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import email_cleanup, emailer, lead_quality, quickreply, whatsapp
from .email_quality import check_many
from .audiences import audience_label
from .message_templates import get_template, resolve_banner
from .messaging import build_lead_email, draft_for_lead, log_message, record_email_outcome, split_sign_off
from .outreach import record_activity
from .storage import INBOUND_SOURCES, count_leads, get_connection, get_lead_by_id, get_leads, init_storage


CHANNELS = ("email", "whatsapp")
CLOSED_OUTCOMES = {"NOT_INTERESTED", "CONVERTED"}
ACTIVE = ("QUEUED", "RUNNING", "CANCELLING")
MAX_CONSECUTIVE_FAILURES = 5
FILTER_KEYS = {
    "segment", "state", "city_name", "category", "search", "min_buyer_fit", "tier",
    "has_contact", "stage", "outcome", "reachable", "audience", "origin", "ingredient_user", "big", "source", "mailbox",
    "quality", "persona", "next_step",
}
BOOL_KEYS = {"reachable", "has_contact", "ingredient_user", "big"}
INT_KEYS = {"min_buyer_fit"}

# Skip reasons per channel, in display order.
SKIP_KEYS = {
    "email": ("no_email", "invalid_email", "not_relevant", "wrong_desk", "low_quality", "unverified", "bounced", "closed", "already_emailed", "duplicate_email",
              "over_daily_limit"),
    "whatsapp": ("no_whatsapp", "not_relevant", "no_consent", "closed", "already_messaged", "duplicate_number",
                 "over_daily_limit"),
}


def _env_number(name, default, cast=float, minimum=0):
    try:
        return max(minimum, cast(os.getenv(name, str(default))))
    except ValueError:
        return default


def send_interval(channel="email"):
    if channel == "whatsapp":
        return _env_number("WHATSAPP_SEND_INTERVAL_SECONDS", 1.0)
    return _env_number("EMAIL_SEND_INTERVAL_SECONDS", 3.0)


def daily_limit(channel="email"):
    if channel == "whatsapp":
        return _env_number("WHATSAPP_DAILY_LIMIT", 250, int, 1)
    return _env_number("EMAIL_DAILY_LIMIT", 450, int, 1)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _sleep(seconds):
    time.sleep(seconds)


def _launch(target):
    threading.Thread(target=target, name="outreach-campaign", daemon=True).start()


def _channel(value):
    channel = str(value or "email").lower()
    if channel not in CHANNELS:
        raise ValueError(f"Unknown channel: {value}")
    return channel


# ----------------------------------------------------------- recipients

def normalize_filters(raw):
    """Dashboard filter values (strings) -> get_leads keyword arguments."""
    filters = {}
    for key, value in (raw or {}).items():
        if key not in FILTER_KEYS or value in (None, ""):
            continue
        if key in BOOL_KEYS:
            filters[key] = value is True or str(value).lower() == "true"
        elif key in INT_KEYS:
            filters[key] = int(value)
        else:
            filters[key] = str(value).strip()
    return filters


def _matching_leads(filters, channel="email"):
    # Only leads with an address for this channel (34k -> a few hundred rows).
    extra = {"has_email": True} if channel == "email" else {"has_whatsapp": True}
    leads, offset = [], 0
    while True:
        page = get_leads(limit=500, offset=offset, sort="priority", **filters, **extra)
        leads.extend(page)
        if len(page) < 500:
            return leads
        offset += 500


FOLLOW_UP_AFTER_DAYS = 3   # second email once the first got no reply for this long
MAX_EMAILS_PER_ADDRESS = 2  # first email + one follow-up, never more ("each": one per mailbox + one follow-up)


def _already_contacted(channel):
    """Lead ids and addresses that already received a delivered message on this channel."""
    with get_connection() as con:
        rows = con.execute(
            "SELECT DISTINCT lead_id, LOWER(recipient) AS recipient FROM outreach_messages "
            "WHERE channel = ? AND status IN ('SENT', 'DELIVERED', 'READ')",
            (channel.upper(),),
        ).fetchall()
    return {row["lead_id"] for row in rows}, {row["recipient"] for row in rows if row["recipient"]}


def _address_history(channel, mailbox=None):
    """address -> (emails delivered, last delivered at, first mailbox);
    only what ``mailbox`` sent when it is given."""
    sql = ("SELECT LOWER(recipient) AS recipient, COUNT(*) AS n, MAX(created_at) AS last, "
           "MIN(COALESCE(sender, 'care')) AS sender FROM outreach_messages "
           "WHERE channel = ? AND status IN ('SENT', 'DELIVERED', 'READ') AND COALESCE(recipient, '') <> ''")
    params = [channel.upper()]
    if mailbox:
        sql += " AND COALESCE(sender, 'care') = ?"
        params.append(mailbox)
    with get_connection() as con:
        rows = con.execute(sql + " GROUP BY LOWER(recipient)", params).fetchall()
    return {r["recipient"]: (r["n"], r["last"], r["sender"]) for r in rows}


def _first_email(address, mailbox=None):
    """The first delivered email to ``address`` (this mailbox's first, if it sent one):
    the thread a follow-up belongs to -> {subject, provider_id} or None."""
    with get_connection() as con:
        for sql, params in (
            ("AND COALESCE(sender, 'care') = ?", (address.lower(), mailbox)),
            ("", (address.lower(),)),
        ):
            if mailbox is None and sql:
                continue
            row = con.execute(
                "SELECT subject, provider_id FROM outreach_messages WHERE channel = 'EMAIL' "
                "AND status IN ('SENT', 'DELIVERED', 'READ') AND LOWER(recipient) = ? "
                f"{sql} ORDER BY created_at LIMIT 1", params).fetchone()
            if row:
                return {"subject": row["subject"], "provider_id": row["provider_id"]}
    return None


def _bounced_addresses():
    """Addresses the reply tracker saw bounce (never email them again)."""
    import re as _re

    with get_connection() as con:
        notes = con.execute("SELECT notes FROM lead_activities WHERE notes LIKE 'Email bounced:%'").fetchall()
    out = set()
    for row in notes:
        match = _re.search(r"Email bounced:\s*(\S+@\S+)", row["notes"] or "")
        if match:
            out.add(match.group(1).lower().rstrip(".,"))
    return out


def _follow_up_due(history, address, replied, max_emails=MAX_EMAILS_PER_ADDRESS):
    """First email delivered long enough ago, no reply, and only one sent so far."""
    if replied or address not in history:
        return False
    count, last = history[address][:2]
    if count >= max_emails or not last:
        return False
    try:
        sent = datetime.fromisoformat(last)
    except ValueError:
        return False
    if sent.tzinfo is None:
        sent = sent.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - sent >= timedelta(days=FOLLOW_UP_AFTER_DAYS)


def sent_last_24h(channel="email", sender=None):
    """Delivered in the last 24 h (per mailbox when ``sender`` is given)."""
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    init_storage()
    sql = "SELECT COUNT(*) FROM outreach_messages WHERE channel = ? AND status IN ('SENT', 'DELIVERED', 'READ') AND created_at >= ?"
    params = [channel.upper(), since]
    if sender:
        sql += " AND COALESCE(sender, 'care') = ?"
        params.append(sender)
    with get_connection() as con:
        return con.execute(sql, params).fetchone()[0]


def messaged_recently(lead_id, phone, hours=24):
    """A WhatsApp template already went to this lead or number (double clicks)."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    tail = "".join(ch for ch in str(phone or "") if ch.isdigit())[-10:]
    with get_connection() as con:
        return con.execute(
            "SELECT 1 FROM outreach_messages WHERE channel = 'WHATSAPP' AND status IN ('SENT', 'DELIVERED', 'READ') "
            "AND created_at >= ? AND (lead_id = ? OR (? <> '' AND substr(recipient, -10) = ?)) LIMIT 1",
            (since, int(lead_id), tail, tail)).fetchone() is not None


SENDER_ALL = "all"    # split: every lead gets one email, from one of the mailboxes
SENDER_EACH = "each"  # no split: every lead gets one email from every mailbox


def works_individually(channel, sender):
    """Every mailbox decides on its own: a lead emailed from horeca can still
    be emailed from care. Only "Split" shares one email per lead."""
    return channel == "email" and bool(sender) and sender != SENDER_ALL


def _sent_pairs():
    """(lead id or address, mailbox) pairs that already had a delivered email."""
    with get_connection() as con:
        rows = con.execute(
            "SELECT DISTINCT lead_id, LOWER(recipient) AS recipient, COALESCE(sender, 'care') AS sender "
            "FROM outreach_messages WHERE channel = 'EMAIL' AND status = 'SENT'"
        ).fetchall()
    pairs = set()
    for row in rows:
        pairs.add((row["lead_id"], row["sender"]))
        if row["recipient"]:
            pairs.add((row["recipient"], row["sender"]))
    return pairs


def pending_mailboxes(lead_id, address, accounts, pairs):
    """Mailboxes that have not emailed this lead / address yet."""
    return [a for a in accounts if (lead_id, a) not in pairs and (address.lower(), a) not in pairs]


def assign_each(eligible, accounts, capacity):
    """Every lead from every pending mailbox, one mailbox after the other, so
    one inbox never gets the copies back to back on a long list."""
    chosen, over = [], 0
    for account in accounts:
        items = [item for item in eligible if account in item["mailboxes"]]
        room = capacity.get(account, 0)
        chosen += [{**item, "sender": account} for item in items[:room]]
        over += max(0, len(items) - room)
    return chosen, over


def email_senders(sender):
    """Mailboxes a campaign may use: one account, or every connected one."""
    ready = [a["account"] for a in emailer.accounts_status() if a["ready"]]
    if sender == SENDER_ALL:
        return ready or [emailer.DEFAULT_ACCOUNT]
    if sender == SENDER_EACH:  # the same address in two slots counts once
        by_address = {}
        for account in ready:
            by_address.setdefault(emailer.email_settings(account)["from_email"].lower(), account)
        return list(by_address.values()) or [emailer.DEFAULT_ACCOUNT]
    chosen = emailer.account_key(sender)
    # Slot 1 disconnected / replaced later: fall back to a connected mailbox.
    if chosen == emailer.DEFAULT_ACCOUNT and chosen not in ready and ready:
        return [ready[0]]
    return [chosen]


def mailbox_capacity(accounts, live):
    """account -> emails it may still send today."""
    if not live:
        return {a: 10 ** 9 for a in accounts}
    return {a: max(0, daily_limit("email") - sent_last_24h("email", a)) for a in accounts}


def assign_senders(eligible, accounts, capacity, history):
    """Follow-ups stay with the mailbox that sent the first email (same thread);
    everything else goes to the mailbox with the most room left."""
    left = dict(capacity)
    chosen, over = [], 0
    for item in eligible:
        first = history.get(item["address"].lower(), (0, None, None))[2] if item.get("follow_up") else None
        pick = first if first in left and left[first] > 0 else None
        if pick is None:
            pick = max(accounts, key=lambda a: left.get(a, 0))
            if left.get(pick, 0) <= 0:
                over += 1
                continue
        left[pick] -= 1
        chosen.append({**item, "sender": pick})
    return chosen, over


def _provider_status(channel, sender=emailer.DEFAULT_ACCOUNT):
    if channel == "email" and sender in (SENDER_ALL, SENDER_EACH):
        use = email_senders(sender)
        accounts = [a for a in emailer.accounts_status() if a["ready"] and a["account"] in use]
        if not accounts:
            return emailer.email_status(emailer.DEFAULT_ACCOUNT)
        how = "Split across" if sender == SENDER_ALL else "Every lead from each of"
        st = emailer.email_status(accounts[0]["account"])
        return {**st, "from": ", ".join(a["address"] for a in accounts),
                "message": f"{how} {len(accounts)} mailboxes: " + ", ".join(a["address"] for a in accounts)}
    if channel == "whatsapp":
        status = whatsapp.get_provider_status()
        sender = "Dhampur Green WhatsApp (QuickReply)" if status["mode"] == "quickreply" else "WhatsApp Business"
        return {"mode": status["mode"], "ready": status["ready"], "message": status["message"], "from": sender}
    return emailer.email_status(sender)


def _is_live(mode):
    return mode in ("smtp", "real", "quickreply")


def _not_a_buyer(lead):
    """Scored 0 by the buyer-fit model as a non-food business (inbound
    enquiries always stay eligible)."""
    if lead.get("source_name") in INBOUND_SOURCES:
        return False
    return (lead.get("buyer_fit_score") or 0) <= 0 and any(
        "unrelated" in reason for reason in lead.get("buyer_fit_reasons") or []
    )


def contactable_enquiry(lead):
    """False for website shoppers / complaints and people selling to us."""
    if lead.get("source_name") != lead_quality.INBOUND_FORM or "contact form" not in (lead.get("notes") or "").lower():
        return True
    return lead_quality.classify_enquiry(lead["notes"]) not in ("shopper", "seller")


def permission_candidates(raw_filters):
    """Leads in the list that contacted us or are our customers and have no
    WhatsApp permission recorded yet. Businesses found on a map never agreed to
    anything, so they are not offered."""
    return [
        lead for lead in _matching_leads(normalize_filters(raw_filters), "whatsapp")
        if (lead.get("source_name") in INBOUND_SOURCES or lead.get("source_name") == "Shopify customers list")
        and lead.get("consent_status") not in ("OPTED_IN", "OPTED_OUT")
        and lead.get("outreach_outcome") not in CLOSED_OUTCOMES and lead.get("whatsapp_number")
        and contactable_enquiry(lead)
    ]


def _recipient(lead, address, channel, **extra):
    from .messaging import template_key_for

    return {
        "lead_id": lead["id"],
        "address": address,
        "email": address if channel == "email" else "",
        # Email: the persona template + banner the lead will get.
        "audience": template_key_for(lead) if channel == "email" else lead["audience"],
        "business_name": lead.get("business_name") or "",
        "city": lead.get("city_name") or "",
        **extra,
    }


def plan(raw_filters, skip_already_sent=True, channel="email", sender=emailer.DEFAULT_ACCOUNT, best_only=False):
    """Who would receive the campaign, who is skipped and why."""
    channel = _channel(channel)
    init_storage()
    filters = normalize_filters(raw_filters)
    leads = _matching_leads(filters, channel)
    matching = count_leads(**filters)
    sent_ids, sent_addresses = _already_contacted(channel) if skip_already_sent else (set(), set())
    each = channel == "email" and sender == SENDER_EACH
    single = works_individually(channel, sender) and not each
    accounts = email_senders(sender) if channel == "email" else []
    # One mailbox: only its own emails count (first email + its own follow-up).
    history = _address_history(channel, accounts[0] if single else None) if channel == "email" else {}
    bounced = _bounced_addresses() if channel == "email" else set()
    pairs = _sent_pairs() if (each or single) and skip_already_sent else set()
    keys = SKIP_KEYS[channel]
    no_address, already, duplicate = keys[0], keys[-3], keys[-2]

    skipped = Counter()
    skipped[no_address] += max(0, matching - len(leads))
    eligible, seen = [], set()
    # Email quality: typo fixes, junk addresses and dead domains (one DNS check per domain).
    ctx = lead_quality.load_context() if channel == "email" else None
    emails = {l["id"]: lead_quality.best_email(l, ctx)[0] for l in leads} if ctx else {}
    quality = check_many([a for a in emails.values() if a], check_web=True) if channel == "email" else {}
    reply_score = {}
    for lead in leads:
        address = emails[lead["id"]] if channel == "email" else (lead.get("whatsapp_number") or "")
        chance = lead_quality.assess(lead, ctx, email_only=True) if channel == "email" else None
        if address and channel == "email":
            address = quality.get(address, (address, ""))[0]
            if not address:
                skipped["invalid_email"] += 1
                continue
        if not address:
            skipped[no_address] += 1
        elif _not_a_buyer(lead):
            # Unrelated businesses (plywood, auto parts, clinics, ...) waste
            # the daily sending limit and hurt sender reputation.
            skipped["not_relevant"] += 1
        elif chance and chance["stop"] in (*lead_quality.BLOCKED_DESKS, "shopper", "seller"):
            # A ticket desk, directory, shopper or seller: nobody there buys.
            skipped["wrong_desk"] += 1
        elif chance and best_only and chance["grade"] not in lead_quality.BEST_GRADES:
            skipped["low_quality"] += 1
        elif chance and address.lower() not in history and lead_quality.unverified(lead, address, chance["desk"]):
            skipped["unverified"] += 1
        elif channel == "email" and address.lower() in bounced:
            skipped["bounced"] += 1
        elif channel == "whatsapp" and not contactable_enquiry(lead):
            skipped["not_relevant"] += 1
        elif channel == "whatsapp" and lead.get("consent_status") != "OPTED_IN":
            skipped["no_consent"] += 1
        elif lead.get("outreach_outcome") in CLOSED_OUTCOMES:
            skipped["closed"] += 1
        elif each or single:
            contacted = lead["id"] in sent_ids or address.lower() in sent_addresses
            replied = lead.get("outreach_status") == "REVERTED"
            mailboxes = pending_mailboxes(lead["id"], address, accounts, pairs)
            follow_up = not mailboxes and _follow_up_due(
                history, address.lower(), replied,
                max_emails=len(accounts) + 1 if each else MAX_EMAILS_PER_ADDRESS)
            if follow_up:  # one follow-up only, not one per mailbox
                first = history[address.lower()][2]
                mailboxes = [first if first in accounts else accounts[0]]
            if address.lower() in seen:
                skipped[duplicate] += 1
            elif not mailboxes or (replied and contacted):
                skipped[already] += 1
            else:
                seen.add(address.lower())
                eligible.append(_recipient(lead, address, channel, follow_up=follow_up, mailboxes=mailboxes))
        elif (lead["id"] in sent_ids or address.lower() in sent_addresses) and not (
            channel == "email" and address.lower() not in seen
            and _follow_up_due(history, address.lower(), lead.get("outreach_status") == "REVERTED")
        ):
            skipped[already] += 1
        elif address.lower() in seen:
            skipped[duplicate] += 1
        else:
            seen.add(address.lower())
            eligible.append(_recipient(lead, address, channel, follow_up=address.lower() in sent_addresses))

        if chance:
            reply_score[lead["id"]] = chance["score"]

    if channel == "email":  # best reply chance first, so the daily limit goes to the best leads
        eligible.sort(key=lambda r: -reply_score.get(r["lead_id"], 0))

    status = _provider_status(channel, sender)
    live = _is_live(status["mode"])
    by_sender = []
    if channel == "email":
        capacity = mailbox_capacity(accounts, live)
        if each or single:
            recipients, over = assign_each(eligible, accounts, capacity)
        else:
            recipients, over = assign_senders(eligible, accounts, capacity, history)
        skipped["over_daily_limit"] = over
        limit = daily_limit(channel) * len(accounts)
        sent_today = sum(sent_last_24h(channel, a) for a in accounts)
        per = Counter(r["sender"] for r in recipients)
        by_sender = [
            {"account": a, "address": emailer.email_settings(a)["from_email"], "count": per.get(a, 0),
             "remaining_today": capacity[a] if live else None}
            for a in accounts
        ]
    else:
        limit, sent_today = daily_limit(channel), sent_last_24h(channel)
        remaining = max(0, limit - sent_today) if live else len(eligible)
        recipients = eligible[:remaining]
        skipped["over_daily_limit"] = len(eligible) - len(recipients)

    counts = Counter(r["audience"] for r in recipients)
    by_audience = [
        {
            "audience": key,
            "label": audience_label(key),
            "count": count,
            "subject": get_template(key)["email_subject"] if channel == "email" else "Approved WhatsApp template",
        }
        for key, count in counts.most_common()
    ]
    interval = send_interval(channel) if live else 0
    return {
        "channel": channel,
        "mode": status["mode"],
        "live": live,
        "ready": status["ready"],
        "status_message": status["message"],
        "from": status["from"],
        "matching": matching,
        "recipients": recipients,
        "will_send": len(recipients),
        "will_reach": len({r["lead_id"] for r in recipients}),  # leads; "each" sends several emails per lead
        "follow_ups": sum(1 for r in recipients if r.get("follow_up")),
        "with_email_total": len(leads),
        "skipped": {key: skipped.get(key, 0) for key in keys},
        "daily": {"limit": limit, "sent_last_24h": sent_today, "remaining": max(0, limit - sent_today)},
        "interval_seconds": interval,
        "estimated_minutes": math.ceil(len(recipients) * interval / 60) if interval else 0,
        "by_audience": by_audience,
        "sender": sender if channel == "email" else None,
        "by_sender": by_sender,
        "permission_candidates": len(permission_candidates(raw_filters)) if channel == "whatsapp" else 0,
    }


def preview(raw_filters, skip_already_sent=True, channel="email", sender=emailer.DEFAULT_ACCOUNT, best_only=False):
    result = plan(raw_filters, skip_already_sent, channel, sender, best_only)
    result["sample"] = result.pop("recipients")[:8]
    return result


# ------------------------------------------------------------ campaigns

def _row(row):
    item = dict(row)
    item.pop("recipients", None)
    item["filters"] = json.loads(item.get("filters") or "{}")
    item["skip_already_emailed"] = bool(item.get("skip_already_emailed"))
    item["channel"] = (item.get("channel") or "EMAIL").lower()
    item["live"] = _is_live(item.get("mode"))
    return item


def get_campaign(campaign_id):
    init_storage()
    with get_connection() as con:
        row = con.execute("SELECT * FROM email_campaigns WHERE id = ?", (int(campaign_id),)).fetchone()
    return _row(row) if row else None


def list_campaigns(limit=10):
    init_storage()
    with get_connection() as con:
        rows = con.execute("SELECT * FROM email_campaigns ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    return [_row(r) for r in rows]


def _update(campaign_id, **fields):
    fields["updated_at"] = _now()
    assignments = ", ".join(f"{key} = ?" for key in fields)
    with get_connection() as con:
        con.execute(f"UPDATE email_campaigns SET {assignments} WHERE id = ?", (*fields.values(), campaign_id))
        con.commit()


def _status(campaign_id):
    with get_connection() as con:
        row = con.execute("SELECT status FROM email_campaigns WHERE id = ?", (campaign_id,)).fetchone()
    return row["status"] if row else None


def active_campaign():
    init_storage()
    with get_connection() as con:
        row = con.execute(
            f"SELECT * FROM email_campaigns WHERE status IN ({', '.join('?' for _ in ACTIVE)}) ORDER BY id DESC LIMIT 1",
            ACTIVE,
        ).fetchone()
    return _row(row) if row else None


class CampaignError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def create_campaign(raw_filters, skip_already_sent=True, created_by=None, name=None, channel="email",
                    sender=emailer.DEFAULT_ACCOUNT, best_only=False):
    channel = _channel(channel)
    if active_campaign():
        raise CampaignError("Another campaign is still running", 409)
    if channel == "email" and sender not in (SENDER_ALL, SENDER_EACH):
        sender = emailer.account_key(sender)
    planned = plan(raw_filters, skip_already_sent, channel, sender, best_only)
    if not planned["ready"]:
        raise CampaignError(planned["status_message"], 503)
    if not planned["recipients"]:
        if planned["skipped"]["over_daily_limit"]:
            reason = "the daily sending limit is used up"
        elif channel == "whatsapp":
            reason = "no matching lead has a WhatsApp number with recorded opt-in"
        else:
            reason = "no matching lead has a usable email"
            if planned["skipped"]["low_quality"]:
                reason += " with a good reply chance (turn off \"Best leads only\" to include the rest)"
        raise CampaignError(f"Nothing to send: {reason}", 422)

    noun = "emails" if channel == "email" else "WhatsApp messages"
    labels = ", ".join(a["label"] for a in planned["by_audience"][:3])
    now = _now()
    with get_connection() as con:
        cursor = con.execute(
            "INSERT INTO email_campaigns (name, filters, recipients, skip_already_emailed, mode, channel, status, total, "
            "created_by, created_at, updated_at, sender) VALUES (?, ?, ?, ?, ?, ?, 'QUEUED', ?, ?, ?, ?, ?)",
            (
                (name or "").strip() or f"{planned['will_send']} {noun} · {labels}",
                json.dumps(normalize_filters(raw_filters)),
                json.dumps(planned["recipients"]),
                int(bool(skip_already_sent)),
                planned["mode"],
                channel.upper(),
                planned["will_send"],
                (created_by or "").strip() or None,
                now,
                now,
                sender if channel == "email" else "whatsapp",
            ),
        )
        con.commit()
        campaign_id = cursor.lastrowid

    _launch(lambda: run_campaign(campaign_id))
    return get_campaign(campaign_id)


def cancel_campaign(campaign_id):
    campaign = get_campaign(campaign_id)
    if campaign and campaign["status"] in ("QUEUED", "RUNNING"):
        _update(campaign_id, status="CANCELLING")
    return get_campaign(campaign_id)


# --------------------------------------------------------------- senders

class _EmailSender:
    """One SMTP login per mailbox (care / horeca / horeca2), opened on first use."""

    channel = "email"

    def __init__(self, created_by):
        self.created_by = created_by
        self._mailers = {}
        self.live = emailer.email_settings()["mode"] == "smtp"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for mailer in self._mailers.values():
            mailer.__exit__(*exc)
        return False

    def _mailer(self, account):
        account = emailer.account_key(account)
        if account not in self._mailers:
            mailer = emailer.Mailer(account)
            mailer.__enter__()  # raises a clear message when this mailbox is not connected
            self._mailers[account] = mailer
        return self._mailers[account]

    def send(self, lead, address, campaign_id, follow_up=False, mailbox=None):
        mailbox = emailer.account_key(mailbox)
        draft = draft_for_lead(lead, sender_name=self.created_by)
        subject, body, audience = draft["email_subject"], draft["email_body"], draft["audience"]
        if follow_up:
            # A short note in the first email's thread ("Re: ..."), not a second pitch.
            first = _first_email(address, mailbox)
            if first:
                subject = first["subject"] or subject
            greeting, sign_off = split_sign_off(body)
            name = lead.get("business_name") or "your business"
            body = (f"{greeting}\n\nBringing my note below back to the top of your inbox. "
                    f"Shall we send our trade price list or a sample pack for {name}?\n\n"
                    f"A one-word reply is enough: PRICE or SAMPLE.\n\n{sign_off}").rstrip()
            message = emailer.build_reply_message(address, subject, body, first["provider_id"] if first else None)
            subject = message["Subject"]
        else:
            message = build_lead_email(address, subject, body, audience)
        try:
            result = self._mailer(mailbox).send(message, lead_id=lead["id"])
        except Exception as exc:
            log_message(lead["id"], "EMAIL", audience, address, subject, body, "FAILED",
                        error=str(exc)[:500], created_by=self.created_by, campaign_id=campaign_id, sender=mailbox)
            raise
        log_message(lead["id"], "EMAIL", audience, address, subject, body, result["status"],
                    provider_id=result.get("provider_id"), created_by=self.created_by, campaign_id=campaign_id,
                    sender=mailbox)
        if result["status"] == "SENT":
            record_email_outcome(lead["id"], address, subject, audience, "SENT",
                                 created_by=self.created_by, campaign_id=campaign_id)
        return result["status"]


class _WhatsAppSender:
    channel = "whatsapp"

    def __init__(self, created_by):
        self.created_by = created_by
        status = whatsapp.get_provider_status()
        self.mode = status["mode"]
        self.live = status["mode"] in ("real", "quickreply")
        self._ready, self._message = status["ready"], status["message"]
        self._media = {}  # audience -> uploaded banner media id

    def __enter__(self):
        if not self._ready:
            raise RuntimeError(self._message)
        return self

    def __exit__(self, *exc):
        return False

    def send(self, lead, address, campaign_id, follow_up=False, mailbox=None):
        from .messaging import template_key_for

        # The lead's persona banner (Communication Kit), like its email.
        audience = template_key_for(lead)
        label = f"WhatsApp image template ({audience_label(audience, short=True)} banner)"
        if self.mode == "quickreply":
            return self._send_quickreply(lead, address, campaign_id)
        try:
            if audience not in self._media:
                self._media[audience] = whatsapp.upload_media(resolve_banner(audience))["media_id"]
            result = whatsapp.send_image_template(address, self._media[audience])
        except Exception as exc:
            log_message(lead["id"], "WHATSAPP", audience, address, label, None, "FAILED",
                        error=str(exc)[:500], created_by=self.created_by, campaign_id=campaign_id)
            raise
        status = "SENT" if result["status"] == "SENT" else "MOCK"
        log_message(lead["id"], "WHATSAPP", audience, address, label, None, status,
                    provider_id=result.get("provider_message_id"), created_by=self.created_by, campaign_id=campaign_id)
        if status == "SENT":
            record_activity(
                lead["id"], "APPROACH", channel="WHATSAPP",
                notes=f"WhatsApp sent to +{address} (campaign #{campaign_id}, {audience_label(audience, short=True)} banner)",
                created_by=self.created_by,
            )
        return status

    def _send_quickreply(self, lead, address, campaign_id):
        """Approved template from the Dhampur Green number via QuickReply."""
        from .messaging import template_key_for

        audience = template_key_for(lead)
        label = "WhatsApp template via QuickReply"
        try:
            result = quickreply.send_template(lead, address)
        except Exception as exc:
            log_message(lead["id"], "WHATSAPP", audience, address, label, None, "FAILED",
                        error=str(exc)[:500], created_by=self.created_by, campaign_id=campaign_id)
            raise
        log_message(lead["id"], "WHATSAPP", audience, address, label, " | ".join(result["params"]), "SENT",
                    provider_id=result.get("id"), created_by=self.created_by, campaign_id=campaign_id)
        record_activity(lead["id"], "APPROACH", channel="WHATSAPP",
                        notes=f"WhatsApp template sent to {result['to']} via QuickReply (campaign #{campaign_id})",
                        created_by=self.created_by)
        return "SENT"


def run_campaign(campaign_id):
    """Send the campaign (runs in a background thread)."""
    with get_connection() as con:
        row = con.execute("SELECT * FROM email_campaigns WHERE id = ?", (campaign_id,)).fetchone()
    if row is None:
        return
    channel = (row["channel"] or "EMAIL").lower()
    recipients = json.loads(row["recipients"] or "[]")
    skip_already = bool(row["skip_already_emailed"])
    created_by = row["created_by"]
    each = channel == "email" and row["sender"] == SENDER_EACH
    single = works_individually(channel, row["sender"]) and not each
    _update(campaign_id, status="RUNNING", started_at=_now())

    sent = failed = skipped = consecutive = 0
    stop_reason = None
    blocked = {}         # "each": mailbox -> why it was given up
    emailed_now = set()  # addresses emailed earlier in this campaign
    bounced, round_of = set(), None
    sender = (_EmailSender if channel == "email" else _WhatsAppSender)(created_by)
    try:
        with sender:
            sent_ids, sent_addresses = _already_contacted(channel) if skip_already else (set(), set())
            single_box = email_senders(row["sender"])[0] if single else None
            history = _address_history(channel, single_box) if channel == "email" else {}
            pairs = _sent_pairs() if (each or single) and skip_already else set()
            max_emails = len(email_senders(SENDER_EACH)) + 1 if each else MAX_EMAILS_PER_ADDRESS
            for index, recipient in enumerate(recipients):
                if _status(campaign_id) == "CANCELLING":
                    stop_reason = "cancelled"
                    break
                mailbox = recipient.get("sender") if channel == "email" else None
                if mailbox in blocked:
                    skipped += 1
                    _update(campaign_id, skipped=skipped)
                    continue
                if each and mailbox != round_of:  # next mailbox: leave out what bounced meanwhile
                    bounced, round_of, consecutive = _bounced_addresses(), mailbox, 0
                if sender.live and sent_last_24h(channel, mailbox) >= daily_limit(channel):
                    if channel == "email" and mailbox:
                        skipped += 1  # this mailbox is full today; others may continue
                        _update(campaign_id, skipped=skipped)
                        continue
                    stop_reason = "limit"
                    break

                address = recipient.get("address") or recipient.get("email")
                lead = get_lead_by_id(recipient["lead_id"])
                follow_up = bool(recipient.get("follow_up"))
                already = recipient["lead_id"] in sent_ids or address.lower() in sent_addresses
                stop_lead = False
                if each:
                    contacted = already or address.lower() in emailed_now
                    stop_lead = address.lower() in bounced or (
                        contacted and lead is not None and lead.get("outreach_status") == "REVERTED")
                    already = not pending_mailboxes(recipient["lead_id"], address, [mailbox], pairs)
                elif single:  # only this mailbox's own emails count
                    already = not pending_mailboxes(recipient["lead_id"], address, [mailbox], pairs)
                over_cap = history.get(address.lower(), (0, None, None))[0] >= max_emails
                if (
                    lead is None
                    or stop_lead
                    or (channel == "email" and email_cleanup.is_blocked(address))  # bounced meanwhile
                    or lead.get("outreach_outcome") in CLOSED_OUTCOMES
                    or lead.get("outreach_status") == "REVERTED" and follow_up
                    or (skip_already and already and not follow_up)
                    or (follow_up and over_cap)
                ):
                    skipped += 1
                    _update(campaign_id, skipped=skipped)
                    continue

                try:
                    sender.send(lead, address, campaign_id, follow_up=follow_up, mailbox=mailbox)
                    if follow_up:
                        count, last, first = history.get(address.lower(), (0, None, mailbox))
                        history[address.lower()] = (count + 1, _now(), first)
                except Exception as exc:
                    failed += 1
                    consecutive += 1
                    if each and consecutive >= MAX_CONSECUTIVE_FAILURES:
                        blocked[mailbox] = str(exc)  # the other mailboxes still send
                    elif consecutive >= MAX_CONSECUTIVE_FAILURES:
                        stop_reason = f"stopped after {consecutive} failures in a row: {exc}"
                        _update(campaign_id, failed=failed)
                        break
                else:
                    consecutive = 0
                    sent += 1
                    emailed_now.add(address.lower())
                _update(campaign_id, sent=sent, failed=failed)

                if sender.live and index < len(recipients) - 1:
                    _sleep(send_interval(channel))
    except Exception as exc:  # could not connect / not configured
        _update(campaign_id, status="FAILED", failed=failed, sent=sent, skipped=skipped,
                message=f"{type(exc).__name__}: {exc}"[:500], completed_at=_now())
        return

    remaining = len(recipients) - sent - failed - skipped
    noun = "delivered" if sender.live else "test messages (not delivered)"
    summary = f"{sent} {noun}, {failed} failed, {skipped} skipped"
    for account, reason in blocked.items():
        summary += f" · {emailer.email_settings(account)['from_email']} stopped after repeated failures: {reason}"
    if stop_reason == "cancelled":
        status, summary = "CANCELLED", f"Cancelled · {summary}, {remaining} not sent"
    elif stop_reason == "limit":
        status, summary = "COMPLETED", f"Daily limit reached · {summary}, {remaining} left for tomorrow"
    elif stop_reason:
        status, summary = "FAILED", f"{summary} · {stop_reason}"
    else:
        status = "FAILED" if blocked and not sent else "COMPLETED"
    _update(campaign_id, status=status, sent=sent, failed=failed, skipped=skipped,
            message=summary[:500], completed_at=_now())


def mark_interrupted():
    """Campaigns cut short by a restart are closed so a new one can start."""
    init_storage()
    with get_connection() as con:
        con.execute(
            f"UPDATE email_campaigns SET status = 'INTERRUPTED', completed_at = ?, "
            f"message = 'Stopped because the dashboard restarted. Run again with \"skip already contacted\" to continue.' "
            f"WHERE status IN ({', '.join('?' for _ in ACTIVE)})",
            (_now(), *ACTIVE),
        )
        con.commit()
