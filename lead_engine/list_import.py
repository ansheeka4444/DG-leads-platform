"""
Import a lead list (CSV or Excel) from any platform you have access to:
IndiaMART buy-lead / enquiry exports, a JustDial advertiser lead export,
TradeIndia, trade-fair exhibitor lists, company-registry downloads, a
distributor's customer list, ...

Columns are recognised by common header names ("Company Name", "Mobile",
"Sender Email", "City", ...). Every row is scored with the buyer-fit model,
merged with an existing lead when the phone or email already exists, and
the contact person / designation goes to the lead's outreach record.
"""

import csv
import io
import re

from .models import Lead
from .normalization import normalize_email, normalize_phone, normalize_text, normalize_website
from .outreach import update_outreach
from .scoring import qualify_buyer, score_lead
from .storage import REFRESH_COLUMNS, get_connection, init_storage, refresh_buyer_fit, refresh_size_scores, upsert_lead

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 20000
SOURCES = ("IndiaMART", "JustDial", "TradeIndia", "Shopify customers", "Trade fair", "Company registry",
           "Distributor", "Big buyers", "Other")

# Field -> header names (lower-case, punctuation removed) that mean it.
HEADERS = {
    "business_name": ["company", "company name", "business", "business name", "firm", "firm name",
                      "shop name", "store name", "organisation", "organization", "party name",
                      "sender company", "glusr usr companyname", "exhibitor", "exhibitor name", "brand",
                      "default address company"],
    "contact_person": ["contact person", "contact name", "sender name", "person", "owner", "owner name",
                       "name", "full name", "customer name", "buyer name", "concerned person"],
    "phone": ["phone", "mobile", "mobile no", "mobile number", "contact no", "contact number", "phone number",
              "phone no", "sender mobile", "telephone", "tel", "whatsapp", "whatsapp number", "cell",
              "sender mobile alt", "landline", "default address phone"],
    "email": ["email", "e mail", "email id", "email address", "mail", "sender email"],
    "website": ["website", "web", "url", "site", "web site", "website url"],
    "city": ["city", "town", "district", "sender city", "location", "city name", "default address city"],
    "state": ["state", "sender state", "state name", "region", "default address province code", "province"],
    "address": ["address", "full address", "sender address", "area", "locality", "street",
                "default address address1"],
    "first_name": ["first name"],
    "last_name": ["last name"],
    "orders": ["total orders"],
    "spent": ["total spent"],
    "marketing": ["accepts email marketing", "accepts marketing"],
    "category": ["category", "business type", "type", "industry", "product", "products", "product name",
                 "query product name", "segment", "sector", "nature of business", "business category"],
    "designation": ["designation", "title", "role", "position", "job title"],
    "notes": ["remarks", "notes", "message", "requirement", "query message", "enquiry", "inquiry",
              "comments", "description", "subject"],
}
_LOOKUP = {alias: field for field, aliases in HEADERS.items() for alias in aliases}


class ImportError_(ValueError):
    pass


def _norm_header(value):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(value or "").lower())).strip()


def _map_headers(headers):
    mapping = {}
    for index, header in enumerate(headers):
        field = _LOOKUP.get(_norm_header(header))
        if field and field not in mapping.values():
            mapping[index] = field
    return mapping


def read_rows(data, filename):
    """File bytes -> (header list, list of row lists)."""
    if not data:
        raise ImportError_("The file is empty")
    if len(data) > MAX_BYTES:
        raise ImportError_("File too large (max 10 MB)")
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
        except Exception as exc:
            raise ImportError_(f"Could not read the Excel file: {exc}") from exc
        rows = [["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)]
    elif name.endswith((".csv", ".txt")):
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|") if text.strip() else csv.excel
        rows = list(csv.reader(io.StringIO(text), dialect))
    else:
        raise ImportError_("Upload a .csv or .xlsx file")

    # Header = first row that maps at least two known columns.
    for index, row in enumerate(rows[:20]):
        if len(_map_headers(row)) >= 2:
            return row, rows[index + 1:index + 1 + MAX_ROWS]
    raise ImportError_(
        "No recognisable columns. Name them e.g. Company Name, Contact Person, Mobile, Email, City, State"
    )


def _record(row, mapping):
    values = {field: normalize_text(row[i]) if i < len(row) else "" for i, field in mapping.items()}
    # Shopify customer export: First Name + Last Name, order history kept in notes.
    full = " ".join(filter(None, [values.pop("first_name", ""), values.pop("last_name", "")]))
    if full and not values.get("contact_person"):
        values["contact_person"] = full
    orders, spent, marketing = values.pop("orders", ""), values.pop("spent", ""), values.pop("marketing", "")
    history = [f"{orders} orders" if orders else "", f"spent {spent}" if spent else "",
               f"email marketing opt-in: {marketing}" if marketing else ""]
    if any(history):
        summary = "Shopify customer: " + ", ".join(h for h in history if h)
        values["notes"] = "; ".join(filter(None, [values.get("notes", ""), summary]))
    # A list with only "Name" (no company column): the name is the business.
    if not values.get("business_name") and values.get("contact_person"):
        if "business_name" not in mapping.values():
            values["business_name"] = values.pop("contact_person")
        else:
            values["business_name"] = values["contact_person"]
    return values


def _location(values):
    parts = [p for p in (values.get("city"), values.get("state")) if p]
    return ", ".join(parts + ["India"]) if parts else "India"


def _existing_by_contact(con, phone, email):
    for column, value in (("phone", phone), ("email", email)):
        if value:
            row = con.execute(f"SELECT id FROM contact_recovery WHERE {column} = ? LIMIT 1", (value,)).fetchone()
            if row:
                return row["id"]
    return None


def import_rows(header, rows, source="Other", created_by=None):
    init_storage()
    source = source if source in SOURCES else "Other"
    source_name = f"{source} list"
    mapping = _map_headers(header)
    stats = {"rows": len(rows), "new": 0, "merged": 0, "skipped": 0, "hot": 0, "ingredient_users": 0,
             "columns": sorted(set(mapping.values()))}

    for row in rows:
        values = _record(row, mapping)
        phone = normalize_phone(values.get("phone", "")) or ""
        email = normalize_email(values.get("email", "")) or ""
        name = values.get("business_name", "")
        if not name or not (phone or email or values.get("city") or values.get("website")):
            stats["skipped"] += 1
            continue

        lead = Lead(
            business_name=name[:200],
            city=_location(values),
            category=values.get("category", "")[:100],
            address=values.get("address", "")[:300],
            phone=phone,
            email=email,
            website=normalize_website(values.get("website", "")) or "",
            source_name=source_name,
            notes=values.get("notes", "")[:500],
        )
        lead.score, lead.confidence = score_lead(lead, {})
        fit = qualify_buyer(lead)
        lead.buyer_fit_score, lead.buyer_fit_tier = fit["buyer_fit_score"], fit["buyer_fit_tier"]
        lead.buyer_fit_keywords, lead.buyer_fit_reasons = fit["matched_keywords"], fit["reasons"]

        with get_connection() as con:
            existing = _existing_by_contact(con, phone, email)
            if existing is not None:
                con.execute(
                    "UPDATE contact_recovery SET email = COALESCE(NULLIF(email, ''), ?), "
                    "phone = COALESCE(NULLIF(phone, ''), ?), website = COALESCE(NULLIF(website, ''), ?), "
                    "address = COALESCE(NULLIF(address, ''), ?) WHERE id = ?",
                    (email, phone, lead.website, lead.address, existing),
                )
                row_ = con.execute(f"SELECT {REFRESH_COLUMNS} FROM contact_recovery WHERE id = ?", (existing,)).fetchone()
                refresh_buyer_fit(con, row_, on_save=True)
                con.commit()
        lead_id = existing if existing is not None else upsert_lead(lead)
        stats["merged" if existing is not None else "new"] += 1
        stats["hot"] += int(fit["buyer_fit_tier"] == "HIGH")
        stats["ingredient_users"] += int(fit["ingredient_user"])

        person = {k: values.get(k) for k in ("contact_person", "designation") if values.get(k)}
        if person:
            update_outreach(lead_id, created_by=created_by, **person)

    refresh_size_scores()
    return stats


def import_file(data, filename, source="Other", created_by=None):
    header, rows = read_rows(data, filename)
    return import_rows(header, rows, source, created_by)
