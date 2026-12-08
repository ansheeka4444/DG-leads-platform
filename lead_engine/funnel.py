"""
Lead funnel and traffic analysis.

Funnel (each step is a subset of the one before):
    Discovered -> Qualified (buyer-fit >= 35, a food / sweetener business)
    -> Reachable (phone, WhatsApp or email) -> Contacted -> Replied
    -> Interested (interested or converted) -> Converted (order placed)

Traffic: where leads come from (source, per day), outreach volume per day
and channel, reply rates per channel / business type / state / source, and
funnel leaks with the exact list to fix each one.

Funnel hygiene: every approach gets a follow-up date (FOLLOW_UP_DAYS,
default 3) unless one is set, so no contacted lead is forgotten.
"""

import os
from datetime import date, datetime, timedelta, timezone

from .audiences import audience_label
from .storage import INBOUND_SOURCES, get_connection, init_storage
from .size import BIG_MIN_FIT, BIG_THRESHOLD

QUALIFIED_FIT = 35


def follow_up_days():
    try:
        return max(1, int(os.getenv("FOLLOW_UP_DAYS", "3")))
    except ValueError:
        return 3


def default_follow_up(from_day=None):
    return ((from_day or date.today()) + timedelta(days=follow_up_days())).isoformat()


def backfill_follow_ups():
    """Give every open contacted lead without one a follow-up date
    (approach date + FOLLOW_UP_DAYS). Returns how many were set."""
    init_storage()
    days = follow_up_days()
    with get_connection() as con:
        cursor = con.execute(
            f"""
            UPDATE lead_outreach
            SET next_follow_up = date(substr(COALESCE(last_contacted_at, approached_at, updated_at), 1, 10), '+{days} days')
            WHERE next_follow_up IS NULL
              AND status IN ('APPROACHED', 'REVERTED')
              AND COALESCE(outcome, '') NOT IN ('NOT_INTERESTED', 'CONVERTED')
            """
        )
        con.commit()
        return cursor.rowcount


# Columns reused by every breakdown.
_REACHABLE = """(
    COALESCE(l.phone, '') <> '' OR COALESCE(l.email, '') <> '' OR COALESCE(l.whatsapp, '') <> ''
    OR COALESCE(o.contact_phone, '') <> '' OR COALESCE(o.contact_email, '') <> ''
)"""
_QUALIFIED = f"COALESCE(l.buyer_fit_score, 0) >= {QUALIFIED_FIT}"
_CONTACTED = "COALESCE(o.status, 'TO_APPROACH') <> 'TO_APPROACH'"
_REPLIED = "o.status = 'REVERTED'"
_INTERESTED = "o.outcome IN ('INTERESTED', 'CONVERTED')"
_CONVERTED = "o.outcome = 'CONVERTED'"

_METRICS = f"""
    COUNT(*) AS total,
    SUM(CASE WHEN UPPER(COALESCE(l.buyer_fit_tier, '')) = 'HIGH' THEN 1 ELSE 0 END) AS hot,
    SUM(CASE WHEN {_QUALIFIED} AND {_REACHABLE} THEN 1 ELSE 0 END) AS reachable,
    SUM(CASE WHEN {_CONTACTED} THEN 1 ELSE 0 END) AS contacted,
    SUM(CASE WHEN {_REPLIED} THEN 1 ELSE 0 END) AS replied,
    SUM(CASE WHEN {_INTERESTED} THEN 1 ELSE 0 END) AS interested,
    SUM(CASE WHEN {_CONVERTED} THEN 1 ELSE 0 END) AS converted
"""
_FROM = "FROM active_leads l LEFT JOIN lead_outreach o ON o.lead_id = l.id"


def source_group(source_name):
    """Group raw source names for the traffic charts."""
    name = source_name or ""
    if name in INBOUND_SOURCES:
        return "Inbound enquiries"
    if name == "Google Maps":
        return "Google Maps"
    if name.endswith(" list"):
        return "Imported lists"
    return "Map discovery"


SOURCE_GROUPS = ("Map discovery", "Google Maps", "Imported lists", "Inbound enquiries")


def _rate(part, whole):
    return round(100 * part / whole, 1) if whole else 0.0


def _row(r, **extra):
    item = {k: (r[k] or 0) for k in ("total", "hot", "reachable", "contacted", "replied", "interested", "converted")}
    item["reply_rate"] = _rate(item["replied"], item["contacted"])
    item["contact_rate"] = _rate(item["contacted"], item["reachable"])
    return {**extra, **item}


def persona_stats(con=None):
    """Funnel + approach numbers per Communication Kit persona, kit order
    (Start here first). Every persona is listed, also those with no leads."""
    from .personas import PERSONAS, PRIORITY_ORDER

    def run(con):
        rows = {r["persona"]: r for r in con.execute(
            f"SELECT l.persona AS persona, {_METRICS}, "
            f"SUM(CASE WHEN NOT ({_CONTACTED}) THEN 1 ELSE 0 END) AS to_approach, "
            f"SUM(CASE WHEN NOT ({_CONTACTED}) AND {_REACHABLE} THEN 1 ELSE 0 END) AS to_approach_reachable "
            f"{_FROM} GROUP BY l.persona")}
        by_channel = {}
        for r in con.execute(
            "SELECT l.persona AS persona, a.channel AS channel, COUNT(DISTINCT a.lead_id) AS n "
            "FROM lead_activities a JOIN active_leads l ON l.id = a.lead_id "
            "WHERE a.activity_type = 'APPROACH' AND a.channel IS NOT NULL GROUP BY l.persona, a.channel"):
            by_channel.setdefault(r["persona"], {})[r["channel"]] = r["n"]
        items = []
        for key, meta in PERSONAS.items():
            r = rows.get(key)
            item = _row(r) if r else _row({k: 0 for k in ("total", "hot", "reachable", "contacted", "replied",
                                                          "interested", "converted")})
            items.append({
                "key": key, "label": meta["label"], "num": meta["num"], "priority": meta["priority"],
                "cluster": meta["cluster"], "headline": meta["headline"],
                **item,
                "to_approach": (r["to_approach"] or 0) if r else 0,
                "to_approach_reachable": (r["to_approach_reachable"] or 0) if r else 0,
                "approached_by": by_channel.get(key, {}),
            })
        items.sort(key=lambda i: (PRIORITY_ORDER.get(i["priority"], 3), -i["total"]))
        return items

    if con is not None:
        return run(con)
    init_storage()
    with get_connection() as con:
        return run(con)


def funnel_report(days=30):
    init_storage()
    days = max(7, min(int(days), 180))
    since = (datetime.now(timezone.utc) - timedelta(days=days - 1)).date()
    today = date.today().isoformat()

    with get_connection() as con:
        q = lambda sql, params=(): con.execute(sql, params).fetchall()  # noqa: E731

        f = q(f"""
            SELECT COUNT(*) AS discovered,
                SUM(CASE WHEN {_QUALIFIED} THEN 1 ELSE 0 END) AS qualified,
                SUM(CASE WHEN {_QUALIFIED} AND {_REACHABLE} THEN 1 ELSE 0 END) AS reachable,
                SUM(CASE WHEN {_QUALIFIED} AND {_REACHABLE} AND {_CONTACTED} THEN 1 ELSE 0 END) AS contacted,
                SUM(CASE WHEN {_QUALIFIED} AND {_REACHABLE} AND {_REPLIED} THEN 1 ELSE 0 END) AS replied,
                SUM(CASE WHEN {_QUALIFIED} AND {_REACHABLE} AND {_INTERESTED} THEN 1 ELSE 0 END) AS interested,
                SUM(CASE WHEN {_QUALIFIED} AND {_REACHABLE} AND {_CONVERTED} THEN 1 ELSE 0 END) AS converted,
                SUM(CASE WHEN {_CONTACTED} THEN 1 ELSE 0 END) AS contacted_all,
                SUM(CASE WHEN {_CONTACTED} AND NOT ({_QUALIFIED}) THEN 1 ELSE 0 END) AS contacted_unqualified
            {_FROM}
        """)[0]
        steps = [
            ("discovered", "Discovered", "Every business found"),
            ("qualified", "Qualified", f"Food / sweetener buyer (buyer fit {QUALIFIED_FIT}+)"),
            ("reachable", "Reachable", "Has a phone, WhatsApp or email"),
            ("contacted", "Contacted", "Emailed, WhatsApped, called or visited"),
            ("replied", "Replied", "Wrote or called back"),
            ("interested", "Interested", "Interested or ordered"),
            ("converted", "Converted", "Placed an order"),
        ]
        funnel, previous = [], None
        for key, label, hint in steps:
            value = f[key] or 0
            funnel.append({
                "key": key, "label": label, "hint": hint, "count": value,
                "pct_of_previous": _rate(value, previous) if previous is not None else 100.0,
                "pct_of_top": _rate(value, f["discovered"] or 0),
            })
            previous = value

        # ---- traffic: leads added per day by source group
        inflow = {}
        for r in q(
            "SELECT substr(created_at, 1, 10) AS day, source_name, COUNT(*) AS n FROM active_leads "
            "WHERE substr(created_at, 1, 10) >= ? GROUP BY day, source_name",
            (since.isoformat(),),
        ):
            day = inflow.setdefault(r["day"], {g: 0 for g in SOURCE_GROUPS})
            day[source_group(r["source_name"])] += r["n"]
        inflow_days = []
        for offset in range(days):
            day = (since + timedelta(days=offset)).isoformat()
            inflow_days.append({"day": day, **inflow.get(day, {g: 0 for g in SOURCE_GROUPS})})

        # ---- outreach per day (approaches / responses) and per channel
        activity = {}
        for r in q(
            "SELECT substr(created_at, 1, 10) AS day, activity_type, COUNT(*) AS n FROM lead_activities "
            "WHERE substr(created_at, 1, 10) >= ? AND activity_type IN ('APPROACH', 'RESPONSE') "
            "GROUP BY day, activity_type",
            (since.isoformat(),),
        ):
            activity.setdefault(r["day"], {"APPROACH": 0, "RESPONSE": 0})[r["activity_type"]] = r["n"]
        activity_days = [
            {"day": (since + timedelta(days=i)).isoformat(),
             **activity.get((since + timedelta(days=i)).isoformat(), {"APPROACH": 0, "RESPONSE": 0})}
            for i in range(days)
        ]

        channels = []
        for r in q("""
            SELECT a.channel AS channel, COUNT(DISTINCT a.lead_id) AS approached,
                   COUNT(DISTINCT CASE WHEN o.status = 'REVERTED' THEN a.lead_id END) AS replied,
                   COUNT(DISTINCT CASE WHEN o.outcome IN ('INTERESTED', 'CONVERTED') THEN a.lead_id END) AS interested
            FROM lead_activities a LEFT JOIN lead_outreach o ON o.lead_id = a.lead_id
            WHERE a.activity_type = 'APPROACH' AND a.channel IS NOT NULL
            GROUP BY a.channel ORDER BY approached DESC
        """):
            channels.append({
                "channel": r["channel"], "approached": r["approached"], "replied": r["replied"],
                "interested": r["interested"], "reply_rate": _rate(r["replied"], r["approached"]),
            })

        messages = {f"{r['channel']}:{r['status']}": r["n"] for r in q(
            "SELECT channel, status, COUNT(*) AS n FROM outreach_messages GROUP BY channel, status"
        )}
        bounced = q("SELECT COUNT(DISTINCT lead_id) FROM lead_activities WHERE notes LIKE 'Email bounced%'")[0][0]
        unsubscribed = q("SELECT COUNT(DISTINCT lead_id) FROM lead_activities WHERE notes LIKE 'Unsubscribe%'")[0][0]

        # ---- breakdowns
        by_audience = [
            _row(r, key=r["audience"], label=audience_label(r["audience"]))
            for r in q(f"SELECT lead_audience(l.category, l.business_name) AS audience, {_METRICS} {_FROM} "
                       "GROUP BY audience ORDER BY hot DESC")
        ]
        by_persona = persona_stats(con)
        by_state = [
            _row(r, label=r["state"])
            for r in q(f"SELECT lead_state(l.city) AS state, {_METRICS} {_FROM} GROUP BY state "
                       "ORDER BY hot DESC LIMIT 12")
            if r["state"]
        ]
        source_totals = {}
        for r in q(f"SELECT l.source_name AS source, {_METRICS} {_FROM} GROUP BY l.source_name"):
            group = source_group(r["source"])
            agg = source_totals.setdefault(group, {k: 0 for k in ("total", "hot", "reachable", "contacted",
                                                                  "replied", "interested", "converted")})
            for k in agg:
                agg[k] += r[k] or 0
        by_source = [
            {"label": g, **v, "reply_rate": _rate(v["replied"], v["contacted"]),
             "contact_rate": _rate(v["contacted"], v["reachable"])}
            for g, v in source_totals.items()
        ]
        by_source.sort(key=lambda r: SOURCE_GROUPS.index(r["label"]))

        # ---- leaks: each with the dashboard link that lists the leads to fix
        def count(where, params=()):
            return q(f"SELECT COUNT(*) {_FROM} WHERE {where}", params)[0][0]

        leaks = [
            {
                "key": "hot_not_contacted", "label": "Hot & reachable, never contacted",
                "count": count(f"UPPER(COALESCE(l.buyer_fit_tier, '')) = 'HIGH' AND {_REACHABLE} AND NOT ({_CONTACTED})"),
                "action": "Approach them first — highest chance of an order",
                "href": "/leads/?tier=HIGH&contact=1&stage=TO_APPROACH&sort=priority",
            },
            {
                "key": "big_not_contacted", "label": "Big buyers not contacted",
                "count": count(f"COALESCE(l.size_score, 0) >= {BIG_THRESHOLD} AND COALESCE(l.buyer_fit_score, 0) >= "
                               f"{BIG_MIN_FIT} AND NOT ({_CONTACTED})"),
                "action": "Chains and companies buy in volume — call or visit",
                "href": "/leads/?big=1&stage=TO_APPROACH&sort=big",
            },
            {
                "key": "overdue", "label": "Follow-ups overdue",
                "count": count("o.next_follow_up IS NOT NULL AND o.next_follow_up < ? "
                               "AND COALESCE(o.outcome, '') NOT IN ('NOT_INTERESTED', 'CONVERTED')", (today,)),
                "action": "Second touch on WhatsApp or a call doubles reply rates",
                "href": "/leads/?sort=followup",
            },
            {
                "key": "due_today", "label": "Follow-ups due today",
                "count": count("o.next_follow_up = ? AND COALESCE(o.outcome, '') NOT IN ('NOT_INTERESTED', 'CONVERTED')",
                               (today,)),
                "action": "Today's call / WhatsApp list",
                "href": "/leads/?sort=followup",
            },
            {
                "key": "interested_open", "label": "Interested, no order yet",
                "count": count("o.outcome = 'INTERESTED'"),
                "action": "Send samples / price list and fix a follow-up date",
                "href": "/leads/?stage=REVERTED&outcome=INTERESTED&sort=followup",
            },
            {
                "key": "no_contact_hot", "label": "Hot leads with no contact details",
                "count": count(f"UPPER(COALESCE(l.buyer_fit_tier, '')) = 'HIGH' AND NOT ({_REACHABLE})"),
                "action": "Run the website scan or Google Maps search to find phone numbers",
                "href": "/discovery/",
            },
        ]

        from .storage import NEXT_STEPS, next_step_sql

        next_steps = [
            {"key": key, "label": label, "hint": hint,
             "count": q(f"SELECT COUNT(*) FROM active_leads l WHERE {next_step_sql(key, 'l.')}")[0][0],
             "href": f"/leads/?next_step={key}&stage=all&show=all&sort=priority"}
            for key, (label, hint) in NEXT_STEPS.items()
        ]

        next_follow_up = q(
            "SELECT MIN(next_follow_up) FROM lead_outreach WHERE next_follow_up >= ? "
            "AND COALESCE(outcome, '') NOT IN ('NOT_INTERESTED', 'CONVERTED')", (today,)
        )[0][0]
        response_times = [
            r[0] for r in q(
                "SELECT julianday(responded_at) - julianday(approached_at) FROM lead_outreach "
                "WHERE responded_at IS NOT NULL AND approached_at IS NOT NULL"
            ) if r[0] is not None and r[0] >= 0
        ]

    response_times.sort()
    median_days = round(response_times[len(response_times) // 2], 1) if response_times else None
    return {
        "days": days,
        "funnel": funnel,
        "contacted_all": f["contacted_all"] or 0,
        "contacted_unqualified": f["contacted_unqualified"] or 0,
        "inflow": {"series": list(SOURCE_GROUPS), "days": inflow_days},
        "activity": activity_days,
        "channels": channels,
        "email": {
            "sent": messages.get("EMAIL:SENT", 0), "test_mode": messages.get("EMAIL:MOCK", 0),
            "failed": messages.get("EMAIL:FAILED", 0), "bounced": bounced, "unsubscribed": unsubscribed,
        },
        "by_source": by_source,
        "by_audience": by_audience,
        "by_persona": by_persona,
        "by_state": by_state,
        "leaks": leaks,
        "next_steps": next_steps,
        "follow_up_days": follow_up_days(),
        "next_follow_up": next_follow_up,
        "median_reply_days": median_days,
    }
