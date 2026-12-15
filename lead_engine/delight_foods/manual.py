"""
Hand-sent email outreach from the support@delightfoods.com Gmail (Studio > Leads > Action column).

The Email button opens Gmail's compose page in the support@ account, already filled with the persona
email; the lead is marked "approached". Two follow-ups come due 3 and 4 days later (Follow-ups section);
marking the lead replied / interested / lost stops them. A lead approached by hand is left out of the
automatic email sequence so it never gets both.
"""

from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

from . import config, gmail, mailer, outreach, store

GAPS_DAYS = {1: 3, 2: 4}          # days after step N before follow-up N+1
LAST_STEP = 3                     # first email + 2 follow-ups
STEP_LABEL = {1: "Email", 2: "Follow-up 1", 3: "Follow-up 2"}


def init():
    mailer.init()  # adds the manual_* columns
    with store.connect() as con:
        con.execute("CREATE INDEX IF NOT EXISTS ix_leads_manual_due ON leads(manual_step, manual_next_at)")


def _next_step(lead):
    step = int(lead.get("manual_step") or 0)
    return step + 1 if step < LAST_STEP else None


def _address_taken(lead):
    """Same address already emailed (by hand or automatically) through another lead, e.g. a chain's branches."""
    if not lead.get("email"):
        return False
    return bool(store.one("SELECT 1 x FROM leads WHERE LOWER(email)=LOWER(?) AND id!=? AND "
                          "(COALESCE(email_step,0)>0 OR COALESCE(manual_step,0)>0) LIMIT 1",
                          (lead["email"].strip(), lead["id"])))


def gmail_link(lead, step):
    subject, text, _ = mailer.compose({**lead, "first_subject": lead.get("manual_subject")}, step)
    if step > 1 and not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    query = {"authuser": config.email(), "view": "cm", "fs": "1", "to": lead["email"], "su": subject, "body": text}
    return "https://mail.google.com/mail/?" + urlencode(query, quote_via=quote)


def info(lead):
    """What the Outreach / Action columns show for one lead."""
    now = store.now()
    status = lead.get("status") or "new"
    step = int(lead.get("manual_step") or 0)
    nxt = _next_step(lead)
    due = bool(step and nxt and lead.get("manual_next_at") and lead["manual_next_at"] <= now and status == "contacted")
    if status in ("replied", "interested", "won", "lost"):
        label, tone = status.capitalize(), "warm" if status != "lost" else "muted"
    elif step:
        label = ("Follow-up due" if due else
                 f"Approached · {STEP_LABEL[step].lower()} sent" if step > 1 else "Approached")
        tone = "due" if due else "done"
    elif int(lead.get("email_step") or 0):
        label, tone = f"Auto email {lead['email_step']}/3", "done"
    elif lead.get("email") and _address_taken(lead):
        label, tone = "Emailed (same address)", "done"
    else:
        label, tone = "To approach", "new"
    stopped = status in ("replied", "interested", "won", "lost") or lead.get("unsubscribed")
    can_email = bool(lead.get("email") and nxt and not stopped and (step == 0 or due)
                     and not int(lead.get("email_step") or 0)  # already in the automatic sequence
                     and tone != "done")
    wa = outreach.messages(lead).get("whatsapp_link") if lead.get("phone") else None
    return {"label": label, "tone": tone, "step": step, "next_step": nxt if can_email else None,
            "button": STEP_LABEL.get(nxt or 0, ""), "approached_at": lead.get("manual_at"),
            "next_at": lead.get("manual_next_at"), "due": due,
            "gmail": gmail_link(lead, nxt) if can_email else None, "whatsapp": wa,
            "draft_ready": gmail.connected()}


def mark(lead_id, step):
    """Record that the person sent email `step` from Gmail."""
    init()
    lead = store.one("SELECT * FROM leads WHERE id=?", (lead_id,))
    if not lead:
        raise ValueError("Lead not found.")
    step = int(step)
    if step != _next_step(lead):
        return info(lead)  # already recorded (double click)
    if step == 1 and _address_taken(lead):
        raise ValueError("This email address was already emailed through another lead.")
    now = datetime.now()
    nxt = (now + timedelta(days=GAPS_DAYS[step])).isoformat(timespec="seconds") if step < LAST_STEP else None
    subject = lead.get("manual_subject")
    if step == 1:
        subject = mailer.compose(lead, 1)[0]
    with store.connect() as con:
        con.execute("UPDATE leads SET manual_step=?, manual_next_at=?, manual_subject=?, manual_at=?, "
                    "last_contacted_at=?, updated_at=?, status=CASE WHEN status='new' THEN 'contacted' ELSE status END "
                    "WHERE id=?", (step, nxt, subject, now.isoformat(timespec="seconds"),
                                   now.isoformat(timespec="seconds"), now.isoformat(timespec="seconds"), lead_id))
    store.log_activity(lead_id, "email", "approached" if step == 1 else f"followup_{step - 1}",
                       f"Gmail ({config.email()}): {subject}"[:300])
    return info(store.one("SELECT * FROM leads WHERE id=?", (lead_id,)))


def followups(limit=30):
    init()
    now = store.now()
    base = ("FROM leads WHERE COALESCE(manual_step,0) BETWEEN 1 AND ? AND manual_next_at IS NOT NULL "
            "AND status='contacted' AND COALESCE(unsubscribed,0)=0 AND email IS NOT NULL AND email!=''")
    due = store.rows(f"SELECT * {base} AND manual_next_at <= ? ORDER BY manual_next_at LIMIT ?",
                     (LAST_STEP - 1, now, limit))
    return {"due": [{**l, "outreach": info(l)} for l in due],
            "due_total": store.one(f"SELECT COUNT(*) n {base} AND manual_next_at <= ?", (LAST_STEP - 1, now))["n"],
            "upcoming": store.one(f"SELECT COUNT(*) n {base} AND manual_next_at > ?", (LAST_STEP - 1, now))["n"],
            "next_at": (store.one(f"SELECT MIN(manual_next_at) t {base} AND manual_next_at > ?",
                                  (LAST_STEP - 1, now)) or {}).get("t"),
            "approached_today": store.one("SELECT COUNT(*) n FROM activities WHERE channel='email' AND "
                                          "(action='approached' OR action LIKE 'followup_%') AND created_at >= ?",
                                          (datetime.now().strftime("%Y-%m-%d"),))["n"]}


def draft(lead_id, step):
    """support@ Gmail connected: put the email (persona picture inline + text) into Gmail Drafts, mark the step,
    and return the link that opens the draft. The person checks it and presses Send."""
    init()
    lead = store.one("SELECT * FROM leads WHERE id=?", (lead_id,))
    if not lead:
        raise ValueError("Lead not found.")
    step = int(step)
    if step != _next_step(lead) or not info(lead)["next_step"]:
        raise ValueError("This email was already prepared, or the lead does not need it now.")
    cfg = mailer.smtp_settings()
    msg = mailer.build_message({**lead, "first_subject": lead.get("manual_subject"),
                                "first_message_id": lead.get("first_message_id") if step > 1 else None},
                               step, banner=True, cfg=cfg)
    if step > 1 and not msg["Subject"].lower().startswith("re:"):
        msg.replace_header("Subject", "Re: " + msg["Subject"])
    _, url = gmail.create_draft(msg, cfg["slot"])
    if step == 1:
        with store.connect() as con:
            con.execute("UPDATE leads SET first_message_id=? WHERE id=? AND COALESCE(email_step,0)=0",
                        (msg["Message-ID"], lead_id))
    return {**mark(lead_id, step), "url": url}


# ------------------------------------------------------------------ "Email with banner" window

def _lead(lead_id):
    init()
    lead = store.one("SELECT * FROM leads WHERE id=?", (lead_id,))
    if not lead:
        raise ValueError("Lead not found.")
    return lead


def template(lead_id, persona=None, step=None, signature=None):
    """Editable email for the Studio window: template = the persona, step = first email or follow-up."""
    from . import personas, visuals
    lead = _lead(lead_id)
    slug = persona if persona in personas.PERSONAS else (lead.get("persona") or "corporate-gifting")
    step = int(step or info(lead)["next_step"] or _next_step(lead) or 1)
    subject, text, _ = mailer.compose({**lead, "persona": slug, "first_subject": lead.get("manual_subject")}, step)
    if step > 1 and not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    signature = (signature or "").strip()
    if signature and signature != mailer.FROM_NAME:
        text = text.replace(f"Warm regards,\n{mailer.FROM_NAME}", f"Warm regards,\n{signature}")
    options = mailer.mailbox_options()
    return {"lead_id": lead["id"], "lead_persona": lead.get("persona"), "step": step, "step_label": STEP_LABEL.get(step, ""), "to": lead.get("email") or "",
            "subject": subject, "message": text, "persona": slug, "signature": signature or mailer.FROM_NAME,
            "business": lead.get("business_name") or lead.get("contact_name") or "",
            "category": lead.get("category") or "", "from_options": options,
            "default_from": "split",
            "headline": visuals.HEADLINES.get(slug, ""), "banner": f"/banner/{slug}_email.jpg",
            "gmail_connected": gmail.connected(), "outreach": info(lead)}


def preview_html(text, persona, business):
    """The email body as the lead will see it, with the banner as a normal image link (Studio preview)."""
    from . import personas
    slug = persona if persona in personas.PERSONAS else "corporate-gifting"
    return mailer.render_html(text, slug, business or "your business").replace("cid:banner", f"/banner/{slug}_email.jpg")


def send_custom(lead_id, data, mode="send"):
    """mode "send": send now from the chosen mailbox; "gmail": put it into the support@ Gmail Drafts and
    return its link (Gmail login), or a Gmail compose link with the text. Marks the lead approached."""
    from . import personas
    lead = _lead(lead_id)
    to = str(data.get("to") or "").strip()
    subject = str(data.get("subject") or "").strip()
    text = str(data.get("message") or "").replace("\r\n", "\n").strip()
    slug = data.get("persona") if data.get("persona") in personas.PERSONAS else (lead.get("persona") or "corporate-gifting")
    step = int(data.get("step") or _next_step(lead) or 1)
    if "@" not in to or not subject or not text:
        raise ValueError("To, Subject and Message are all needed.")
    if lead.get("unsubscribed"):
        raise ValueError("This lead asked not to be emailed (STOP).")
    if to.strip().lower() in mailer.dead_emails():
        raise ValueError("This email address bounced (Address not found). Find another email for this lead.")
    if step == 1 and int(lead.get("manual_step") or 0) == 0 and _address_taken(lead):
        raise ValueError("This email address was already emailed through another lead.")
    business = lead.get("business_name") or "your business"
    in_reply = lead.get("first_message_id") if step > 1 else None
    result = {}
    choice = str(data.get("from") or "split")
    sign = str(data.get("signature") or "").strip() or mailer.FROM_NAME
    slots = gmail.connected_slots()
    if mode == "gmail" and not slots:
        query = {"authuser": config.email(), "view": "cm", "fs": "1", "to": to, "su": subject, "body": text}
        result["url"] = "https://mail.google.com/mail/?" + urlencode(query, quote_via=quote)
        result["picture_in_email"] = False
    else:
        if not slots:
            raise ValueError("No Delight Foods mailbox is connected. Use Login with Google under Delight mailboxes.")
        if mode == "gmail":  # a draft in the chosen mailbox (or the first one)
            pick = [int(choice[7:])] if choice.startswith("mailbox") and int(choice[7:]) in slots else slots[:1]
        else:
            pick = mailer.pick_slots(choice, prefer=lead.get("email_mailbox"))
            if not pick:
                raise ValueError("The chosen mailbox has no emails left today (or is not connected).")
        sent, msg = [], None
        for slot in pick:
            cfg = mailer.slot_config(slot)
            m, cfg = mailer.custom_message(to, subject, text, slug, business, sender_name=sign, in_reply_to=in_reply, cfg=cfg)
            if mode == "gmail":
                _, result["url"] = gmail.create_draft(m, slot)
            else:
                mailer._deliver(m, cfg)
                gmail.record(slot, lead_id)
            sent.append(cfg["from_email"])
            msg = msg or m
        result["sent_from"] = ", ".join(sent)
        result["picture_in_email"] = True
        if step == 1:
            with store.connect() as con:
                con.execute("UPDATE leads SET first_message_id=?, email_mailbox=COALESCE(email_mailbox, ?) "
                            "WHERE id=? AND COALESCE(email_step,0)=0", (msg["Message-ID"], pick[0], lead_id))
    if step == _next_step(lead):
        mark(lead_id, step)
        if step == 1:
            with store.connect() as con:
                con.execute("UPDATE leads SET manual_subject=? WHERE id=?", (subject, lead_id))
    if mode == "send":
        store.log_activity(lead_id, "email", "sent_by_hand", f"{result['sent_from']} → {to}: {subject}"[:300])
    return {**result, "outreach": info(_lead(lead_id))}
