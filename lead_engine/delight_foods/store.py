"""Delight Foods data (delight.db): leads, page visits, store clicks, social posts, settings."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL DEFAULT 'b2b',          -- b2b | b2c
    persona TEXT,
    business_name TEXT, contact_name TEXT, phone TEXT, email TEXT, city TEXT,
    category TEXT, website TEXT,
    quantity TEXT, occasion TEXT, message TEXT,
    source TEXT,                               -- landing_page | dhampur_engine | import | manual | social
    utm_source TEXT, utm_campaign TEXT, page TEXT,
    external_id TEXT UNIQUE,                   -- e.g. dg:1234 for leads copied from the Dhampur engine
    status TEXT NOT NULL DEFAULT 'new',        -- new | contacted | replied | interested | won | lost
    score INTEGER DEFAULT 0,
    consent INTEGER DEFAULT 0,
    last_contacted_at TEXT, notes TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_leads_persona ON leads(persona, status);

CREATE TABLE IF NOT EXISTS lead_contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    external_id TEXT NOT NULL UNIQUE,
    name TEXT, title TEXT, email TEXT, email_grade TEXT, phone TEXT, linkedin_url TEXT,
    source TEXT NOT NULL DEFAULT 'rocketreach', rank INTEGER DEFAULT 0,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_lead_contacts_lead ON lead_contacts(lead_id, rank DESC);

CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL, channel TEXT, action TEXT, detail TEXT, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                         -- view | click | enquiry | whatsapp
    persona TEXT, product TEXT, source TEXT, campaign TEXT, referrer TEXT, visitor TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_time ON events(created_at, kind);

CREATE TABLE IF NOT EXISTS social_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,                     -- instagram | facebook | pinterest | linkedin | youtube | whatsapp
    persona TEXT, product TEXT, theme TEXT,
    caption TEXT NOT NULL, image_url TEXT, link TEXT, title TEXT,
    scheduled_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',       -- draft | approved | posted | failed | skipped
    remote_id TEXT, remote_url TEXT, error TEXT, posted_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_social_due ON social_posts(status, scheduled_at);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""

STATUSES = ("new", "contacted", "replied", "interested", "won", "lost")
DELIGHT_LEAD_SOURCES = ("landing_page", "shopify_orders", "social", "whatsapp", "manual")


def now():
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def connect():
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript(SCHEMA)


def rows(sql, params=()):
    with connect() as con:
        return [dict(r) for r in con.execute(sql, params)]


def one(sql, params=()):
    found = rows(sql, params)
    return found[0] if found else None


# ------------------------------------------------------------------ settings

def get_setting(key, default=None):
    row = one("SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(row["value"]) if row else default


def set_setting(key, value):
    with connect() as con:
        con.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, json.dumps(value)))


# ------------------------------------------------------------------ leads

LEAD_FIELDS = ("kind", "persona", "business_name", "contact_name", "phone", "email", "city", "category", "website",
               "quantity", "occasion", "message", "source", "utm_source", "utm_campaign", "page", "external_id",
               "status", "score", "consent", "notes")


def score_lead(lead):
    """0-100: how worth a follow-up the lead is."""
    s = 0
    s += 30 if lead.get("phone") else 0
    s += 20 if lead.get("email") else 0
    s += 25 if lead.get("source") in ("landing_page", "social", "whatsapp") else 0  # they came to us
    s += 15 if lead.get("quantity") or lead.get("occasion") else 0
    s += 10 if lead.get("kind") == "b2b" else 0
    return min(s, 100)


def add_lead(**data):
    data = {k: v for k, v in data.items() if k in LEAD_FIELDS and v not in (None, "")}
    data.setdefault("score", score_lead(data))
    stamp = now()
    cols = list(data) + ["created_at", "updated_at"]
    with connect() as con:
        cur = con.execute(
            f"INSERT INTO leads({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
            "ON CONFLICT(external_id) DO NOTHING",
            [*data.values(), stamp, stamp])
        return cur.lastrowid if cur.rowcount else None


def update_lead(lead_id, **data):
    data = {k: v for k, v in data.items() if k in LEAD_FIELDS}
    if not data:
        return
    data["updated_at"] = now()
    with connect() as con:
        con.execute(f"UPDATE leads SET {', '.join(f'{k}=?' for k in data)} WHERE id=?", [*data.values(), lead_id])


def upsert_lead_contact(lead_id, external_id, **data):
    allowed = {"name", "title", "email", "email_grade", "phone", "linkedin_url", "source", "rank"}
    values = {k: v for k, v in data.items() if k in allowed}
    stamp = now()
    with connect() as con:
        existing = con.execute("SELECT id FROM lead_contacts WHERE external_id=?", (external_id,)).fetchone()
        if existing:
            sets = {**values, "updated_at": stamp}
            con.execute(f"UPDATE lead_contacts SET {', '.join(f'{k}=?' for k in sets)} WHERE external_id=?",
                        [*sets.values(), external_id])
            return False
        con.execute("INSERT INTO lead_contacts(lead_id,external_id," + ",".join(values) +
                    ",created_at,updated_at) VALUES(" + ",".join("?" for _ in range(len(values) + 4)) + ")",
                    [lead_id, external_id, *values.values(), stamp, stamp])
        return True


def list_lead_contacts(lead_id):
    return rows("SELECT * FROM lead_contacts WHERE lead_id=? "
                "ORDER BY (email IS NOT NULL AND email!='') DESC, rank DESC, id", (lead_id,))


def sync_shopify_consent(emails):
    active = {str(email).strip().lower() for email in emails if email}
    with connect() as con:
        con.execute("UPDATE leads SET consent=0, updated_at=? WHERE source='shopify_orders' AND consent!=0", (now(),))
        con.executemany("UPDATE leads SET consent=1, updated_at=? WHERE source='shopify_orders' AND LOWER(email)=?",
                        [(now(), email) for email in active])


def log_activity(lead_id, channel, action, detail=""):
    stamp = now()
    with connect() as con:
        con.execute("INSERT INTO activities(lead_id, channel, action, detail, created_at) VALUES(?,?,?,?,?)",
                    (lead_id, channel, action, detail, stamp))
        if action in ("sent", "opened_whatsapp", "opened_email"):
            con.execute("UPDATE leads SET last_contacted_at=?, updated_at=?, "
                        "status=CASE WHEN status='new' THEN 'contacted' ELSE status END WHERE id=?",
                        (stamp, stamp, lead_id))


def list_leads(persona=None, status=None, kind=None, q=None, limit=200, offset=0, source_scope="all"):
    where, params = [], []
    for col, val in (("persona", persona), ("status", status), ("kind", kind)):
        if val:
            where.append(f"{col}=?")
            params.append(val)
    if q:
        where.append("(business_name LIKE ? OR contact_name LIKE ? OR city LIKE ? OR phone LIKE ? OR email LIKE ?)")
        params += [f"%{q}%"] * 5
    if source_scope == "delight":
        where.append(f"source IN ({','.join('?' for _ in DELIGHT_LEAD_SOURCES)})")
        params.extend(DELIGHT_LEAD_SOURCES)
    elif source_scope == "shopify":
        where.append("source='shopify_orders'")
    elif source_scope == "website":
        where.append("source='landing_page'")
    elif source_scope == "fit":  # leads likely to buy Delight Foods products (see fit.py)
        where.append("COALESCE(delight_fit, 0) >= 50")
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = one(f"SELECT COUNT(*) n FROM leads {clause}", params)["n"]
    items = rows(f"SELECT * FROM leads {clause} ORDER BY (source='landing_page') DESC, COALESCE(delight_fit, 0) DESC, score DESC, id DESC "
                 f"LIMIT ? OFFSET ?", [*params, limit, offset])
    return {"total": total, "items": items}


# ------------------------------------------------------------------ events

def track(kind, persona=None, product=None, source=None, campaign=None, referrer=None, visitor=None):
    with connect() as con:
        con.execute("INSERT INTO events(kind, persona, product, source, campaign, referrer, visitor, created_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (kind, persona, product, (source or "direct")[:40], (campaign or "")[:80], (referrer or "")[:200],
                     (visitor or "")[:64], now()))


def traffic(days=30):
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    q = lambda sql: rows(sql, (since,))  # noqa: E731
    totals = {r["kind"]: r["n"] for r in q("SELECT kind, COUNT(*) n FROM events WHERE created_at>=? GROUP BY kind")}
    visitors = q("SELECT COUNT(DISTINCT visitor) n FROM events WHERE created_at>=? AND kind='view'")[0]["n"]
    return {
        "days": days,
        "totals": {k: totals.get(k, 0) for k in ("view", "click", "enquiry", "whatsapp")},
        "visitors": visitors,
        "by_persona": q("SELECT persona, SUM(kind='view') views, SUM(kind='click') clicks, "
                        "SUM(kind='enquiry') enquiries, SUM(kind='whatsapp') whatsapp FROM events "
                        "WHERE created_at>=? GROUP BY persona ORDER BY views DESC"),
        "by_source": q("SELECT source, SUM(kind='view') views, SUM(kind='click') clicks, SUM(kind='enquiry') enquiries "
                       "FROM events WHERE created_at>=? GROUP BY source ORDER BY views DESC LIMIT 12"),
        "top_products": q("SELECT product, COUNT(*) clicks FROM events WHERE created_at>=? AND kind='click' "
                          "AND product IS NOT NULL GROUP BY product ORDER BY clicks DESC LIMIT 10"),
        "daily": q("SELECT substr(created_at,1,10) day, SUM(kind='view') views, SUM(kind='click') clicks, "
                   "SUM(kind='enquiry') enquiries FROM events WHERE created_at>=? GROUP BY day ORDER BY day"),
    }
