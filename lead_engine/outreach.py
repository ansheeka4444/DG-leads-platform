"""
Outreach pipeline ("portfolio") tracking.

Every lead moves through three stages:
    TO_APPROACH -> APPROACHED -> REVERTED (the lead replied)
A reply carries an outcome: INTERESTED, FOLLOW_UP, NOT_INTERESTED or
CONVERTED (order placed). Each approach, response and note is kept in
lead_activities so the dashboard can show the full conversation history.
"""

from datetime import date, datetime, timedelta, timezone

from .funnel import default_follow_up
from .segments import annotate
from .storage import get_connection, init_storage


STAGES = ("TO_APPROACH", "APPROACHED", "REVERTED")
OUTCOMES = ("INTERESTED", "FOLLOW_UP", "NOT_INTERESTED", "CONVERTED")
CLOSED_OUTCOMES = ("NOT_INTERESTED", "CONVERTED")
CHANNELS = ("CALL", "EMAIL", "WHATSAPP", "SOCIAL", "VISIT", "MEETING", "OTHER")
ACTIVITY_TYPES = ("APPROACH", "RESPONSE", "NOTE")

EDITABLE_FIELDS = (
    "contact_person", "designation", "contact_phone", "contact_email",
    "next_follow_up", "status", "outcome",
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _clean(value):
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def _ensure_row(con, lead_id, now):
    con.execute(
        "INSERT INTO lead_outreach (lead_id, created_at, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(lead_id) DO NOTHING",
        (lead_id, now, now),
    )


def _log(con, lead_id, activity_type, now, channel=None, outcome=None, notes=None, created_by=None):
    con.execute(
        "INSERT INTO lead_activities "
        "(lead_id, activity_type, channel, outcome, notes, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (lead_id, activity_type, channel, outcome, _clean(notes), _clean(created_by), now),
    )


def get_outreach(lead_id):
    """Current outreach state plus the activity history (newest first)."""
    init_storage()
    with get_connection() as con:
        row = con.execute("SELECT * FROM lead_outreach WHERE lead_id = ?", (int(lead_id),)).fetchone()
        activities = con.execute(
            "SELECT * FROM lead_activities WHERE lead_id = ? ORDER BY created_at DESC, id DESC",
            (int(lead_id),),
        ).fetchall()

    state = dict(row) if row else {"lead_id": int(lead_id), "status": "TO_APPROACH", "approach_count": 0}
    return {"outreach": state, "activities": [dict(a) for a in activities]}


def record_activity(
    lead_id,
    activity_type,
    channel=None,
    notes=None,
    outcome=None,
    next_follow_up=None,
    created_by=None,
):
    """Log an approach / response / note and move the lead along the pipeline."""
    activity_type = str(activity_type).upper()
    if activity_type not in ACTIVITY_TYPES:
        raise ValueError(f"Unknown activity type: {activity_type}")
    if channel is not None and channel not in CHANNELS:
        raise ValueError(f"Unknown channel: {channel}")
    if outcome is not None and outcome not in OUTCOMES:
        raise ValueError(f"Unknown outcome: {outcome}")
    if activity_type == "RESPONSE" and outcome is None:
        raise ValueError("A response needs an outcome")

    lead_id = int(lead_id)
    now = _now()
    follow_up = _clean(next_follow_up)

    init_storage()
    with get_connection() as con:
        _ensure_row(con, lead_id, now)

        if activity_type == "APPROACH":
            con.execute(
                """
                UPDATE lead_outreach SET
                    status = CASE WHEN status = 'REVERTED' THEN status ELSE 'APPROACHED' END,
                    last_channel = COALESCE(?, last_channel),
                    approach_count = approach_count + 1,
                    approached_at = COALESCE(approached_at, ?),
                    last_contacted_at = ?,
                    -- never leave a contacted lead without a next step; a new touch
                    -- moves an older follow-up date on (a later date set by hand stays)
                    next_follow_up = CASE WHEN COALESCE(outcome, '') IN ('NOT_INTERESTED', 'CONVERTED') THEN next_follow_up
                                          ELSE MAX(COALESCE(next_follow_up, ''), ?) END,
                    updated_at = ?
                WHERE lead_id = ?
                """,
                (channel, now, now, default_follow_up(), now, lead_id),
            )
        elif activity_type == "RESPONSE":
            con.execute(
                """
                UPDATE lead_outreach SET
                    status = 'REVERTED',
                    outcome = ?,
                    last_channel = COALESCE(?, last_channel),
                    approached_at = COALESCE(approached_at, ?),
                    responded_at = ?,
                    next_follow_up = CASE WHEN ? IN ('NOT_INTERESTED', 'CONVERTED') THEN NULL
                                          ELSE next_follow_up END,
                    updated_at = ?
                WHERE lead_id = ?
                """,
                (outcome, channel, now, now, outcome, now, lead_id),
            )

        if follow_up is not None:
            con.execute(
                "UPDATE lead_outreach SET next_follow_up = ?, updated_at = ? WHERE lead_id = ?",
                (follow_up, now, lead_id),
            )

        _log(con, lead_id, activity_type, now, channel, outcome, notes, created_by)
        con.commit()

    return get_outreach(lead_id)


def update_outreach(lead_id, created_by=None, **fields):
    """Edit decision-maker details, follow-up date, or override the stage."""
    unknown = set(fields) - set(EDITABLE_FIELDS)
    if unknown:
        raise ValueError(f"Unsupported outreach fields: {sorted(unknown)}")

    values = {key: _clean(value) for key, value in fields.items()}
    if values.get("status") is not None and values["status"] not in STAGES:
        raise ValueError(f"Unknown stage: {values['status']}")
    if values.get("outcome") is not None and values["outcome"] not in OUTCOMES:
        raise ValueError(f"Unknown outcome: {values['outcome']}")
    if values.get("status") in ("TO_APPROACH", "APPROACHED") and "outcome" not in values:
        values["outcome"] = None  # outcomes only make sense after a reply

    lead_id = int(lead_id)
    now = _now()
    init_storage()
    with get_connection() as con:
        _ensure_row(con, lead_id, now)
        before = con.execute("SELECT status, outcome FROM lead_outreach WHERE lead_id = ?", (lead_id,)).fetchone()

        if values:
            assignments = ", ".join(f"{key} = ?" for key in values)
            con.execute(
                f"UPDATE lead_outreach SET {assignments}, updated_at = ? WHERE lead_id = ?",
                (*values.values(), now, lead_id),
            )

        after = con.execute("SELECT status, outcome FROM lead_outreach WHERE lead_id = ?", (lead_id,)).fetchone()
        if (before["status"], before["outcome"]) != (after["status"], after["outcome"]):
            label = after["status"].replace("_", " ").title()
            if after["outcome"]:
                label += f" · {after['outcome'].replace('_', ' ').title()}"
            _log(con, lead_id, "NOTE", now, notes=f"Stage changed to {label}", outcome=after["outcome"], created_by=created_by)
        con.commit()

    return get_outreach(lead_id)


def portfolio_summary(follow_up_days=7, activity_limit=20):
    """Aggregates for the portfolio dashboard."""
    init_storage()
    today = date.today()
    horizon = (today + timedelta(days=follow_up_days)).isoformat()
    since = (datetime.now(timezone.utc) - timedelta(days=29)).date().isoformat()

    with get_connection() as con:
        stage_rows = con.execute(
            """
            SELECT COALESCE(o.status, 'TO_APPROACH') AS stage, lead_segment(l.category) AS segment,
                   UPPER(COALESCE(l.buyer_fit_tier, 'LOW')) AS tier,
                   (COALESCE(l.phone, '') <> '' OR COALESCE(l.email, '') <> ''
                    OR COALESCE(l.website, '') <> '' OR COALESCE(l.social_links, '[]') NOT IN ('', '[]')
                    OR COALESCE(o.contact_phone, '') <> '' OR COALESCE(o.contact_email, '') <> '') AS reachable,
                   COUNT(*) AS total
            FROM active_leads l LEFT JOIN lead_outreach o ON o.lead_id = l.id
            GROUP BY stage, segment, tier, reachable
            """
        ).fetchall()

        outcome_rows = con.execute(
            "SELECT outcome, COUNT(*) AS total FROM lead_outreach WHERE status = 'REVERTED' GROUP BY outcome"
        ).fetchall()

        channel_rows = con.execute(
            "SELECT channel, COUNT(*) AS total FROM lead_activities "
            "WHERE activity_type = 'APPROACH' GROUP BY channel ORDER BY total DESC"
        ).fetchall()

        hot_reachable = con.execute(
            """
            SELECT COUNT(*) FROM active_leads l LEFT JOIN lead_outreach o ON o.lead_id = l.id
            WHERE COALESCE(o.status, 'TO_APPROACH') = 'TO_APPROACH'
              AND UPPER(COALESCE(l.buyer_fit_tier, '')) = 'HIGH'
              AND (COALESCE(l.phone, '') <> '' OR COALESCE(l.email, '') <> '')
            """
        ).fetchone()[0]

        reachable_to_approach = con.execute(
            """
            SELECT COUNT(*) FROM active_leads l LEFT JOIN lead_outreach o ON o.lead_id = l.id
            WHERE COALESCE(o.status, 'TO_APPROACH') = 'TO_APPROACH'
              AND (COALESCE(l.phone, '') <> '' OR COALESCE(l.email, '') <> ''
                   OR COALESCE(l.website, '') <> '' OR COALESCE(l.social_links, '[]') NOT IN ('', '[]')
                   OR COALESCE(o.contact_phone, '') <> '' OR COALESCE(o.contact_email, '') <> '')
            """
        ).fetchone()[0]

        follow_ups = con.execute(
            """
            SELECT o.lead_id, o.next_follow_up, o.status, o.outcome, o.contact_person, o.designation,
                   l.business_name, l.city, l.category, l.phone, l.email
            FROM lead_outreach o JOIN active_leads l ON l.id = o.lead_id
            WHERE o.next_follow_up IS NOT NULL AND o.next_follow_up <= ?
              AND COALESCE(o.outcome, '') NOT IN ('NOT_INTERESTED', 'CONVERTED')
            ORDER BY o.next_follow_up ASC LIMIT 25
            """,
            (horizon,),
        ).fetchall()

        recent = con.execute(
            """
            SELECT a.*, l.business_name, l.city, l.category
            FROM lead_activities a JOIN active_leads l ON l.id = a.lead_id
            ORDER BY a.created_at DESC, a.id DESC LIMIT ?
            """,
            (activity_limit,),
        ).fetchall()

        timeline_rows = con.execute(
            """
            SELECT substr(created_at, 1, 10) AS day, activity_type, COUNT(*) AS total
            FROM lead_activities WHERE substr(created_at, 1, 10) >= ?
            GROUP BY day, activity_type
            """,
            (since,),
        ).fetchall()

    stages = {stage: 0 for stage in STAGES}
    by_segment = {seg: {stage: 0 for stage in STAGES} for seg in ("B2B", "B2C")}
    hot_by_stage = {stage: 0 for stage in STAGES}
    unreachable = 0
    total_leads = 0
    for row in stage_rows:
        stage = row["stage"] if row["stage"] in stages else "TO_APPROACH"
        total_leads += row["total"]
        # Leads with no way to reach them are not part of the outreach pipeline.
        if stage == "TO_APPROACH" and not row["reachable"]:
            unreachable += row["total"]
            continue
        stages[stage] += row["total"]
        by_segment.setdefault(row["segment"], {s: 0 for s in STAGES})[stage] += row["total"]
        if row["tier"] == "HIGH":
            hot_by_stage[stage] += row["total"]

    outcomes = {outcome: 0 for outcome in OUTCOMES}
    for row in outcome_rows:
        if row["outcome"] in outcomes:
            outcomes[row["outcome"]] += row["total"]

    contacted = stages["APPROACHED"] + stages["REVERTED"]
    start_day = datetime.now(timezone.utc).date() - timedelta(days=29)
    timeline = {
        (start_day + timedelta(days=i)).isoformat(): {"APPROACH": 0, "RESPONSE": 0}
        for i in range(30)
    }
    for row in timeline_rows:
        if row["day"] in timeline and row["activity_type"] in ("APPROACH", "RESPONSE"):
            timeline[row["day"]][row["activity_type"]] = row["total"]

    today_iso = today.isoformat()
    follow_up_items = [annotate(dict(r)) for r in follow_ups]

    with get_connection() as con:
        approaches_total = con.execute(
            "SELECT COUNT(*) FROM lead_activities WHERE activity_type = 'APPROACH'").fetchone()[0]
        approaches_today = con.execute(
            "SELECT COUNT(*) FROM lead_activities WHERE activity_type = 'APPROACH' AND substr(created_at, 1, 10) = ?",
            (datetime.now(timezone.utc).date().isoformat(),),
        ).fetchone()[0]
        by_mailbox = con.execute(
            "SELECT COALESCE(sender, 'care') AS sender, COUNT(*) AS total, COUNT(DISTINCT lead_id) AS leads, "
            "SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END) AS last_24h "
            "FROM outreach_messages WHERE channel = 'EMAIL' AND status = 'SENT' GROUP BY COALESCE(sender, 'care')",
            ((datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(),),
        ).fetchall()
    from .emailer import email_settings

    return {
        # Every email / WhatsApp / call counts here, including follow-ups to
        # leads already approached ("Approached" below counts leads, not touches).
        "approaches_total": approaches_total,
        "approaches_today": approaches_today,
        "emails_by_mailbox": [
            {"mailbox": r["sender"], "address": email_settings(r["sender"])["from_email"], "total": r["total"],
             "leads": r["leads"],
             "last_24h": r["last_24h"] or 0}
            for r in by_mailbox
        ],
        "total_leads": total_leads,
        "unreachable_leads": unreachable,
        "stages": stages,
        "outcomes": outcomes,
        "by_segment": by_segment,
        "hot_by_stage": hot_by_stage,
        "hot_reachable_to_approach": hot_reachable,
        "approachable_to_approach": reachable_to_approach,
        "response_rate": round(stages["REVERTED"] / contacted * 100, 1) if contacted else 0.0,
        "conversion_rate": round(outcomes["CONVERTED"] / stages["REVERTED"] * 100, 1) if stages["REVERTED"] else 0.0,
        "channels": [{"channel": r["channel"] or "OTHER", "total": r["total"]} for r in channel_rows],
        "follow_ups": follow_up_items,
        "overdue_follow_ups": sum(1 for f in follow_up_items if f["next_follow_up"] < today_iso),
        "due_today": sum(1 for f in follow_up_items if f["next_follow_up"] == today_iso),
        "recent_activity": [annotate(dict(r)) for r in recent],
        "timeline": [{"day": day, **counts} for day, counts in timeline.items()],
    }
