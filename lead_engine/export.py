import csv
import json
from pathlib import Path

from urllib.parse import quote, quote_plus

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import storage


LEAD_FIELDS = [
    "id", "business_name", "segment", "city_name", "state_name",
    "city", "category", "address",
    "phone", "email", "website", "source_name", "source_url",
    "osm_id", "latitude", "longitude", "contact_source_urls",
    "social_links", "score", "confidence",
    "buyer_fit_score", "buyer_fit_tier",
    "buyer_fit_keywords", "buyer_fit_reasons",
    "notes", "created_at", "updated_at",
    "outreach_status", "outreach_outcome", "reach_score",
    "contact_person", "designation", "contact_phone", "contact_email",
    "last_contacted_at", "next_follow_up",
    # Better / bigger leads
    "whatsapp_number", "ingredient_user", "big_buyer", "size_score", "branch_count",
    "review_count", "size_reasons", "web_signals",
    # One-click finders for the sales team (open in your own logged-in browser)
    "linkedin_people_search", "linkedin_company_search", "justdial_search", "indiamart_search",
]

EVIDENCE_FIELDS = [
    "id", "lead_id", "contact_type", "contact_value",
    "status", "source_url", "source_type", "source_status",
    "context", "created_at",
]


def _safe_value(value):
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False)

    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value

    return value


def finder_links(lead):
    """Search links to find the decision maker / listing on each platform."""
    name = (lead.get("business_name") or "").strip()
    city = (lead.get("city_name") or "").strip()
    if not name:
        return {}
    where = f"{name} {city}".strip()
    return {
        "linkedin_people_search": f"https://www.linkedin.com/search/results/people/?keywords={quote_plus(where)}",
        "linkedin_company_search": f"https://www.linkedin.com/search/results/companies/?keywords={quote_plus(name)}",
        "justdial_search": f"https://www.justdial.com/{quote(city or 'India')}/{quote(name.replace(' ', '-'))}",
        "indiamart_search": f"https://dir.indiamart.com/search.mp?ss={quote_plus(where)}",
    }


def _get_all_leads(city=None, category=None, min_score=None, **filters):
    leads = []
    offset = 0
    filters.setdefault("sort", "priority")  # best leads at the top of the sheet

    while True:
        batch = storage.get_leads(
            limit=500,
            offset=offset,
            city=city,
            category=category,
            min_score=min_score,
            **filters,
        )

        for lead in batch:
            lead.update(finder_links(lead))
        leads.extend(batch)

        if len(batch) < 500:
            break

        offset += 500

    return leads


def _get_evidence(lead_ids):
    if not lead_ids:
        return []

    evidence = []

    with storage.get_connection() as con:
        for start in range(0, len(lead_ids), 500):
            batch_ids = lead_ids[start:start + 500]
            placeholders = ",".join("?" for _ in batch_ids)

            rows = con.execute(
                f"""
                SELECT *
                FROM contact_evidence
                WHERE lead_id IN ({placeholders})
                ORDER BY lead_id, id DESC
                """,
                batch_ids,
            ).fetchall()

            evidence.extend(dict(row) for row in rows)

    return evidence


def export_leads_csv(
    output_path,
    city=None,
    category=None,
    min_score=None,
    **filters,
):
    """Export all matching leads to an Excel-compatible UTF-8 CSV."""
    leads = _get_all_leads(city=city, category=category, min_score=min_score, **filters)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=LEAD_FIELDS,
            extrasaction="ignore",
        )
        writer.writeheader()

        for lead in leads:
            writer.writerow({
                field: _safe_value(lead.get(field))
                for field in LEAD_FIELDS
            })

    return {
        "path": str(output_path.resolve()),
        "exported_count": len(leads),
        "format": "csv",
    }


def export_leads_excel(
    output_path,
    city=None,
    category=None,
    min_score=None,
    **filters,
):
    """Export matching leads and their contact evidence to Excel."""
    leads = _get_all_leads(city=city, category=category, min_score=min_score, **filters)
    evidence = _get_evidence([lead["id"] for lead in leads])

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    lead_sheet = workbook.active
    lead_sheet.title = "Leads"

    evidence_sheet = workbook.create_sheet("Contact Evidence")

    header_fill = PatternFill(
        fill_type="solid",
        fgColor="1F4E78",
    )

    for sheet, fields in (
        (lead_sheet, LEAD_FIELDS),
        (evidence_sheet, EVIDENCE_FIELDS),
    ):
        sheet.append(fields)

        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill

        sheet.freeze_panes = "A2"

    for lead in leads:
        lead_sheet.append([
            _safe_value(lead.get(field))
            for field in LEAD_FIELDS
        ])

    for item in evidence:
        evidence_sheet.append([
            _safe_value(item.get(field))
            for field in EVIDENCE_FIELDS
        ])

    for sheet in workbook.worksheets:
        sheet.auto_filter.ref = sheet.dimensions

        for column in sheet.columns:
            max_length = max(
                len(str(cell.value or ""))
                for cell in column
            )
            width = min(max(max_length + 2, 12), 45)
            sheet.column_dimensions[
                get_column_letter(column[0].column)
            ].width = width

    workbook.save(output_path)

    return {
        "path": str(output_path.resolve()),
        "exported_count": len(leads),
        "evidence_count": len(evidence),
        "format": "xlsx",
    }

