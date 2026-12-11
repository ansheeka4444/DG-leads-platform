"""
Delight Foods customer funnels, overall and per persona, with the biggest drop and what to do about it.

Lead funnel:     leads -> reachable by email -> emailed -> followed up -> replied -> interested -> won
Website funnel:  visits -> clicks to the store -> enquiries / WhatsApp chats
"""

from . import personas, store

STAGES = [
    ("leads", "Leads", "1=1"),
    ("reachable", "Have an email", "email IS NOT NULL AND email != ''"),
    ("emailed", "Emailed", "COALESCE(email_step,0) >= 1"),
    ("followed", "Followed up", "COALESCE(email_step,0) >= 2"),
    ("replied", "Replied", "status IN ('replied','interested','won')"),
    ("interested", "Interested", "status IN ('interested','won')"),
    ("won", "Customers", "status = 'won'"),
]

FIXES = {
    "reachable": "Most leads have only a phone: send the persona WhatsApp from the Leads page, or upload lists with emails.",
    "emailed": "Switch on automatic email (Funnel page) or raise the daily limit; emails go out 10:00-19:00.",
    "followed": "Follow-ups go 4 days after the first email; keep automatic email on so they are sent.",
    "replied": "Few replies: test a stronger offer (free tasting box) and send the persona WhatsApp to the emailed leads.",
    "interested": "Reply to every reply the same day with prices and a sample offer; mark them Interested.",
    "won": "Interested leads need a quote and a sample: call or WhatsApp them and mark Won when they order.",
}


def _has_cols():
    return {"email_step"} <= {r["name"] for r in store.rows("PRAGMA table_info(leads)")}


def lead_funnel(persona=None):
    if not _has_cols():
        from . import mailer
        mailer.init()
    where, params = ("WHERE persona=?", (persona,)) if persona else ("", ())
    sql = "SELECT " + ", ".join(f"SUM(CASE WHEN {cond} THEN 1 ELSE 0 END) AS {key}" for key, _, cond in STAGES) + \
          f" FROM leads {where}"
    row = store.one(sql, params) or {}
    stages = [{"key": k, "label": label, "value": int(row.get(k) or 0)} for k, label, _ in STAGES]
    prev = None
    for s in stages:
        s["rate"] = round(100 * s["value"] / prev, 1) if prev else None
        prev = s["value"] or None
    drops = [s for s in stages[1:] if s["rate"] is not None and stages[0]["value"]]
    worst = min(drops, key=lambda s: s["rate"]) if drops else None
    return {"stages": stages, "biggest_drop": worst and {**worst, "fix": FIXES.get(worst["key"], "")}}


def web_funnel(days=30):
    t = store.traffic(days)
    return {"days": days, "stages": [
        {"key": "visitors", "label": "Website visitors", "value": t["visitors"]},
        {"key": "click", "label": "Clicked to the store", "value": t["totals"]["click"]},
        {"key": "enquiry", "label": "Enquiries + WhatsApp", "value": t["totals"]["enquiry"] + t["totals"]["whatsapp"]},
    ], "by_source": t["by_source"]}


def report():
    by_persona = []
    for slug in personas.PERSONAS:
        f = lead_funnel(slug)
        if f["stages"][0]["value"]:
            by_persona.append({"persona": slug, "label": personas.get(slug)["label"],
                               "type": personas.get(slug)["type"], **f})
    return {"overall": lead_funnel(), "web": web_funnel(), "by_persona": by_persona}
