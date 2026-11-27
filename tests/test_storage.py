import sqlite3

from lead_engine.models import Lead
from lead_engine import storage
from lead_engine.whatsapp_storage import init_whatsapp_storage


def setup_test_db(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "test_storage.db")
    storage.init_storage()
    init_whatsapp_storage()


def test_insert_lead_creates_record(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    lead = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        email="info@abc.com",
        website="https://abc.com",
    )

    lead_id = storage.upsert_lead(lead)

    with storage.get_connection() as con:
        row = con.execute(
            "SELECT * FROM contact_recovery WHERE id = ?",
            (lead_id,)
        ).fetchone()

    assert row is not None
    assert row["business_name"] == "ABC Bakery"
    assert row["email"] == "info@abc.com"


def test_upsert_does_not_create_duplicate(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    lead = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
    )

    first_id = storage.upsert_lead(lead)
    second_id = storage.upsert_lead(lead)

    with storage.get_connection() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM contact_recovery"
        ).fetchone()[0]

    assert first_id == second_id
    assert count == 1


def test_upsert_preserves_existing_contacts(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    original = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
        phone="+919876543210",
        email="info@abc.com",
        score=60,
    )
    lead_id = storage.upsert_lead(original)

    updated = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
        phone="",
        email="",
        score=20,
    )
    storage.upsert_lead(updated)

    with storage.get_connection() as con:
        row = con.execute(
            "SELECT phone, email, score FROM contact_recovery WHERE id = ?",
            (lead_id,)
        ).fetchone()

    assert row["phone"] == "+919876543210"
    assert row["email"] == "info@abc.com"
    assert row["score"] == 60


def test_upsert_updates_missing_fields(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    original = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
    )
    lead_id = storage.upsert_lead(original)

    updated = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
        phone="+919876543210",
        email="info@abc.com",
        address="B-35, Aliganj, Lucknow",
        score=75,
    )
    storage.upsert_lead(updated)

    with storage.get_connection() as con:
        row = con.execute(
            "SELECT phone, email, address, score FROM contact_recovery WHERE id = ?",
            (lead_id,)
        ).fetchone()

    assert row["phone"] == "+919876543210"
    assert row["email"] == "info@abc.com"
    assert row["address"] == "B-35, Aliganj, Lucknow"
    assert row["score"] == 75


def test_duplicate_contact_evidence_is_ignored(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    lead = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        website="https://abc.com",
    )
    lead_id = storage.upsert_lead(lead)

    evidence = {
        "contacts": [
            {
                "type": "email",
                "value": "info@abc.com",
                "status": "FOUND",
                "sources": [
                    {
                        "url": "https://abc.com/contact",
                        "type": "HTML",
                        "status": "SUCCESS",
                        "context": "Contact page email",
                    }
                ],
            }
        ]
    }

    first_saved = storage.save_contact_evidence(lead_id, evidence)
    second_saved = storage.save_contact_evidence(lead_id, evidence)

    with storage.get_connection() as con:
        count = con.execute(
            "SELECT COUNT(*) FROM contact_evidence WHERE lead_id = ?",
            (lead_id,)
        ).fetchone()[0]

    assert first_saved == 1
    assert second_saved == 0
    assert count == 1

def test_get_leads_supports_filters_and_pagination(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    storage.upsert_lead(Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        category="bakery",
        score=80,
    ))
    storage.upsert_lead(Lead(
        business_name="XYZ Foods",
        city="Delhi",
        category="food",
        score=40,
    ))
    storage.upsert_lead(Lead(
        business_name="Sweet House",
        city="Lucknow",
        category="confectionery",
        score=60,
    ))

    results = storage.get_leads(city="Lucknow", min_score=50, limit=1)
    assert len(results) == 1
    assert results[0]["business_name"] == "ABC Bakery"
    assert storage.count_leads(city="Lucknow") == 2


def test_get_lead_by_id_returns_record(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    lead = Lead(business_name="ABC Bakery", city="Lucknow")
    lead_id = storage.upsert_lead(lead)

    result = storage.get_lead_by_id(lead_id)

    assert result is not None
    assert result["business_name"] == "ABC Bakery"
    assert storage.get_lead_by_id(9999) is None


def test_get_contact_evidence_returns_saved_sources(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    lead_id = storage.upsert_lead(
        Lead(business_name="ABC Bakery", city="Lucknow")
    )

    storage.save_contact_evidence(lead_id, {
        "contacts": [{
            "type": "email",
            "value": "info@abc.com",
            "status": "FOUND",
            "sources": [{
                "url": "https://abc.com/contact",
                "type": "HTML",
                "status": "SUCCESS",
                "context": "Contact page",
            }],
        }]
    })

    evidence = storage.get_contact_evidence(lead_id)

    assert len(evidence) == 1
    assert evidence[0]["contact_value"] == "info@abc.com"
    assert evidence[0]["status"] == "FOUND"




def test_buyer_fit_fields_are_persisted_and_decoded(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    lead = Lead(
        business_name="ABC Wholesale Foods",
        city="Lucknow",
        buyer_fit_score=85,
        buyer_fit_tier="HIGH",
        buyer_fit_keywords=["wholesale", "food manufacturer"],
        buyer_fit_reasons=["Strong B2B buyer match"],
    )

    lead_id = storage.upsert_lead(lead)

    with storage.get_connection() as con:
        row = con.execute(
            "SELECT buyer_fit_score, buyer_fit_tier, "
            "buyer_fit_keywords, buyer_fit_reasons "
            "FROM contact_recovery WHERE id = ?",
            (lead_id,)
        ).fetchone()

    assert row["buyer_fit_score"] == 85
    assert row["buyer_fit_tier"] == "HIGH"

    listed = storage.get_leads(limit=10)
    detailed = storage.get_lead_by_id(lead_id)

    for result in (listed[0], detailed):
        assert result["buyer_fit_score"] == 85
        assert result["buyer_fit_tier"] == "HIGH"
        assert result["buyer_fit_keywords"] == [
            "wholesale", "food manufacturer"
        ]
        assert result["buyer_fit_reasons"] == [
            "Strong B2B buyer match"
        ]


def test_upsert_updates_buyer_fit_fields(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    original = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        buyer_fit_score=30,
        buyer_fit_tier="LOW",
        buyer_fit_keywords=["bakery"],
        buyer_fit_reasons=["Initial match"],
    )
    lead_id = storage.upsert_lead(original)

    updated = Lead(
        business_name="ABC Bakery",
        city="Lucknow",
        buyer_fit_score=80,
        buyer_fit_tier="HIGH",
        buyer_fit_keywords=["bakery", "bulk supplier"],
        buyer_fit_reasons=["Strong bulk buyer match"],
    )
    storage.upsert_lead(updated)

    result = storage.get_lead_by_id(lead_id)

    assert result["buyer_fit_score"] == 80
    assert result["buyer_fit_tier"] == "HIGH"
    assert result["buyer_fit_keywords"] == ["bakery", "bulk supplier"]
    assert result["buyer_fit_reasons"] == ["Strong bulk buyer match"]



def test_buyer_fit_migration_preserves_legacy_records(tmp_path, monkeypatch):
    legacy_db = tmp_path / "legacy_storage.db"
    monkeypatch.setattr(storage, "DB_PATH", legacy_db)

    with sqlite3.connect(legacy_db) as con:
        con.execute("""
            CREATE TABLE contact_recovery (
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
                created_at TEXT,
                updated_at TEXT,
                UNIQUE(business_name, city, website)
            )
        """)
        con.execute("""
            INSERT INTO contact_recovery (
                business_name, city, email, score
            ) VALUES (?, ?, ?, ?)
        """, ("Legacy Bakery", "Lucknow", "old@example.com", 75))

    storage.init_storage()

    # Running migration again must remain safe.
    storage.init_storage()

    with storage.get_connection() as con:
        row = con.execute(
            "SELECT * FROM contact_recovery WHERE business_name = ?",
            ("Legacy Bakery",)
        ).fetchone()

        columns = {
            item["name"]
            for item in con.execute("PRAGMA table_info(contact_recovery)")
        }

    assert row is not None
    assert row["email"] == "old@example.com"
    assert row["score"] == 75
    assert row["buyer_fit_score"] == 0
    assert row["buyer_fit_tier"] == "LOW"
    assert row["buyer_fit_keywords"] == "[]"
    assert row["buyer_fit_reasons"] == "[]"
    assert {
        "buyer_fit_score",
        "buyer_fit_tier",
        "buyer_fit_keywords",
        "buyer_fit_reasons",
    }.issubset(columns)

def test_upsert_reuses_existing_osm_id_across_cities(tmp_path, monkeypatch):
    setup_test_db(tmp_path, monkeypatch)

    original = Lead(
        business_name="Pizza House",
        city="Itanagar, Arunachal Pradesh, India",
        osm_id="node:987654321",
        phone="",
        email="",
        score=60,
    )

    original_id = storage.upsert_lead(original)

    rediscovered = Lead(
        business_name="Pizza House",
        city="Naharlagun, Arunachal Pradesh, India",
        osm_id="node:987654321",
        phone="+919876543210",
        email="info@pizzahouse.example",
        score=40,
    )

    rediscovered_id = storage.upsert_lead(rediscovered)

    with storage.get_connection() as con:
        rows = con.execute("""
            SELECT id, business_name, city, phone, email, score, osm_id
            FROM contact_recovery
            WHERE osm_id = ?
        """, ("node:987654321",)).fetchall()

    assert original_id == rediscovered_id
    assert len(rows) == 1
    assert rows[0]["id"] == original_id
    assert rows[0]["city"] == "Itanagar, Arunachal Pradesh, India"
    assert rows[0]["phone"] == "+919876543210"
    assert rows[0]["email"] == "info@pizzahouse.example"
    assert rows[0]["score"] == 60

