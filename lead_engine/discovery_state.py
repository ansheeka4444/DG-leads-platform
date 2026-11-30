import json
import sqlite3

from datetime import datetime, timezone

from .config import DB_PATH


CREATE_DISCOVERY_RUNS = """
CREATE TABLE IF NOT EXISTS discovery_location_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    location TEXT NOT NULL,
    categories TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'PENDING',

    discovered_count INTEGER DEFAULT 0,

    started_at TEXT,
    completed_at TEXT,

    error_message TEXT,

    updated_at TEXT NOT NULL,

    UNIQUE(location, categories)
);
"""


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(str(DB_PATH), timeout=30)  # wait for other writers (background jobs)
    con.row_factory = sqlite3.Row

    return con


def init_discovery_state():
    with get_connection() as con:
        con.execute(CREATE_DISCOVERY_RUNS)

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_discovery_run_status
            ON discovery_location_runs(status)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_discovery_run_location
            ON discovery_location_runs(location)
        """)

        con.commit()


def normalize_categories(categories):
    return json.dumps(
        sorted(set(categories)),
        ensure_ascii=False
    )


def mark_started(location, categories):
    category_key = normalize_categories(categories)
    now = now_utc()

    with get_connection() as con:
        con.execute(CREATE_DISCOVERY_RUNS)

        con.execute("""
            INSERT INTO discovery_location_runs (
                location,
                categories,
                status,
                started_at,
                completed_at,
                error_message,
                updated_at
            )
            VALUES (?, ?, 'RUNNING', ?, NULL, NULL, ?)

            ON CONFLICT(location, categories)
            DO UPDATE SET
                status = 'RUNNING',
                started_at = excluded.started_at,
                completed_at = NULL,
                error_message = NULL,
                updated_at = excluded.updated_at
        """, (
            location,
            category_key,
            now,
            now
        ))

        con.commit()


def mark_completed(location, categories, discovered_count):
    category_key = normalize_categories(categories)
    now = now_utc()

    with get_connection() as con:
        con.execute("""
            UPDATE discovery_location_runs
            SET status = 'COMPLETED',
                discovered_count = ?,
                completed_at = ?,
                error_message = NULL,
                updated_at = ?
            WHERE location = ?
              AND categories = ?
        """, (
            discovered_count,
            now,
            now,
            location,
            category_key
        ))

        con.commit()


def mark_failed(location, categories, error_message):
    category_key = normalize_categories(categories)
    now = now_utc()

    with get_connection() as con:
        con.execute("""
            UPDATE discovery_location_runs
            SET status = 'FAILED',
                error_message = ?,
                completed_at = ?,
                updated_at = ?
            WHERE location = ?
              AND categories = ?
        """, (
            str(error_message)[:1000],
            now,
            now,
            location,
            category_key
        ))

        con.commit()


def get_run_status(location, categories):
    category_key = normalize_categories(categories)

    with get_connection() as con:
        row = con.execute("""
            SELECT *
            FROM discovery_location_runs
            WHERE location = ?
              AND categories = ?
        """, (
            location,
            category_key
        )).fetchone()

        return dict(row) if row else None


def get_run_summary():
    init_discovery_state()

    with get_connection() as con:
        rows = con.execute("""
            SELECT status, COUNT(*) AS total
            FROM discovery_location_runs
            GROUP BY status
        """).fetchall()

        return {
            row["status"]: row["total"]
            for row in rows
        }


def get_completed_locations(categories):
    category_key = normalize_categories(categories)

    with get_connection() as con:
        rows = con.execute("""
            SELECT location
            FROM discovery_location_runs
            WHERE categories = ?
              AND status = 'COMPLETED'
        """, (category_key,)).fetchall()

        return {row["location"] for row in rows}
# ---------------------------------------------------------
# Persistent discovery job tracking for the FastAPI layer
# ---------------------------------------------------------

CREATE_DISCOVERY_JOBS = """
CREATE TABLE IF NOT EXISTS discovery_jobs (
    job_id TEXT PRIMARY KEY,
    state TEXT,
    batch_size INTEGER NOT NULL,
    batch_index INTEGER NOT NULL,
    total_locations INTEGER NOT NULL DEFAULT 0,
    processed_locations INTEGER NOT NULL DEFAULT 0,
    skipped_locations INTEGER NOT NULL DEFAULT 0,
    discovered_count INTEGER NOT NULL DEFAULT 0,
    saved_count INTEGER NOT NULL DEFAULT 0,
    evidence_count INTEGER NOT NULL DEFAULT 0,
    failed_locations TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'PENDING',
    error_message TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    updated_at TEXT NOT NULL
);
"""


def _ensure_discovery_jobs():
    with get_connection() as con:
        con.execute(CREATE_DISCOVERY_JOBS)
        con.commit()


def create_discovery_job(state, batch_size, batch_index, total_locations):
    import uuid

    _ensure_discovery_jobs()

    job_id = uuid.uuid4().hex
    now = now_utc()

    with get_connection() as con:
        con.execute("""
            INSERT INTO discovery_jobs (
                job_id, state, batch_size, batch_index,
                total_locations, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?)
        """, (
            job_id, state, batch_size, batch_index,
            total_locations, now, now
        ))
        con.commit()

    return job_id


def update_discovery_job(job_id, **updates):
    _ensure_discovery_jobs()

    allowed = {
        "status",
        "processed_locations",
        "skipped_locations",
        "discovered_count",
        "saved_count",
        "evidence_count",
        "failed_locations",
        "error_message",
    }

    values = {}

    for key, value in updates.items():
        if key not in allowed:
            raise ValueError(f"Unsupported discovery job field: {key}")

        if key == "failed_locations":
            value = json.dumps(value or [], ensure_ascii=False)
        elif key == "error_message" and value is not None:
            value = str(value)[:2000]

        values[key] = value

    if not values:
        return

    now = now_utc()
    assignments = [f"{key} = ?" for key in values]
    parameters = list(values.values())

    if values.get("status") == "RUNNING":
        assignments.append("started_at = COALESCE(started_at, ?)")
        parameters.append(now)

    if values.get("status") in {"COMPLETED", "FAILED", "CANCELLED"}:
        assignments.append("completed_at = ?")
        parameters.append(now)

    assignments.append("updated_at = ?")
    parameters.extend([now, job_id])

    with get_connection() as con:
        cursor = con.execute(
            f"UPDATE discovery_jobs SET {', '.join(assignments)} WHERE job_id = ?",
            parameters,
        )
        con.commit()

        if cursor.rowcount == 0:
            raise ValueError(f"Discovery job not found: {job_id}")


def get_discovery_job(job_id):
    _ensure_discovery_jobs()

    with get_connection() as con:
        row = con.execute(
            "SELECT * FROM discovery_jobs WHERE job_id = ?",
            (job_id,),
        ).fetchone()

    if row is None:
        return None

    result = dict(row)

    try:
        result["failed_locations"] = json.loads(
            result.get("failed_locations") or "[]"
        )
    except (TypeError, json.JSONDecodeError):
        result["failed_locations"] = []

    return result



def list_discovery_jobs(limit=10):
    """Most recent discovery jobs first."""
    _ensure_discovery_jobs()

    with get_connection() as con:
        rows = con.execute(
            "SELECT * FROM discovery_jobs ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()

    jobs = []
    for row in rows:
        item = dict(row)
        try:
            item["failed_locations"] = json.loads(item.get("failed_locations") or "[]")
        except (TypeError, json.JSONDecodeError):
            item["failed_locations"] = []
        jobs.append(item)
    return jobs



def mark_interrupted_jobs():
    """Jobs left RUNNING / PENDING by a dashboard restart can never finish
    (they ran inside the old server process): close them so new jobs can start."""
    _ensure_discovery_jobs()
    from datetime import datetime, timezone

    with get_connection() as con:
        cur = con.execute(
            "UPDATE discovery_jobs SET status = 'INTERRUPTED', "
            "error_message = 'Stopped because the dashboard restarted. Start it again; finished work is kept.', "
            "completed_at = ?, updated_at = ? WHERE status IN ('RUNNING', 'PENDING')",
            (datetime.now(timezone.utc).isoformat(),) * 2,
        )
        con.commit()
        return cur.rowcount


def cancel_job(job_id):
    """Close a stalled job (its worker is gone) so it stops blocking new jobs."""
    _ensure_discovery_jobs()
    from datetime import datetime, timezone

    with get_connection() as con:
        cur = con.execute(
            "UPDATE discovery_jobs SET status = 'CANCELLED', error_message = 'Stopped from the dashboard', "
            "completed_at = ?, updated_at = ? WHERE job_id = ? AND status IN ('RUNNING', 'PENDING')",
            (datetime.now(timezone.utc).isoformat(), datetime.now(timezone.utc).isoformat(), job_id),
        )
        con.commit()
        return cur.rowcount
