"""
Hand-sent email outreach from the support@delightfoods.com Gmail (Studio > Leads > Action column).

The Email button opens Gmail's compose page in the support@ account, already filled with the persona
email; the lead is marked "approached". Two follow-ups come due 3 and 4 days later (Follow-ups section);
marking the lead replied / interested / lost stops them. A lead approached by hand is left out of the
automatic email sequence so it never gets both.
"""

from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

from . import config, mailer, outreach, store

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
            "gmail": gmail_link(lead, nxt) if can_email else None, "whatsapp": wa}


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
