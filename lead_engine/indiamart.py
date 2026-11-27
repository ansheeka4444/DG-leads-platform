"""
IndiaMART Lead Manager (CRM) pull integration.

Pulls the enquiries and purchased buy-leads that IndiaMART delivers to the
Dhampur Green seller account, using the account's CRM key:
IndiaMART seller panel -> Lead Manager -> Import/Export leads -> CRM API key.

Set INDIAMART_CRM_KEY in .env. The API allows one call every 5 minutes and
a window of at most 7 days per call; both limits are respected here. The
dashboard syncs every INDIAMART_SYNC_MINUTES (default 15) while running.
"""

import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

from .inbound import ingest
from .storage import get_connection, init_storage


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

API_URL = "https://mapi.indiamart.com/wservce/crm/crmListing/v2/"
IST = timezone(timedelta(hours=5, minutes=30))
MIN_INTERVAL = timedelta(minutes=5)
MAX_WINDOW = timedelta(days=7)
FIRST_LOOKBACK = timedelta(days=7)
TIME_FORMAT = "%d-%b-%Y %H:%M:%S"

_lock = threading.Lock()


def crm_key():
    return os.getenv("INDIAMART_CRM_KEY", "").strip()


def sync_minutes():
    try:
        return max(5, int(os.getenv("INDIAMART_SYNC_MINUTES", "15")))
    except ValueError:
        return 15


def _get_state(key):
    init_storage()
    with get_connection() as con:
        row = con.execute("SELECT value FROM integration_state WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def _set_state(key, value):
    with get_connection() as con:
        con.execute(
            "INSERT INTO integration_state (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, datetime.now(timezone.utc).isoformat()),
        )
        con.commit()


def _parse_time(value):
    return datetime.fromisoformat(value) if value else None


def fetch_window(start, end, key=None):
    """One API call. Returns the list of lead rows (empty when IndiaMART has none)."""
    response = requests.get(
        API_URL,
        params={
            "glusr_crm_key": key or crm_key(),
            "start_time": start.astimezone(IST).strftime(TIME_FORMAT),
            "end_time": end.astimezone(IST).strftime(TIME_FORMAT),
        },
        timeout=40,
    )
    response.raise_for_status()
    data = response.json()
    code = int(data.get("CODE") or 0)
    message = str(data.get("MESSAGE") or "")
    if code == 200:
        return data.get("RESPONSE") or []
    if code == 204 or "no lead" in message.lower():
        return []
    raise RuntimeError(f"IndiaMART API error {code}: {message or data.get('STATUS')}")


def sync(now=None, force=False):
    """Pull new IndiaMART leads since the last successful sync."""
    key = crm_key()
    if not key:
        return {"status": "NOT_CONFIGURED", "message": "Add INDIAMART_CRM_KEY to .env to enable IndiaMART sync"}

    with _lock:
        now = now or datetime.now(timezone.utc)
        last_call = _parse_time(_get_state("indiamart_last_call"))
        if last_call and now - last_call < MIN_INTERVAL and not force:
            wait = MIN_INTERVAL - (now - last_call)
            return {"status": "WAIT", "message": f"IndiaMART allows one sync every 5 minutes; retry in {int(wait.total_seconds() // 60) + 1} min"}

        start = _parse_time(_get_state("indiamart_last_end")) or now - FIRST_LOOKBACK
        totals = {"received": 0, "created": 0, "merged": 0, "duplicates": 0, "errors": []}
        try:
            while start < now:
                end = min(start + MAX_WINDOW, now)
                _set_state("indiamart_last_call", now.isoformat())
                rows = fetch_window(start, end, key)
                result = ingest({"RESPONSE": rows}, default_source="IndiaMART") if rows else None
                if result:
                    for field in ("received", "created", "merged", "duplicates"):
                        totals[field] += result[field]
                    totals["errors"] += result["errors"]
                _set_state("indiamart_last_end", end.isoformat())
                start = end
        except Exception as exc:
            summary = {"status": "FAILED", "message": f"{type(exc).__name__}: {exc}", **totals}
            _set_state("indiamart_last_result", json.dumps({**summary, "at": now.isoformat()}))
            return summary

        summary = {
            "status": "OK",
            "message": f"{totals['created']} new, {totals['merged']} merged, {totals['duplicates']} already imported",
            **totals,
        }
        _set_state("indiamart_last_result", json.dumps({**summary, "at": now.isoformat()}))
        return summary


def status():
    last = _get_state("indiamart_last_result")
    return {
        "configured": bool(crm_key()),
        "sync_minutes": sync_minutes(),
        "last_synced_until": _get_state("indiamart_last_end"),
        "last_result": json.loads(last) if last else None,
    }


class AutoSync:
    """Background thread that syncs IndiaMART periodically while the API runs."""

    def __init__(self):
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if not crm_key() or self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="indiamart-sync", daemon=True)
        self._thread.start()

    def _run(self):
        self._stop.wait(30)  # let the app finish starting
        while not self._stop.is_set():
            try:
                sync()
            except Exception:
                pass  # recorded in last_result where possible; never kill the thread
            self._stop.wait(sync_minutes() * 60)

    def stop(self):
        self._stop.set()
