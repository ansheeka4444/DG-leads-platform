import sqlite3
from datetime import datetime, timezone

from .config import DB_PATH
from .storage import get_connection


def _now():
    return datetime.now(timezone.utc).isoformat()


def init_whatsapp_storage():
    with get_connection() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS whatsapp_consent (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL UNIQUE,
                consent_status TEXT NOT NULL
                    CHECK (consent_status IN ('OPTED_IN', 'OPTED_OUT')),
                consent_source TEXT NOT NULL,
                consent_evidence TEXT,
                consent_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (lead_id) REFERENCES contact_recovery(id)
                    ON DELETE CASCADE
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS whatsapp_campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_name TEXT NOT NULL,
                image_path TEXT NOT NULL,
                image_sha256 TEXT NOT NULL,
                caption TEXT,
                template_name TEXT,
                template_language TEXT DEFAULT 'en_US',
                status TEXT NOT NULL DEFAULT 'DRAFT',
                mode TEXT NOT NULL DEFAULT 'mock',
                total_recipients INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS whatsapp_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id INTEGER NOT NULL,
                lead_id INTEGER NOT NULL,
                phone TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'QUEUED',
                provider_message_id TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (campaign_id) REFERENCES whatsapp_campaigns(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (lead_id) REFERENCES contact_recovery(id),
                UNIQUE (campaign_id, lead_id)
            )
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_whatsapp_consent_status
            ON whatsapp_consent(consent_status)
        """)

        con.execute("""
            CREATE INDEX IF NOT EXISTS idx_whatsapp_messages_campaign
            ON whatsapp_messages(campaign_id, status)
        """)


def set_lead_consent(lead_id, consent_status, consent_source, consent_evidence=None):
    status = str(consent_status).strip().upper()
    source = str(consent_source or "").strip()

    if status not in ("OPTED_IN", "OPTED_OUT"):
        raise ValueError("Consent must be OPTED_IN or OPTED_OUT")

    if not source:
        raise ValueError("Consent source is required")

    now = _now()

    with get_connection() as con:
        lead = con.execute(
            "SELECT id FROM contact_recovery WHERE id = ?",
            (int(lead_id),),
        ).fetchone()

        if lead is None:
            raise ValueError("Lead not found")

        con.execute("""
            INSERT INTO whatsapp_consent (
                lead_id, consent_status, consent_source,
                consent_evidence, consent_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(lead_id) DO UPDATE SET
                consent_status = excluded.consent_status,
                consent_source = excluded.consent_source,
                consent_evidence = excluded.consent_evidence,
                consent_at = excluded.consent_at,
                updated_at = excluded.updated_at
        """, (
            int(lead_id), status, source,
            consent_evidence, now, now,
        ))


def get_consent_management_leads(limit=500, offset=0):
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))

    with get_connection() as con:
        rows = con.execute("""
            SELECT
                l.id, l.business_name, l.city, l.category, l.phone,
                COALESCE(c.consent_status, 'NOT_RECORDED') AS consent_status,
                c.consent_source, c.consent_evidence, c.consent_at
            FROM contact_recovery l
            LEFT JOIN whatsapp_consent c ON c.lead_id = l.id
            WHERE l.phone IS NOT NULL
              AND TRIM(l.phone) <> ''
            ORDER BY l.business_name COLLATE NOCASE
            LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()

    return [dict(row) for row in rows]


def count_consent_management_leads():
    with get_connection() as con:
        return con.execute("""
            SELECT COUNT(*)
            FROM contact_recovery l
            WHERE l.phone IS NOT NULL
              AND TRIM(l.phone) <> ''
        """).fetchone()[0]


def get_consent_eligible_leads(limit=500, offset=0):
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))

    with get_connection() as con:
        rows = con.execute("""
            SELECT
                l.id, l.business_name, l.city, l.category,
                l.phone, c.consent_source, c.consent_at
            FROM contact_recovery l
            INNER JOIN whatsapp_consent c ON c.lead_id = l.id
            WHERE c.consent_status = 'OPTED_IN'
              AND l.phone IS NOT NULL
              AND TRIM(l.phone) <> ''
            ORDER BY l.business_name COLLATE NOCASE
            LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()

    return [dict(row) for row in rows]


def count_consent_eligible_leads():
    with get_connection() as con:
        return con.execute("""
            SELECT COUNT(*)
            FROM contact_recovery l
            INNER JOIN whatsapp_consent c ON c.lead_id = l.id
            WHERE c.consent_status = 'OPTED_IN'
              AND l.phone IS NOT NULL
              AND TRIM(l.phone) <> ''
        """).fetchone()[0]


def create_campaign(
    campaign_name, image_path, image_sha256,
    caption=None, template_name=None, template_language="en_US",
    mode="mock",
):
    now = _now()

    with get_connection() as con:
        cursor = con.execute("""
            INSERT INTO whatsapp_campaigns (
                campaign_name, image_path, image_sha256, caption,
                template_name, template_language, status, mode, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?)
        """, (
            campaign_name, image_path, image_sha256, caption,
            template_name, template_language, mode, now,
        ))

        return cursor.lastrowid


def get_campaign(campaign_id):
    with get_connection() as con:
        row = con.execute(
            "SELECT * FROM whatsapp_campaigns WHERE id = ?",
            (int(campaign_id),),
        ).fetchone()

    return dict(row) if row else None


def list_campaigns(limit=50):
    limit = max(1, min(int(limit), 200))

    with get_connection() as con:
        rows = con.execute("""
            SELECT * FROM whatsapp_campaigns
            ORDER BY id DESC LIMIT ?
        """, (limit,)).fetchall()

    return [dict(row) for row in rows]


def get_campaign_messages(campaign_id):
    with get_connection() as con:
        rows = con.execute("""
            SELECT m.*, l.business_name
            FROM whatsapp_messages m
            LEFT JOIN contact_recovery l ON l.id = m.lead_id
            WHERE m.campaign_id = ?
            ORDER BY m.id
        """, (int(campaign_id),)).fetchall()

    return [dict(row) for row in rows]

def queue_campaign_recipients(campaign_id, lead_ids):
    campaign_id = int(campaign_id)
    lead_ids = list(dict.fromkeys(int(value) for value in lead_ids))

    if not lead_ids:
        raise ValueError("Select at least one eligible recipient.")

    now = _now()

    with get_connection() as con:
        campaign = con.execute(
            "SELECT id, status FROM whatsapp_campaigns WHERE id = ?",
            (campaign_id,),
        ).fetchone()

        if campaign is None:
            raise ValueError("Campaign not found.")

        if campaign["status"] != "DRAFT":
            raise ValueError("Only draft campaigns can be queued.")

        placeholders = ",".join("?" for _ in lead_ids)

        rows = con.execute(f"""
            SELECT l.id, l.phone
            FROM contact_recovery l
            INNER JOIN whatsapp_consent c ON c.lead_id = l.id
            WHERE c.consent_status = 'OPTED_IN'
              AND l.phone IS NOT NULL
              AND TRIM(l.phone) <> ''
              AND l.id IN ({placeholders})
        """, lead_ids).fetchall()

        eligible = {int(row["id"]): row["phone"] for row in rows}
        ineligible = sorted(set(lead_ids) - set(eligible))

        if ineligible:
            raise ValueError(
                "Some selected leads are missing valid stored OPTED_IN "
                "consent or a phone number. No recipients were queued."
            )

        for lead_id, phone in eligible.items():
            con.execute("""
                INSERT INTO whatsapp_messages (
                    campaign_id, lead_id, phone, status,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, 'QUEUED', ?, ?)
            """, (campaign_id, lead_id, phone, now, now))

        con.execute("""
            UPDATE whatsapp_campaigns
            SET total_recipients = ?, status = 'QUEUED'
            WHERE id = ?
        """, (len(eligible), campaign_id))

    return len(eligible)


def update_campaign_status(campaign_id, status):
    allowed = {
        "DRAFT", "QUEUED", "SENDING", "COMPLETED", "PARTIAL", "FAILED"
    }
    status = str(status).upper()

    if status not in allowed:
        raise ValueError("Invalid campaign status.")

    now = _now()

    with get_connection() as con:
        if status == "SENDING":
            con.execute("""
                UPDATE whatsapp_campaigns
                SET status = ?, started_at = COALESCE(started_at, ?)
                WHERE id = ?
            """, (status, now, int(campaign_id)))
        elif status in ("COMPLETED", "PARTIAL", "FAILED"):
            con.execute("""
                UPDATE whatsapp_campaigns
                SET status = ?, completed_at = ?
                WHERE id = ?
            """, (status, now, int(campaign_id)))
        else:
            con.execute("""
                UPDATE whatsapp_campaigns
                SET status = ?
                WHERE id = ?
            """, (status, int(campaign_id)))


def update_message_status(
    message_id,
    status,
    provider_message_id=None,
    error_message=None,
):
    allowed = {
        "QUEUED", "SENDING", "MOCK_SENT", "SENT",
        "DELIVERED", "READ", "FAILED", "OPTED_OUT",
    }
    status = str(status).upper()

    if status not in allowed:
        raise ValueError("Invalid message status.")

    with get_connection() as con:
        con.execute("""
            UPDATE whatsapp_messages
            SET status = ?,
                provider_message_id = COALESCE(?, provider_message_id),
                error_message = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            status,
            provider_message_id,
            error_message,
            _now(),
            int(message_id),
        ))


def get_queued_campaign_messages(campaign_id):
    with get_connection() as con:
        rows = con.execute("""
            SELECT
                m.id AS message_id,
                m.lead_id,
                m.phone,
                m.status,
                l.business_name
            FROM whatsapp_messages m
            INNER JOIN contact_recovery l ON l.id = m.lead_id
            INNER JOIN whatsapp_consent c ON c.lead_id = m.lead_id
            WHERE m.campaign_id = ?
              AND m.status = 'QUEUED'
              AND c.consent_status = 'OPTED_IN'
            ORDER BY m.id
        """, (int(campaign_id),)).fetchall()

    return [dict(row) for row in rows]
