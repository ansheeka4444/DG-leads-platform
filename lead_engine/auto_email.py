"""
"Keep sending every day" for Email all.

Each mailbox may send only EMAIL_DAILY_LIMIT emails per 24 hours, so one
"From every mailbox" campaign over a long list stops at the limit. With this
switched on, a background check starts the next batch of the same list as
soon as the mailboxes have room again, until every connected mailbox has
emailed every lead (and the one follow-up is out). The usual skips (replied,
closed, bounced, wrong desk) still apply, and leads added to the list later
are picked up too.
"""

import json
import threading
from datetime import datetime, timezone

from . import campaigns
from .storage import get_connection, init_storage

STATE_KEY = "email_auto_continue"
CHECK_MINUTES = 20
MIN_BATCH = 25  # wait until the mailboxes have room for at least this many emails


def _now():
    return datetime.now(timezone.utc).isoformat()


def _load():
    init_storage()
    with get_connection() as con:
        row = con.execute("SELECT value FROM integration_state WHERE key = ?", (STATE_KEY,)).fetchone()
    return json.loads(row["value"]) if row and row["value"] else None


def _save(state):
    with get_connection() as con:
        con.execute(
            "INSERT INTO integration_state (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (STATE_KEY, json.dumps(state), _now()),
        )
        con.commit()
    return state


def status():
    return _load() or {"active": False}


def start(filters, sender, best_only=False, created_by=None, campaign_id=None):
    state = {
        "active": True,
        "filters": campaigns.normalize_filters(filters),
        "sender": sender,
        "best_only": bool(best_only),
        "created_by": created_by,
        "started_at": _now(),
        "campaign_ids": [campaign_id] if campaign_id else [],
        "message": "Sending every day until every mailbox has emailed every lead",
        "checked_at": _now(),
    }
    return _save(state)


def stop(reason="Stopped from the dashboard"):
    state = _load()
    if not state:
        return {"active": False}
    state.update(active=False, message=reason, stopped_at=_now())
    return _save(state)


def tick():
    """Start the next batch when the mailboxes have room -> what happened."""
    state = _load()
    if not state or not state.get("active"):
        return "off"
    if campaigns.active_campaign():
        return "busy"
    planned = campaigns.plan(state["filters"], True, "email", state["sender"], state.get("best_only", False))
    state["checked_at"] = _now()
    waiting = planned["skipped"].get("over_daily_limit", 0)
    if not planned["recipients"] and not waiting:
        state.update(active=False, finished_at=_now(),
                     message="Done: every mailbox has emailed every lead in this list")
        _save(state)
        return "finished"
    if planned["will_send"] < MIN_BATCH and waiting:
        state["message"] = (f"{waiting + planned['will_send']} emails left; waiting for the mailboxes' "
                            "daily limit to free up")
        _save(state)
        return "waiting"
    try:
        created = campaigns.create_campaign(
            state["filters"], True, state.get("created_by"),
            f"Every day · batch {len(state['campaign_ids']) + 1}", "email", state["sender"],
            state.get("best_only", False))
    except campaigns.CampaignError as exc:
        state["message"] = f"Will retry: {exc}"
        _save(state)
        return "error"
    state["campaign_ids"] = state["campaign_ids"] + [created["id"]]
    state["message"] = f"Batch {len(state['campaign_ids'])} sending: {created['total']} emails, {waiting} left after it"
    _save(state)
    return "started"


class AutoContinue:
    """Background thread: one check every CHECK_MINUTES."""

    def __init__(self):
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="email-auto-continue", daemon=True)
        self._thread.start()

    def _run(self):
        self._stop.wait(90)  # let the app and interrupted campaigns settle
        while not self._stop.is_set():
            try:
                tick()
            except Exception:
                pass  # never kill the thread
            self._stop.wait(CHECK_MINUTES * 60)

    def stop(self):
        self._stop.set()
