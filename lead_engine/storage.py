
import json
import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

from .config import DB_PATH
from .audiences import audience_label
from .scoring import as_list, qualify_buyer
from .segments import annotate, register_sql_functions, whatsapp_number
from .size import BIG_MIN_FIT, BIG_THRESHOLD


CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS contact_recovery (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    business_name TEXT NOT NULL,
    city TEXT,
    category TEXT,
    address TEXT,
    phone TEXT,
    email TEXT,
    website TEXT,
    source_name TEXT,
    source_url TEXT,
    osm_id TEXT,
    latitude REAL,
    longitude REAL,
    contact_source_urls TEXT,
    social_links TEXT,
    score INTEGER DEFAULT 0,
    confidence TEXT,
    notes TEXT,
    buyer_fit_score INTEGER DEFAULT 0,
    buyer_fit_tier TEXT DEFAULT 'LOW',
    buyer_fit_keywords TEXT DEFAULT '[]',
    buyer_fit_reasons TEXT DEFAULT '[]',
    created_at TEXT,
    updated_at TEXT,
    UNIQUE(business_name, city, website)
)
"""


CREATE_EVIDENCE_TABLE = """
CREATE TABLE IF NOT EXISTS contact_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL,
    contact_type TEXT NOT NULL,
    contact_value TEXT NOT NULL,
    status TEXT NOT NULL,
    source_url TEXT,
    source_type TEXT,
    source_status TEXT,
    context TEXT,
    created_at TEXT,
    FOREIGN KEY (lead_id)
        REFERENCES contact_recovery(id),
    UNIQUE (
        lead_id,
        contact_type,
        contact_value,
        source_url,
        source_type
    )
)
"""


# Outreach pipeline: one row per approached lead (current state) ...
CREATE_OUTREACH_TABLE = """
CREATE TABLE IF NOT EXISTS lead_outreach (
    lead_id INTEGER PRIMARY KEY REFERENCES contact_recovery(id),
    status TEXT NOT NULL DEFAULT 'TO_APPROACH',
    outcome TEXT,
    contact_person TEXT,
    designation TEXT,
    contact_phone TEXT,
    contact_email TEXT,
    last_channel TEXT,
    approach_count INTEGER NOT NULL DEFAULT 0,
    approached_at TEXT,
    last_contacted_at TEXT,
    responded_at TEXT,
    next_follow_up TEXT,
    created_at TEXT,
    updated_at TEXT
)
"""

# ... and an append-only log of every approach, response and note.
CREATE_ACTIVITY_TABLE = """
CREATE TABLE IF NOT EXISTS lead_activities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES contact_recovery(id),
    activity_type TEXT NOT NULL,
    channel TEXT,
    outcome TEXT,
    notes TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL
)
"""


# Outreach message templates (dashboard edits override code defaults).
CREATE_TEMPLATES_TABLE = """
CREATE TABLE IF NOT EXISTS message_templates (
    audience TEXT PRIMARY KEY,
    email_subject TEXT,
    email_body TEXT,
    whatsapp_body TEXT,
    updated_at TEXT
)
"""

# Every email / message sent (or test-generated) from the dashboard.
CREATE_MESSAGES_TABLE = """
CREATE TABLE IF NOT EXISTS outreach_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES contact_recovery(id),
    channel TEXT NOT NULL,
    audience TEXT,
    recipient TEXT,
    subject TEXT,
    body TEXT,
    status TEXT NOT NULL,
    error TEXT,
    provider_id TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL
)
"""

# Raw inbound enquiries (IndiaMART, website, ads) - also prevents duplicates.
CREATE_INBOUND_TABLE = """
CREATE TABLE IF NOT EXISTS inbound_events (
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    lead_id INTEGER,
    payload TEXT,
    received_at TEXT NOT NULL,
    PRIMARY KEY (source, external_id)
)
"""

# Bulk email campaigns (one click -> every matching lead, paced sending).
CREATE_CAMPAIGNS_TABLE = """
CREATE TABLE IF NOT EXISTS email_campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    filters TEXT,
    recipients TEXT,
    skip_already_emailed INTEGER NOT NULL DEFAULT 1,
    mode TEXT,
    status TEXT NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    sent INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    created_by TEXT,
    created_at TEXT,
    started_at TEXT,
    completed_at TEXT,
    updated_at TEXT
)
"""

CREATE_STATE_TABLE = """
CREATE TABLE IF NOT EXISTS integration_state (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT
)
"""

# Leads that reached us (enquiries) rather than ones we discovered.
INBOUND_SOURCES = (
    "Website", "IndiaMART", "Google Ads", "Meta Ads", "TradeIndia", "JustDial",
    "Amazon", "Phone call", "Exhibition", "Referral", "Inbound", "Other",
)


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(str(DB_PATH), timeout=30)  # wait for other writers (background jobs)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    register_sql_functions(con)

    return con


def init_storage():
    with get_connection() as con:
        con.execute(CREATE_TABLE)
        con.execute(CREATE_EVIDENCE_TABLE)
        con.execute(CREATE_OUTREACH_TABLE)
        con.execute(CREATE_ACTIVITY_TABLE)
        con.execute(CREATE_TEMPLATES_TABLE)
        con.execute(CREATE_MESSAGES_TABLE)
        con.execute(CREATE_INBOUND_TABLE)
        con.execute(CREATE_STATE_TABLE)
        con.execute(CREATE_CAMPAIGNS_TABLE)
        from .rocketreach import CREATE_TABLE as CREATE_DECISION_MAKERS  # used by the source filter

        con.execute(CREATE_DECISION_MAKERS)
        message_columns = {row["name"] for row in con.execute("PRAGMA table_info(outreach_messages)")}
        if "campaign_id" not in message_columns:
            con.execute("ALTER TABLE outreach_messages ADD COLUMN campaign_id INTEGER")
        if "sender" not in message_columns:  # sending mailbox: care / horeca / horeca2
            con.execute("ALTER TABLE outreach_messages ADD COLUMN sender TEXT")
        campaign_columns = {row["name"] for row in con.execute("PRAGMA table_info(email_campaigns)")}
        if "channel" not in campaign_columns:
            con.execute("ALTER TABLE email_campaigns ADD COLUMN channel TEXT NOT NULL DEFAULT 'EMAIL'")
        if "sender" not in campaign_columns:
            con.execute("ALTER TABLE email_campaigns ADD COLUMN sender TEXT NOT NULL DEFAULT 'care'")
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_lead ON outreach_messages(lead_id, created_at)"
        )
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_outreach_status ON lead_outreach(status, outcome)"
        )
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_activities_lead ON lead_activities(lead_id, created_at)"
        )
        # Add buyer-fit columns to databases created by earlier versions.
        existing_columns = {
            row["name"]
            for row in con.execute("PRAGMA table_info(contact_recovery)")
        }

        buyer_fit_migrations = {
            "buyer_fit_score": "INTEGER DEFAULT 0",
            "buyer_fit_tier": "TEXT DEFAULT 'LOW'",
            "buyer_fit_keywords": "TEXT DEFAULT '[]'",
            "buyer_fit_reasons": "TEXT DEFAULT '[]'",
            # Products named on the lead's own website (and Dhampur mentions).
            "web_signals": "TEXT DEFAULT '[]'",
            # 1 = makes products with sugar / jaggery (ingredient buyer).
            "ingredient_user": "INTEGER DEFAULT 0",
            # WhatsApp number published by the business (wa.me link on its site).
            "whatsapp": "TEXT DEFAULT ''",
            # When the website was last read for product signals.
            "web_checked_at": "TEXT",
            # Buyer size ("big leads"), see lead_engine/size.py.
            "branch_count": "INTEGER DEFAULT 1",
            "size_score": "INTEGER DEFAULT 0",
            "size_reasons": "TEXT DEFAULT '[]'",
            # Google Maps popularity (leads found through the Places API).
            "review_count": "INTEGER DEFAULT 0",
            "rating": "REAL",
            # 1 = removed from the dashboard (non-food / junk); restorable.
            "archived": "INTEGER DEFAULT 0",
            "archived_reason": "TEXT",
            # Reply chance (A-D), see lead_engine/lead_quality.py.
            "quality_score": "INTEGER",
            "quality_grade": "TEXT",
            "quality_reasons": "TEXT DEFAULT '[]'",
            # Consumer persona the business serves, see lead_engine/personas.py.
            "persona": "TEXT",
        }

        for column, definition in buyer_fit_migrations.items():
            if column not in existing_columns:
                con.execute(
                    f"ALTER TABLE contact_recovery "
                    f"ADD COLUMN {column} {definition}"
                )


        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_contact_recovery_city
            ON contact_recovery(city)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_contact_recovery_email
            ON contact_recovery(email)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_contact_recovery_phone
            ON contact_recovery(phone)
        """)

        # OSM-id lookups happen on every upsert (bulk imports included).
        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_contact_recovery_osm
            ON contact_recovery(osm_id)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_contact_recovery_ingredient
            ON contact_recovery(ingredient_user, buyer_fit_score)
        """)

        con.execute("CREATE INDEX IF NOT EXISTS idx_messages_recipient ON outreach_messages(recipient)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_messages_sender ON outreach_messages(sender, channel, status)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_contact_recovery_archived ON contact_recovery(archived)")
        # Funnel / portfolio counts read this view so removed leads never count.
        con.execute("CREATE VIEW IF NOT EXISTS active_leads AS "
                    "SELECT * FROM contact_recovery WHERE COALESCE(archived, 0) = 0")

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_contact_recovery_size
            ON contact_recovery(size_score, buyer_fit_score)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_evidence_lead
            ON contact_evidence(lead_id)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_evidence_status
            ON contact_evidence(status)
        """)


def _update_existing_osm_lead(con, values, social_links, now):
    """Update the oldest existing record for an OSM feature."""
    osm_id = (values.get("osm_id") or "").strip()
    if not osm_id:
        return None

    row = con.execute("""
        SELECT id, contact_source_urls, social_links, buyer_fit_score
        FROM contact_recovery
        WHERE osm_id = ?
        ORDER BY id ASC
        LIMIT 1
    """, (osm_id,)).fetchone()

    if row is None:
        return None

    def merge_json_arrays(existing, incoming):
        try:
            old_items = json.loads(existing or "[]")
        except (TypeError, ValueError):
            old_items = []

        merged = list(old_items) if isinstance(old_items, list) else []
        for item in incoming or []:
            if item not in merged:
                merged.append(item)

        return json.dumps(merged, ensure_ascii=False)

    contact_urls = merge_json_arrays(
        row["contact_source_urls"],
        values.get("contact_source_urls", [])
    )
    merged_social_links = merge_json_arrays(
        row["social_links"],
        social_links or []
    )

    old_buyer_score = row["buyer_fit_score"] or 0
    new_buyer_score = values.get("buyer_fit_score", 0) or 0
    use_new_buyer_fit = new_buyer_score >= old_buyer_score

    con.execute("""
        UPDATE contact_recovery
        SET
            category = COALESCE(NULLIF(?, ''), category),
            address = COALESCE(NULLIF(?, ''), address),
            phone = COALESCE(NULLIF(?, ''), phone),
            email = COALESCE(NULLIF(?, ''), email),
            website = COALESCE(NULLIF(?, ''), website),
            source_name = COALESCE(NULLIF(?, ''), source_name),
            source_url = COALESCE(NULLIF(?, ''), source_url),
            latitude = COALESCE(latitude, ?),
            longitude = COALESCE(longitude, ?),
            contact_source_urls = ?,
            social_links = ?,
            score = MAX(COALESCE(score, 0), ?),
            confidence = COALESCE(NULLIF(?, ''), confidence),
            notes = COALESCE(NULLIF(?, ''), notes),
            buyer_fit_score = CASE WHEN ? THEN ? ELSE buyer_fit_score END,
            buyer_fit_tier = CASE WHEN ? THEN ? ELSE buyer_fit_tier END,
            buyer_fit_keywords = CASE WHEN ? THEN ? ELSE buyer_fit_keywords END,
            buyer_fit_reasons = CASE WHEN ? THEN ? ELSE buyer_fit_reasons END,
            updated_at = ?
        WHERE id = ?
    """, (
        values.get("category", ""),
        values.get("address", ""),
        values.get("phone", ""),
        values.get("email", ""),
        values.get("website", ""),
        values.get("source_name", ""),
        values.get("source_url", ""),
        values.get("latitude"),
        values.get("longitude"),
        contact_urls,
        merged_social_links,
        values.get("score", 0),
        values.get("confidence", ""),
        values.get("notes", ""),
        int(use_new_buyer_fit),
        new_buyer_score,
        int(use_new_buyer_fit),
        values.get("buyer_fit_tier", "LOW"),
        int(use_new_buyer_fit),
        json.dumps(values.get("buyer_fit_keywords", []), ensure_ascii=False),
        int(use_new_buyer_fit),
        json.dumps(values.get("buyer_fit_reasons", []), ensure_ascii=False),
        now,
        row["id"]
    ))

    return row["id"]


def _upsert_values(con, values, social_links, now):
    """Insert or merge one lead inside an open transaction; returns its id."""
    existing_osm_id = _update_existing_osm_lead(con, values, social_links, now)
    if existing_osm_id is not None:
        return existing_osm_id

    con.execute("""
        INSERT INTO contact_recovery (
            business_name, city, category, address,
            phone, email, website, source_name,
            source_url, osm_id, latitude, longitude,
            contact_source_urls, social_links,
            score, confidence, notes,
            buyer_fit_score, buyer_fit_tier,
            buyer_fit_keywords, buyer_fit_reasons,
            created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT(business_name, city, website)
        DO UPDATE SET
            category = COALESCE(
                NULLIF(excluded.category, ''),
                contact_recovery.category
            ),
            address = COALESCE(
                NULLIF(excluded.address, ''),
                contact_recovery.address
            ),
            phone = COALESCE(
                NULLIF(excluded.phone, ''),
                contact_recovery.phone
            ),
            email = COALESCE(
                NULLIF(excluded.email, ''),
                contact_recovery.email
            ),
            source_name = COALESCE(
                NULLIF(excluded.source_name, ''),
                contact_recovery.source_name
            ),
            source_url = COALESCE(
                NULLIF(excluded.source_url, ''),
                contact_recovery.source_url
            ),
            osm_id = COALESCE(
                NULLIF(excluded.osm_id, ''),
                contact_recovery.osm_id
            ),
            contact_source_urls = excluded.contact_source_urls,
            social_links = excluded.social_links,
            score = MAX(
                excluded.score,
                contact_recovery.score
            ),
            confidence = excluded.confidence,
            notes = COALESCE(
                NULLIF(excluded.notes, ''),
                contact_recovery.notes
            ),
            buyer_fit_score = excluded.buyer_fit_score,
            buyer_fit_tier = excluded.buyer_fit_tier,
            buyer_fit_keywords = excluded.buyer_fit_keywords,
            buyer_fit_reasons = excluded.buyer_fit_reasons,
            updated_at = excluded.updated_at
    """, (
        values["business_name"],
        values["city"],
        values["category"],
        values["address"],
        values["phone"],
        values["email"],
        values["website"],
        values["source_name"],
        values["source_url"],
        values["osm_id"],
        values["latitude"],
        values["longitude"],
        json.dumps(
            values["contact_source_urls"],
            ensure_ascii=False
        ),
        json.dumps(
            social_links or [],
            ensure_ascii=False
        ),
        values["score"],
        values["confidence"],
        values["notes"],
        values.get("buyer_fit_score", 0),
        values.get("buyer_fit_tier", "LOW"),
        json.dumps(values.get("buyer_fit_keywords", []), ensure_ascii=False),
        json.dumps(values.get("buyer_fit_reasons", []), ensure_ascii=False),
        now,
        now
    ))

    row = con.execute("""
        SELECT id
        FROM contact_recovery
        WHERE business_name = ?
          AND city IS ?
          AND website IS ?
    """, (
        values["business_name"],
        values["city"],
        values["website"]
    )).fetchone()
    return row["id"]


REFRESH_COLUMNS = (
    "id, business_name, category, notes, phone, email, website, source_name, "
    "social_links, web_signals, whatsapp, buyer_fit_score"
)


def refresh_buyer_fit(con, row, web_signals=None, whatsapp="", on_save=False):
    """Re-score one stored lead from its merged row (all signals collected so
    far). Inbound enquiries keep their HIGH buyer-fit; only flags change.

    ``on_save``: callers score a lead before saving it, so its buyer-fit is
    only recomputed when website product signals (which callers don't have)
    exist, and a higher stored buyer-fit wins (like the OSM merge). The
    rescore command (``on_save=False``) recomputes everything.
    Returns the UPDATE parameters, or runs the update when ``con`` is given."""
    signals = as_list(row["web_signals"])
    for signal in web_signals or []:
        if signal not in signals:
            signals.append(signal)
    whatsapp = (row["whatsapp"] or "") or (whatsapp or "")
    fit = qualify_buyer(SimpleNamespace(**{**dict(row), "web_signals": signals}))
    keep = (row["source_name"] or "") in INBOUND_SOURCES or (
        on_save and (not signals or (row["buyer_fit_score"] or 0) > fit["buyer_fit_score"])
    )
    params = (
        json.dumps(signals, ensure_ascii=False),
        whatsapp,
        int(fit["ingredient_user"]),
        int(keep), fit["buyer_fit_score"],
        int(keep), fit["buyer_fit_tier"],
        int(keep), json.dumps(fit["matched_keywords"], ensure_ascii=False),
        int(keep), json.dumps(fit["reasons"], ensure_ascii=False),
        row["id"],
    )
    if con is not None:
        con.execute(REFRESH_SQL, params)
    return params


REFRESH_SQL = """
    UPDATE contact_recovery SET
        web_signals = ?, whatsapp = ?, ingredient_user = ?,
        buyer_fit_score = CASE WHEN ? THEN buyer_fit_score ELSE ? END,
        buyer_fit_tier = CASE WHEN ? THEN buyer_fit_tier ELSE ? END,
        buyer_fit_keywords = CASE WHEN ? THEN buyer_fit_keywords ELSE ? END,
        buyer_fit_reasons = CASE WHEN ? THEN buyer_fit_reasons ELSE ? END
    WHERE id = ?
"""


def _refresh_after_upsert(con, lead_id, values):
    row = con.execute(
        f"SELECT {REFRESH_COLUMNS} FROM contact_recovery WHERE id = ?", (lead_id,)
    ).fetchone()
    if row is not None:
        refresh_buyer_fit(con, row, values.get("web_signals"), values.get("whatsapp"), on_save=True)


def refresh_size_scores():
    """Recompute chain size / big-buyer scores for every lead (a few seconds)."""
    from .size import update_size_scores

    with get_connection() as con:
        return update_size_scores(con)


def upsert_lead(lead, social_links=None):
    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as con:
        con.execute(CREATE_TABLE)
        con.execute("BEGIN IMMEDIATE")
        values = lead.to_dict()
        lead_id = _upsert_values(con, values, social_links, now)
        _refresh_after_upsert(con, lead_id, values)
        con.commit()
        return lead_id


def bulk_upsert_leads(leads, batch_size=1000):
    """Upsert many leads over one connection, committing every batch.

    Returns the database ids in the same order as ``leads``.
    """
    now = datetime.now(timezone.utc).isoformat()
    ids = []

    with get_connection() as con:
        con.execute(CREATE_TABLE)
        for start in range(0, len(leads), batch_size):
            con.execute("BEGIN IMMEDIATE")
            for lead in leads[start:start + batch_size]:
                # Optional per-lead social profile URLs (set by the OSM import).
                values = lead.to_dict()
                lead_id = _upsert_values(con, values, getattr(lead, "social_links", None), now)
                _refresh_after_upsert(con, lead_id, values)
                ids.append(lead_id)
            con.commit()

    return ids


def save_contact_evidence(lead_id, recovery_result):
    """
    Save every recovered contact and its individual source evidence.
    FOUND, REVIEW_REQUIRED and REJECTED remain separate.
    """

    contacts = recovery_result.get("contacts", [])
    now = datetime.now(timezone.utc).isoformat()
    saved = 0

    with get_connection() as con:
        for contact in contacts:

            contact_type = contact.get("type", "")
            contact_value = contact.get("value", "")
            status = contact.get("status", "REVIEW_REQUIRED")

            if not contact_type or not contact_value:
                continue

            sources = contact.get("sources", [])

            # Preserve a contact even if no source details are available.
            if not sources:
                sources = [{}]

            for source in sources:
                con.execute("""
                    INSERT OR IGNORE INTO contact_evidence (
                        lead_id,
                        contact_type,
                        contact_value,
                        status,
                        source_url,
                        source_type,
                        source_status,
                        context,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    lead_id,
                    contact_type,
                    contact_value,
                    status,
                    source.get("url"),
                    source.get("type"),
                    source.get("status"),
                    source.get("context"),
                    now
                ))

                saved += con.execute(
                    "SELECT changes()"
                ).fetchone()[0]

        con.commit()

    return saved

# The next step of every lead in the customer funnel ("Today's actions").
NEXT_STEPS = {
    "reply": ("Replies waiting for an answer",
              "They wrote back and nobody has acted since: call or WhatsApp today, then mark the outcome"),
    "call": ("Call / WhatsApp: emails unanswered",
             "Emailed 2+ times with no reply but there is a phone: a call or WhatsApp gets the answer"),
    "email": ("Follow-up email due", "Emailed once, no reply yet and the follow-up date has come"),
    "first_call": ("Hot leads to call first", "Hot, never contacted and only reachable by phone / WhatsApp"),
}


def next_step_sql(step, prefix="l."):
    """SQL condition for one NEXT_STEPS bucket (the lead table is ``prefix``)."""
    lead = f"{prefix}id"
    out = f"(SELECT {{}} FROM lead_outreach n WHERE n.lead_id = {lead})"
    phone = (f"(COALESCE({prefix}phone, '') <> '' OR COALESCE({prefix}whatsapp, '') <> '' "
             f"OR COALESCE({out.format('n.contact_phone')}, '') <> '')")
    emails = (f"(SELECT COUNT(*) FROM outreach_messages m WHERE m.lead_id = {lead} "
              "AND m.channel = 'EMAIL' AND m.status = 'SENT')")
    due = f"COALESCE({out.format('n.next_follow_up')}, '9999') <= date('now', 'localtime')"
    stage = f"COALESCE({out.format('n.status')}, 'TO_APPROACH')"
    open_outcome = f"COALESCE({out.format('n.outcome')}, '') NOT IN ('NOT_INTERESTED', 'CONVERTED')"
    if step == "reply":
        acted = (f"EXISTS (SELECT 1 FROM lead_activities a WHERE a.lead_id = {lead} "
                 f"AND a.activity_type <> 'RESPONSE' AND a.created_at > {out.format('n.responded_at')})")
        return f"({stage} = 'REVERTED' AND {open_outcome} AND NOT {acted})"
    if step == "call":
        return f"({stage} = 'APPROACHED' AND {due} AND {emails} >= 2 AND {phone})"
    if step == "email":
        mail = (f"(COALESCE({prefix}email, '') <> '' OR COALESCE({out.format('n.contact_email')}, '') <> '')")
        return f"({stage} = 'APPROACHED' AND {due} AND {emails} < 2 AND {mail})"
    if step == "first_call":
        return (f"({stage} = 'TO_APPROACH' AND UPPER(COALESCE({prefix}buyer_fit_tier, '')) = 'HIGH' "
                f"AND COALESCE({prefix}email, '') = '' AND {phone})")
    raise ValueError(f"Unknown next step: {step}")


def _build_filters(
    city=None, category=None, min_score=None,
    segment=None, state=None, city_name=None,
    search=None, min_buyer_fit=None, tier=None, has_contact=None,
    stage=None, outcome=None, reachable=None, audience=None, origin=None,
    ingredient_user=None, big=None, source=None, has_email=None, has_whatsapp=None, archived=None,
    mailbox=None, quality=None, persona=None, next_step=None, prefix="",
):
    """Shared WHERE-clause builder for listing, counting, exports and facets."""
    clauses = []
    params = []

    # Removed (archived) leads only show when asked for explicitly.
    clauses.append(f"COALESCE({prefix}archived, 0) = ?")
    params.append(1 if archived else 0)

    if quality:
        grades = {"best": ("A", "B")}.get(quality.strip().lower(), (quality.strip().upper(),))
        clauses.append(f"{prefix}quality_grade IN ({', '.join('?' for _ in grades)})")
        params.extend(grades)

    if persona:
        if persona == "start_here":  # the kit's six "Start here" personas
            from .personas import PERSONAS

            keys = [k for k, m in PERSONAS.items() if m["priority"] == "Start here"]
        else:
            keys = [persona.strip()]
        clauses.append(f"{prefix}persona IN ({', '.join('?' for _ in keys)})")
        params.extend(keys)

    if mailbox:
        # Emailed from this sending mailbox (directly, or via a shared address).
        clauses.append(
            "EXISTS (SELECT 1 FROM outreach_messages m WHERE m.channel = 'EMAIL' AND m.status = 'SENT' "
            f"AND COALESCE(m.sender, 'care') = ? AND (m.lead_id = {prefix}id OR "
            f"(COALESCE({prefix}email, '') <> '' AND m.recipient = {prefix}email)))"
        )
        params.append(mailbox)

    if city:
        clauses.append(f"{prefix}city LIKE ?")
        params.append(f"%{city.strip()}%")

    if category:
        clauses.append(f"{prefix}category LIKE ?")
        params.append(f"%{category.strip()}%")

    if min_score is not None:
        clauses.append(f"{prefix}score >= ?")
        params.append(int(min_score))

    if min_buyer_fit is not None:
        clauses.append(f"COALESCE({prefix}buyer_fit_score, 0) >= ?")
        params.append(int(min_buyer_fit))

    if tier:
        clauses.append(f"UPPER(COALESCE({prefix}buyer_fit_tier, 'LOW')) = ?")
        params.append(tier.strip().upper())

    if has_contact is not None:
        contact = (
            f"(COALESCE({prefix}phone, '') <> '' OR COALESCE({prefix}email, '') <> '')"
        )
        clauses.append(contact if has_contact else f"NOT {contact}")

    if has_email:
        clauses.append(
            f"(COALESCE({prefix}email, '') LIKE '%@%' OR EXISTS (SELECT 1 FROM lead_outreach o5 "
            f"WHERE o5.lead_id = {prefix}id AND COALESCE(o5.contact_email, '') LIKE '%@%'))"
        )

    if has_whatsapp:
        clauses.append(
            f"(lead_is_mobile({prefix}phone) = 1 OR COALESCE({prefix}whatsapp, '') <> '' OR EXISTS "
            f"(SELECT 1 FROM lead_outreach o6 WHERE o6.lead_id = {prefix}id AND lead_is_mobile(o6.contact_phone) = 1))"
        )

    if source:
        # Separate dashboard sections per lead source.
        source_sql = {
            "google": f"{prefix}source_name = 'Google Maps'",
            "justdial": f"{prefix}source_name IN ('JustDial', 'JustDial list')",
            "indiamart": f"{prefix}source_name IN ('IndiaMART', 'IndiaMART list')",
            "tradeindia": f"{prefix}source_name IN ('TradeIndia', 'TradeIndia list')",
            "website": f"{prefix}source_name IN ('Website', 'Shopify customers list')",
            "imported": f"{prefix}source_name LIKE '% list'",
            "map": f"{prefix}source_name = 'OpenStreetMap'",
            "rocketreach": (f"{prefix}id IN (SELECT lead_id FROM decision_makers)"),
        }.get(source.strip().lower())
        if source_sql:
            clauses.append(f"({source_sql})")

    if big is not None:
        big_sql = (
            f"(COALESCE({prefix}size_score, 0) >= {BIG_THRESHOLD} "
            f"AND COALESCE({prefix}buyer_fit_score, 0) >= {BIG_MIN_FIT})"
        )
        clauses.append(big_sql if big else f"NOT {big_sql}")

    if ingredient_user is not None:
        clauses.append(f"COALESCE({prefix}ingredient_user, 0) = ?")
        params.append(1 if ingredient_user else 0)

    if audience:
        clauses.append(f"lead_audience({prefix}category, {prefix}business_name) = ?")
        params.append(audience.strip())

    if origin in ("inbound", "discovered"):
        marks = ", ".join("?" for _ in INBOUND_SOURCES)
        negate = "" if origin == "inbound" else "NOT "
        clauses.append(f"COALESCE({prefix}source_name, '') {negate}IN ({marks})")
        params.extend(INBOUND_SOURCES)

    if reachable is not None:
        # Approachable = at least one way to reach the business.
        reach = (
            f"(COALESCE({prefix}phone, '') <> '' OR COALESCE({prefix}email, '') <> '' "
            f"OR COALESCE({prefix}website, '') <> '' "
            f"OR COALESCE({prefix}social_links, '[]') NOT IN ('', '[]') "
            f"OR EXISTS (SELECT 1 FROM lead_outreach o4 WHERE o4.lead_id = {prefix}id "
            "AND (COALESCE(o4.contact_phone, '') <> '' OR COALESCE(o4.contact_email, '') <> '')))"
        )
        clauses.append(reach if reachable else f"NOT {reach}")

    if next_step in NEXT_STEPS:
        clauses.append(next_step_sql(next_step, prefix or "contact_recovery."))

    if stage:
        clauses.append(
            f"COALESCE((SELECT o2.status FROM lead_outreach o2 WHERE o2.lead_id = {prefix}id), "
            "'TO_APPROACH') = ?"
        )
        params.append(stage.strip().upper())

    if outcome:
        clauses.append(
            f"(SELECT o3.outcome FROM lead_outreach o3 WHERE o3.lead_id = {prefix}id) = ?"
        )
        params.append(outcome.strip().upper())

    if segment:
        clauses.append(f"lead_segment({prefix}category) = ?")
        params.append(segment.strip().upper())

    if state:
        clauses.append(f"LOWER(lead_state({prefix}city)) = LOWER(?)")
        params.append(state.strip())

    if city_name:
        clauses.append(f"LOWER(lead_city({prefix}city)) = LOWER(?)")
        params.append(city_name.strip())

    if search:
        term = f"%{search.strip()}%"
        clauses.append(
            f"({prefix}business_name LIKE ? OR {prefix}phone LIKE ? "
            f"OR {prefix}email LIKE ? OR {prefix}address LIKE ?)"
        )
        params.extend([term, term, term, term])

    where = (" AND " + " AND ".join(clauses)) if clauses else ""
    return where, params


def _decode_lead(row):
    item = dict(row)
    for field in ("contact_source_urls", "social_links", "buyer_fit_keywords", "buyer_fit_reasons", "web_signals", "size_reasons",
                  "quality_reasons"):
        try:
            item[field] = json.loads(item[field] or "[]")
        except (TypeError, ValueError):
            item[field] = []
    item["ingredient_user"] = bool(item.get("ingredient_user"))
    item["big_buyer"] = (item.get("size_score") or 0) >= BIG_THRESHOLD and (
        item.get("buyer_fit_score") or 0) >= BIG_MIN_FIT
    if "reach_score" in item:
        item["whatsapp_number"] = (
            whatsapp_number(item.get("contact_phone"))
            or whatsapp_number(item.get("whatsapp"))
            or whatsapp_number(item.get("phone"))
        )
        item["reach_channels"] = [
            name for name, present in (
                ("phone", item.get("phone") or item.get("contact_phone")),
                ("whatsapp", item["whatsapp_number"]),
                ("email", item.get("email") or item.get("contact_email")),
                ("decision_maker", item.get("contact_person")),
                ("website", item.get("website")),
                ("social", item.get("social_links")),
            ) if present
        ]
    return annotate(item)


# Reachability (0-100): how many ways we can reach a decision maker.
REACH_SQL = """(
    CASE WHEN COALESCE(l.phone, '') <> '' OR COALESCE(o.contact_phone, '') <> '' THEN 25 ELSE 0 END
  + CASE WHEN lead_is_mobile(l.phone) = 1 OR lead_is_mobile(o.contact_phone) = 1
              OR COALESCE(l.whatsapp, '') <> '' THEN 10 ELSE 0 END
  + CASE WHEN COALESCE(l.email, '') <> '' OR COALESCE(o.contact_email, '') <> '' THEN 25 ELSE 0 END
  + CASE WHEN COALESCE(o.contact_person, '') <> '' THEN 15 ELSE 0 END
  + CASE
        WHEN LOWER(COALESCE(o.designation, '')) GLOB '*purchas*'
          OR LOWER(COALESCE(o.designation, '')) GLOB '*procure*'
          OR LOWER(COALESCE(o.designation, '')) GLOB '*buyer*'
          OR LOWER(COALESCE(o.designation, '')) GLOB '*sourcing*' THEN 15
        WHEN LOWER(COALESCE(o.designation, '')) GLOB '*owner*'
          OR LOWER(COALESCE(o.designation, '')) GLOB '*proprietor*'
          OR LOWER(COALESCE(o.designation, '')) GLOB '*director*'
          OR LOWER(COALESCE(o.designation, '')) GLOB '*partner*' THEN 10
        ELSE 0 END
  + CASE WHEN COALESCE(l.website, '') <> '' THEN 5 ELSE 0 END
  + CASE WHEN COALESCE(l.social_links, '[]') NOT IN ('', '[]') THEN 5 ELSE 0 END
)"""

LEAD_SELECT = f"""
    SELECT
        l.*,
        COALESCE(c.consent_status, 'NOT_RECORDED') AS consent_status,
        COALESCE(o.status, 'TO_APPROACH') AS outreach_status,
        o.outcome AS outreach_outcome,
        o.contact_person, o.designation, o.contact_phone, o.contact_email,
        o.last_channel, COALESCE(o.approach_count, 0) AS approach_count,
        o.last_contacted_at, o.responded_at, o.next_follow_up,
        {REACH_SQL} AS reach_score,
        (SELECT COALESCE(m.sender, 'care') FROM outreach_messages m
          WHERE m.channel = 'EMAIL' AND m.status = 'SENT'
            AND (m.lead_id = l.id OR (COALESCE(l.email, '') <> '' AND m.recipient = l.email))
          ORDER BY m.created_at DESC LIMIT 1) AS emailed_by
    FROM contact_recovery l
    LEFT JOIN whatsapp_consent c ON c.lead_id = l.id
    LEFT JOIN lead_outreach o ON o.lead_id = l.id
"""

SORT_ORDERS = {
    "score": "l.score DESC, l.updated_at DESC, l.id DESC",
    "fit": "COALESCE(l.buyer_fit_score, 0) DESC, l.score DESC, l.id DESC",
    "big": "COALESCE(l.size_score, 0) DESC, COALESCE(l.buyer_fit_score, 0) DESC, l.id DESC",
    # Best next lead to approach: fit 50%, size 30%, reachability 20%,
    # +10 for ingredient users, plus the reply chance (lead_quality).
    "priority": (
        "(COALESCE(l.buyer_fit_score, 0) * 5 + COALESCE(l.size_score, 0) * 3 + reach_score * 2) / 10.0 "
        "+ CASE WHEN COALESCE(l.ingredient_user, 0) = 1 THEN 10 ELSE 0 END "
        "+ COALESCE(l.quality_score, 0) / 3.0 "
        "+ lead_learned_bonus(l.category, l.business_name) DESC, l.id DESC"
    ),
    "reply": "COALESCE(l.quality_score, 0) DESC, COALESCE(l.buyer_fit_score, 0) DESC, l.id DESC",
    "reach": "reach_score DESC, COALESCE(l.buyer_fit_score, 0) DESC, l.id DESC",
    "contacted": "o.last_contacted_at IS NULL, o.last_contacted_at DESC, l.id DESC",
    "followup": "o.next_follow_up IS NULL, o.next_follow_up ASC, COALESCE(l.buyer_fit_score, 0) DESC",
    "recent": "l.updated_at DESC, l.id DESC",
    "name": "l.business_name COLLATE NOCASE ASC, l.id ASC",
}


def _persona_rank_sql():
    """Kit priority as SQL: Start here 0, Later 1, Caution 2, no persona 3."""
    from .personas import PERSONAS, PRIORITY_ORDER

    cases = " ".join(f"WHEN '{key}' THEN {PRIORITY_ORDER.get(meta['priority'], 3)}" for key, meta in PERSONAS.items())
    return f"CASE l.persona {cases} ELSE 3 END"


# Start-here personas first (the kit's launch audiences), hottest first within each group.
SORT_ORDERS["persona"] = f"{_persona_rank_sql()} ASC, " + SORT_ORDERS["fit"]


def get_leads(limit=100, offset=0, city=None, category=None, min_score=None, sort="score", **filters):
    """Return paginated leads with optional filters.

    Extra keyword filters: segment, state, city_name, search, min_buyer_fit,
    tier, has_contact, stage, outcome. ``sort`` is one of SORT_ORDERS.
    """
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))

    where, params = _build_filters(
        city=city, category=category, min_score=min_score,
        prefix="l.", **filters,
    )

    query = f"""
        {LEAD_SELECT}
        WHERE 1=1 {where}
        ORDER BY {SORT_ORDERS.get(sort, SORT_ORDERS["score"])}
        LIMIT ? OFFSET ?
    """
    params.extend([limit, offset])

    with get_connection() as con:
        rows = con.execute(query, params).fetchall()

    return [_decode_lead(row) for row in rows]


def count_leads(city=None, category=None, min_score=None, **filters):
    """Count leads using the same filters as get_leads."""
    where, params = _build_filters(
        city=city, category=category, min_score=min_score, **filters,
    )
    query = f"SELECT COUNT(*) FROM contact_recovery WHERE 1=1 {where}"

    with get_connection() as con:
        return con.execute(query, params).fetchone()[0]


def get_lead_facets(segment=None, state=None, city_name=None, **filters):
    """
    Aggregated counts that drive the dashboard filters.

    Each facet ignores its own selection so the user can still see (and
    switch to) sibling options: segment counts ignore the segment filter,
    state counts ignore state+city, city counts ignore city.
    """
    def run(sql, where_kwargs):
        where, params = _build_filters(**where_kwargs)
        return con.execute(sql.format(where=where), params).fetchall()

    base = dict(filters)

    with get_connection() as con:
        segment_rows = run(
            """
            SELECT lead_segment(category) AS segment,
                   COUNT(*) AS total,
                   SUM(CASE WHEN COALESCE(phone,'') <> '' OR COALESCE(email,'') <> ''
                            THEN 1 ELSE 0 END) AS with_contact,
                   SUM(CASE WHEN UPPER(COALESCE(buyer_fit_tier,'')) = 'HIGH'
                            THEN 1 ELSE 0 END) AS high_fit,
                   SUM(CASE WHEN UPPER(COALESCE(buyer_fit_tier,'')) = 'MEDIUM'
                            THEN 1 ELSE 0 END) AS medium_fit,
                   SUM(CASE WHEN lead_is_mobile(phone) = 1 OR COALESCE(whatsapp, '') <> ''
                            THEN 1 ELSE 0 END) AS with_whatsapp,
                   SUM(COALESCE(ingredient_user, 0)) AS ingredient_users,
                   SUM(CASE WHEN COALESCE(size_score, 0) >= 40 AND COALESCE(buyer_fit_score, 0) >= 35
                            THEN 1 ELSE 0 END) AS big_buyers
            FROM contact_recovery WHERE 1=1 {where}
            GROUP BY segment
            """,
            {**base, "state": state, "city_name": city_name},
        )

        state_rows = run(
            """
            SELECT lead_state(city) AS state, COUNT(*) AS total
            FROM contact_recovery WHERE 1=1 {where}
            GROUP BY state ORDER BY total DESC, state
            """,
            {**base, "segment": segment},
        )

        city_rows = run(
            """
            SELECT lead_city(city) AS city, lead_state(city) AS state,
                   COUNT(*) AS total
            FROM contact_recovery WHERE 1=1 {where}
            GROUP BY city, state ORDER BY total DESC, city
            """,
            {**base, "segment": segment, "state": state},
        )

        audience_rows = run(
            """
            SELECT lead_audience(category, business_name) AS audience, COUNT(*) AS total
            FROM contact_recovery WHERE 1=1 {where}
            GROUP BY audience ORDER BY total DESC
            """,
            {**{k: v for k, v in base.items() if k != "audience"},
             "segment": segment, "state": state, "city_name": city_name},
        )

        persona_rows = run(
            """
            SELECT persona, COUNT(*) AS total
            FROM contact_recovery WHERE 1=1 {where}
            GROUP BY persona ORDER BY total DESC
            """,
            {**{k: v for k, v in base.items() if k != "persona"},
             "segment": segment, "state": state, "city_name": city_name},
        )

        category_rows = run(
            """
            SELECT category, lead_segment(category) AS segment, COUNT(*) AS total
            FROM contact_recovery WHERE 1=1 {where}
            GROUP BY category ORDER BY total DESC
            """,
            {**base, "segment": segment, "state": state, "city_name": city_name},
        )

    segments = {
        name: {"total": 0, "with_contact": 0, "high_fit": 0, "medium_fit": 0, "with_whatsapp": 0,
               "ingredient_users": 0, "big_buyers": 0}
        for name in ("B2B", "B2C")
    }
    for row in segment_rows:
        segments[row["segment"]] = {
            "total": row["total"],
            "with_contact": row["with_contact"] or 0,
            "high_fit": row["high_fit"] or 0,
            "medium_fit": row["medium_fit"] or 0,
            "with_whatsapp": row["with_whatsapp"] or 0,
            "ingredient_users": row["ingredient_users"] or 0,
            "big_buyers": row["big_buyers"] or 0,
        }

    return {
        "segments": segments,
        "states": [
            {"name": r["state"], "total": r["total"]}
            for r in state_rows if r["state"]
        ],
        "cities": [
            {"name": r["city"], "state": r["state"], "total": r["total"]}
            for r in city_rows if r["city"]
        ],
        "categories": [
            {"name": r["category"], "segment": r["segment"], "total": r["total"]}
            for r in category_rows if r["category"]
        ],
        "audiences": [
            {"name": r["audience"], "label": audience_label(r["audience"]), "total": r["total"]}
            for r in audience_rows
        ],
        "personas": _persona_facets(persona_rows),
    }


def _persona_facets(rows):
    from .personas import PERSONAS

    counts = {r["persona"]: r["total"] for r in rows if r["persona"]}
    return [{"name": key, "label": meta["label"], "num": meta["num"], "priority": meta["priority"],
             "cluster": meta["cluster"], "total": counts.get(key, 0)} for key, meta in PERSONAS.items()]


def get_lead_by_id(lead_id):
    """Return one lead by database ID."""
    with get_connection() as con:
        row = con.execute(
            f"{LEAD_SELECT} WHERE l.id = ?",
            (int(lead_id),)
        ).fetchone()

    if row is None:
        return None

    return _decode_lead(row)


def get_contact_evidence(lead_id):
    """Return all source evidence associated with a lead."""
    with get_connection() as con:
        rows = con.execute(
            """
            SELECT *
            FROM contact_evidence
            WHERE lead_id = ?
            ORDER BY id DESC
            """,
            (int(lead_id),)
        ).fetchall()

    return [dict(row) for row in rows]



# ------------------------------------------------------------ removed leads

KEEP_CATEGORIES = ("mall", "marketplace", "milk_collection")


def archive_junk():
    """Remove (archive) leads that are not Dhampur Green buyers: buyer-fit 0
    (non-food shops, parking, ATMs, temples ...). Website / IndiaMART enquiries
    and leads that are interested or ordered are never removed. Returns count."""
    init_storage()
    marks = ", ".join("?" for _ in INBOUND_SOURCES)
    keep = ", ".join("?" for _ in KEEP_CATEGORIES)
    with get_connection() as con:
        cur = con.execute(
            f"""
            UPDATE contact_recovery SET archived = 1,
                archived_reason = 'Not a food / sweetener buyer (buyer fit 0)'
            WHERE COALESCE(archived, 0) = 0 AND COALESCE(buyer_fit_score, 0) = 0
              AND COALESCE(source_name, '') NOT IN ({marks})
              AND COALESCE(category, '') NOT IN ({keep})
              AND id NOT IN (SELECT lead_id FROM lead_outreach WHERE outcome IN ('INTERESTED', 'CONVERTED'))
            """,
            (*INBOUND_SOURCES, *KEEP_CATEGORIES),
        )
        con.commit()
        return cur.rowcount


def set_archived(lead_id, archived=True, reason=None):
    """Remove one lead from the dashboard, or restore it."""
    init_storage()
    with get_connection() as con:
        con.execute(
            "UPDATE contact_recovery SET archived = ?, archived_reason = ? WHERE id = ?",
            (1 if archived else 0, (reason or "Removed from the dashboard") if archived else None, int(lead_id)),
        )
        con.commit()
