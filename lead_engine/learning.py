"""
Learning from outcomes: which kinds of buyers actually reply.

For every business type (audience) the engine counts approached leads,
replies (any response), positive replies (interested / ordered) and bounces,
then estimates a reply rate with a Bayesian prior: with few replies the
estimate stays close to the overall average and only moves as real evidence
builds up (PRIOR_STRENGTH approaches of "virtual" evidence).

    lift  = learned reply rate / overall reply rate
    bonus = 8 * log2(lift), clamped to -8 .. +10 priority points

The bonus is added to the "priority" sort (best-first queues and campaigns),
so business types that respond rise to the top automatically. Retrained on
startup, after every reply check and from the Funnel page.
"""

import json
import math
from datetime import datetime, timezone

from . import segments
from .audiences import audience_label
from .storage import get_connection, init_storage

STATE_KEY = "learned_weights"
PRIOR_STRENGTH = 60
MIN_PRIOR_RATE = 0.02
POSITIVE_WEIGHT = 3  # an interested / ordered reply counts like three plain replies


def train():
    """Recompute per-audience priority bonuses from outreach outcomes."""
    init_storage()
    with get_connection() as con:
        rows = con.execute(
            """
            SELECT lead_audience(l.category, l.business_name) AS audience,
                   COUNT(*) AS approached,
                   SUM(CASE WHEN o.status = 'REVERTED' AND COALESCE(o.outcome, '') <> 'NOT_INTERESTED' THEN 1 ELSE 0 END) AS replied,
                   SUM(CASE WHEN o.outcome IN ('INTERESTED', 'CONVERTED') THEN 1 ELSE 0 END) AS positive,
                   SUM(CASE WHEN o.outcome = 'NOT_INTERESTED' THEN 1 ELSE 0 END) AS declined,
                   SUM(CASE WHEN EXISTS (SELECT 1 FROM lead_activities a WHERE a.lead_id = l.id
                                         AND a.notes LIKE 'Email bounced:%') THEN 1 ELSE 0 END) AS bounced
            FROM contact_recovery l JOIN lead_outreach o ON o.lead_id = l.id
            WHERE o.status IN ('APPROACHED', 'REVERTED')
            GROUP BY audience
            """
        ).fetchall()

    total_approached = sum(r["approached"] for r in rows)
    total_score = sum((r["replied"] or 0) + POSITIVE_WEIGHT * (r["positive"] or 0) for r in rows)
    prior = max(MIN_PRIOR_RATE, total_score / total_approached) if total_approached else MIN_PRIOR_RATE

    weights, table = {}, []
    for r in rows:
        approached = r["approached"] or 0
        # Bounced addresses never had a chance to reply: leave them out of the base.
        reachable = max(0, approached - (r["bounced"] or 0))
        score = (r["replied"] or 0) + POSITIVE_WEIGHT * (r["positive"] or 0)
        rate = (score + PRIOR_STRENGTH * prior) / (reachable + PRIOR_STRENGTH)
        lift = rate / prior if prior else 1.0
        bonus = max(-8, min(10, round(8 * math.log2(lift)))) if lift > 0 else -8
        weights[r["audience"]] = bonus
        table.append({
            "audience": r["audience"], "label": audience_label(r["audience"]),
            "approached": approached, "replied": r["replied"] or 0, "positive": r["positive"] or 0,
            "declined": r["declined"] or 0, "bounced": r["bounced"] or 0,
            "raw_reply_rate": round(100 * (r["replied"] or 0) / reachable, 1) if reachable else 0.0,
            "learned_rate": round(100 * rate, 1), "lift": round(lift, 2), "bonus": bonus,
        })
    table.sort(key=lambda t: -t["bonus"])

    state = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "approached": total_approached,
        "replies": sum(t["replied"] for t in table),
        "positive": sum(t["positive"] for t in table),
        "baseline_rate": round(100 * prior, 1),
        "weights": weights,
        "table": table,
        "confidence": ("low" if sum(t["replied"] for t in table) < 30
                       else "medium" if sum(t["replied"] for t in table) < 150 else "high"),
    }
    with get_connection() as con:
        con.execute(
            "INSERT INTO integration_state (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (STATE_KEY, json.dumps(state), state["trained_at"]),
        )
        con.commit()
    segments.LEARNED_BONUS.clear()
    segments.LEARNED_BONUS.update(weights)
    return state


def load():
    """Last training result (and apply its weights to this process)."""
    init_storage()
    with get_connection() as con:
        row = con.execute("SELECT value FROM integration_state WHERE key = ?", (STATE_KEY,)).fetchone()
    state = json.loads(row["value"]) if row and row["value"] else None
    if state:
        segments.LEARNED_BONUS.clear()
        segments.LEARNED_BONUS.update(state.get("weights", {}))
    return state
