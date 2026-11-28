import csv
from openpyxl import load_workbook

from lead_engine import export, storage


def test_export_leads_csv(tmp_path, monkeypatch):
    leads = [
        {
            "id": 1,
            "business_name": "Test Bakery",
            "city": "Delhi",
            "category": "Bakery",
            "score": 80,
            "contact_source_urls": ["https://example.com"],
            "social_links": [],
        }
    ]

    monkeypatch.setattr(export, "_get_all_leads", lambda **kwargs: leads)

    output = tmp_path / "leads.csv"
    result = export.export_leads_csv(output)

    assert result["exported_count"] == 1

    with output.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))

    assert len(rows) == 1
    assert rows[0]["business_name"] == "Test Bakery"
    assert rows[0]["city"] == "Delhi"


def test_export_leads_excel_has_two_sheets(tmp_path, monkeypatch):
    leads = [
        {
            "id": 1,
            "business_name": "Test Bakery",
            "city": "Delhi",
            "category": "Bakery",
            "score": 80,
            "contact_source_urls": [],
            "social_links": [],
        }
    ]

    evidence = [
        {
            "id": 10,
            "lead_id": 1,
            "contact_type": "email",
            "contact_value": "test@example.com",
            "status": "verified",
            "source_url": "https://example.com",
            "source_type": "website",
            "source_status": "success",
            "context": "Contact page",
            "created_at": "2026-11-21",
        }
    ]

    monkeypatch.setattr(export, "_get_all_leads", lambda **kwargs: leads)
    monkeypatch.setattr(export, "_get_evidence", lambda ids: evidence)

    output = tmp_path / "leads.xlsx"
    result = export.export_leads_excel(output)

    workbook = load_workbook(output)

    assert result["exported_count"] == 1
    assert result["evidence_count"] == 1
    assert workbook.sheetnames == ["Leads", "Contact Evidence"]
    assert workbook["Leads"]["B2"].value == "Test Bakery"
    assert workbook["Contact Evidence"]["D2"].value == "test@example.com"
    assert workbook["Leads"].auto_filter.ref == "A1:AV2"  # 48 columns incl. size + finder links
    assert workbook["Contact Evidence"].auto_filter.ref == "A1:J2"


def test_export_applies_filters(tmp_path, monkeypatch):
    captured = {}

    def fake_get_all_leads(city=None, category=None, min_score=None):
        captured.update(
            city=city,
            category=category,
            min_score=min_score,
        )
        return []

    monkeypatch.setattr(export, "_get_all_leads", fake_get_all_leads)

    export.export_leads_csv(
        tmp_path / "filtered.csv",
        city="Delhi",
        category="Bakery",
        min_score=60,
    )

    assert captured == {
        "city": "Delhi",
        "category": "Bakery",
        "min_score": 60,
    }


def test_formula_injection_is_prevented():
    assert export._safe_value("=1+1") == "'=1+1"
    assert export._safe_value("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert export._safe_value("Normal Business") == "Normal Business"



def test_get_evidence_batches_large_lead_id_lists(monkeypatch):
    batches = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, query, params):
            batches.append(list(params))
            return self

        def fetchall(self):
            return []

    monkeypatch.setattr(
        export.storage,
        "get_connection",
        lambda: FakeConnection(),
    )

    result = export._get_evidence(list(range(1, 1002)))

    assert result == []
    assert [len(batch) for batch in batches] == [500, 500, 1]
    assert batches[0][0] == 1
    assert batches[-1] == [1001]
