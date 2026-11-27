"""
Inbound enquiries: buyers who contacted Dhampur Green (IndiaMART, website
forms, Google Ads lead forms, manual entry from calls / exhibitions / Amazon).

Every enquiry becomes a HOT lead with a follow-up due today, so it shows up
in the Portfolio "due today" list. Repeat enquiries (same phone / email, or
same external id) are merged into the existing lead instead of duplicated.
"""

import json
import re
import uuid
from datetime import date, datetime, timezone

from .india_locations import get_states
from .models import Lead
from .normalization import normalize_email, normalize_phone, normalize_text, normalize_website
from .outreach import record_activity, update_outreach
from .scoring import qualify_buyer, score_lead
from .storage import INBOUND_SOURCES, get_connection, get_lead_by_id, init_storage, upsert_lead


INBOUND_FIT_FLOOR = 85

STATE_ALIASES = {
    "orissa": "Odisha", "uttaranchal": "Uttarakhand", "pondicherry": "Puducherry",
    "new delhi": "Delhi", "delhi ncr": "Delhi", "nct of delhi": "Delhi",
    "jammu & kashmir": "Jammu and Kashmir", "andaman & nicobar": "Andaman and Nicobar Islands",
    "chattisgarh": "Chhattisgarh", "telengana": "Telangana",
}

# Business type chosen in "Add lead" -> representative category.
AUDIENCE_CATEGORY = {
    "chefs_horeca": "restaurant", "bakery": "bakery", "confectioners": "confectionery",
    "caterers": "caterer", "dairy_beverages": "dairy", "manufacturers": "food_industry",
    "wholesale": "wholesale", "retail": "supermarket", "other": "inbound_enquiry",
}


def canonical_state(value):
    text = normalize_text(value)
    if not text:
        return ""
    lookup = {s.lower(): s for s in get_states()}
    return lookup.get(text.lower()) or STATE_ALIASES.get(text.lower(), text.title())


def _clean_source(source):
    source = normalize_text(source)
    match = next((s for s in INBOUND_SOURCES if s.lower() == source.lower()), None)
    return match or ("Website" if not source else "Other")


# ------------------------------------------------------------------ parsing

def _first(data, *keys):
    lowered = {str(k).lower(): v for k, v in data.items()}
    for key in keys:
        value = lowered.get(key.lower())
        if value not in (None, ""):
            return str(value).strip()
    return ""


def _from_indiamart(row):
    message = " ".join(filter(None, [_first(row, "SUBJECT"), _first(row, "QUERY_MESSAGE")]))
    query_type = {"W": "direct enquiry", "B": "buy lead", "P": "phone enquiry", "BIZ": "catalog enquiry"}.get(
        _first(row, "QUERY_TYPE").upper(), "enquiry"
    )
    return {
        "source": "IndiaMART",
        "external_id": _first(row, "UNIQUE_QUERY_ID"),
        "name": _first(row, "SENDER_NAME"),
        "company": _first(row, "SENDER_COMPANY"),
        "phone": _first(row, "SENDER_MOBILE", "SENDER_PHONE", "SENDER_MOBILE_ALT", "SENDER_PHONE_ALT"),
        "email": _first(row, "SENDER_EMAIL", "SENDER_EMAIL_ALT"),
        "city": _first(row, "SENDER_CITY"),
        "state": _first(row, "SENDER_STATE"),
        "address": ", ".join(filter(None, [_first(row, "SENDER_ADDRESS"), _first(row, "SENDER_PINCODE")])),
        "product": _first(row, "QUERY_PRODUCT_NAME", "QUERY_MCAT_NAME"),
        "message": f"IndiaMART {query_type}. {message}".strip(),
    }


def _from_google_ads(payload):
    columns = {}
    for item in payload.get("user_column_data") or []:
        key = str(item.get("column_id") or item.get("column_name") or "").upper()
        columns[key] = str(item.get("string_value") or "").strip()
    name = columns.get("FULL_NAME") or " ".join(filter(None, [columns.get("FIRST_NAME"), columns.get("LAST_NAME")]))
    extras = [f"{k.title().replace('_', ' ')}: {v}" for k, v in columns.items() if k not in {
        "FULL_NAME", "FIRST_NAME", "LAST_NAME", "EMAIL", "WORK_EMAIL", "PHONE_NUMBER", "WORK_PHONE",
        "COMPANY_NAME", "CITY", "REGION", "POSTAL_CODE",
    } and v]
    return {
        "source": "Google Ads",
        "external_id": str(payload.get("lead_id") or ""),
        "name": name,
        "company": columns.get("COMPANY_NAME", ""),
        "phone": columns.get("PHONE_NUMBER") or columns.get("WORK_PHONE", ""),
        "email": columns.get("EMAIL") or columns.get("WORK_EMAIL", ""),
        "city": columns.get("CITY", ""),
        "state": columns.get("REGION", ""),
        "address": columns.get("POSTAL_CODE", ""),
        "message": "Google Ads lead form. " + "; ".join(extras),
        "test": bool(payload.get("is_test")),
    }


def _from_generic(data, default_source):
    return {
        "source": _first(data, "source", "utm_source") or default_source,
        "external_id": _first(data, "external_id", "lead_id", "id", "enquiry_id"),
        "name": _first(data, "name", "full_name", "contact_name", "your_name"),
        "company": _first(data, "company", "company_name", "business_name", "business", "organisation", "organization"),
        "phone": _first(data, "phone", "mobile", "phone_number", "whatsapp", "contact_number"),
        "email": _first(data, "email", "email_address", "your_email"),
        "city": _first(data, "city", "town"),
        "state": _first(data, "state", "region"),
        "address": _first(data, "address", "pincode", "postal_code"),
        "website": _first(data, "website", "url"),
        "product": _first(data, "product", "interest", "product_interest"),
        "message": _first(data, "message", "requirement", "notes", "comments", "enquiry", "your_message"),
        "audience": _first(data, "business_type", "audience"),
    }


def parse_payload(payload, default_source="Website"):
    """Normalise IndiaMART (pull/push), Google Ads lead forms or generic JSON/form posts."""
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")
    response = payload.get("RESPONSE")
    if isinstance(response, list):
        return [_from_indiamart(r) for r in response if isinstance(r, dict)]
    if isinstance(response, dict):
        return [_from_indiamart(response)]
    if "UNIQUE_QUERY_ID" in payload:
        return [_from_indiamart(payload)]
    if "user_column_data" in payload:
        return [_from_google_ads(payload)]
    return [_from_generic(payload, default_source)]


# ------------------------------------------------------------------- saving

def _digits10(phone):
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 10 else ""


def _find_existing(con, phone, email):
    clauses, params = [], []
    tail = _digits10(phone)
    if tail:
        clauses.append("substr(replace(replace(replace(COALESCE(l.phone, ''), '+', ''), ' ', ''), '-', ''), -10) = ?")
        clauses.append("substr(replace(replace(replace(COALESCE(o.contact_phone, ''), '+', ''), ' ', ''), '-', ''), -10) = ?")
        params += [tail, tail]
    if email:
        clauses.append("LOWER(COALESCE(l.email, '')) = ?")
        clauses.append("LOWER(COALESCE(o.contact_email, '')) = ?")
        params += [email, email]
    if not clauses:
        return None
    row = con.execute(
        f"SELECT l.id FROM contact_recovery l LEFT JOIN lead_outreach o ON o.lead_id = l.id "
        f"WHERE {' OR '.join(clauses)} ORDER BY l.id LIMIT 1",
        params,
    ).fetchone()
    return row["id"] if row else None


def save_inbound(item, payload=None):
    """Create or merge the lead behind an enquiry. Returns {lead_id, created, duplicate}."""
    init_storage()
    source = _clean_source(item.get("source"))
    external_id = normalize_text(item.get("external_id")) or uuid.uuid4().hex
    phone = normalize_phone(item.get("phone", ""))
    email = normalize_email(item.get("email", ""))
    name = normalize_text(item.get("name"))
    company = normalize_text(item.get("company"))
    if not (phone or email):
        raise ValueError("An enquiry needs a phone number or an email address")

    with get_connection() as con:
        seen = con.execute(
            "SELECT lead_id FROM inbound_events WHERE source = ? AND external_id = ?", (source, external_id)
        ).fetchone()
        if seen:
            return {"lead_id": seen["lead_id"], "created": False, "duplicate": True}
        existing_id = _find_existing(con, phone, email)

    city = normalize_text(item.get("city")).title()
    state = canonical_state(item.get("state"))
    location = ", ".join(filter(None, [city, state, "India"]))
    product = normalize_text(item.get("product"))
    message = normalize_text(item.get("message"))
    reason = f"Inbound enquiry via {source}"

    if existing_id:
        lead_id = existing_id
        with get_connection() as con:
            con.execute(
                """
                UPDATE contact_recovery SET
                    phone = COALESCE(NULLIF(phone, ''), ?),
                    email = COALESCE(NULLIF(email, ''), ?),
                    source_name = ?,
                    buyer_fit_score = MAX(COALESCE(buyer_fit_score, 0), ?),
                    buyer_fit_tier = 'HIGH',
                    updated_at = ?
                WHERE id = ?
                """,
                (phone or None, email or None, source, INBOUND_FIT_FLOOR, datetime.now(timezone.utc).isoformat(), lead_id),
            )
            con.commit()
        created = False
    else:
        audience = item.get("audience") or ""
        lead = Lead(
            business_name=company or name or phone or email,
            city=location or "India",
            category=AUDIENCE_CATEGORY.get(audience, "inbound_enquiry"),
            address=normalize_text(item.get("address")),
            phone=phone,
            email=email,
            website=normalize_website(item.get("website", "")),
            source_name=source,
            notes=" | ".join(filter(None, [product, message]))[:1000],
        )
        lead.score, lead.confidence = score_lead(lead, None)
        fit = qualify_buyer(lead)
        lead.buyer_fit_score = max(fit["buyer_fit_score"], INBOUND_FIT_FLOOR)
        lead.buyer_fit_tier = "HIGH"
        lead.buyer_fit_keywords = fit["matched_keywords"]
        lead.buyer_fit_reasons = [reason] + [r for r in fit["reasons"] if "Insufficient" not in r]
        lead_id = upsert_lead(lead)
        created = True

    # The enquirer is the decision maker; their number/email may differ from the shop's.
    contact = {"next_follow_up": date.today().isoformat()}
    if name:
        contact["contact_person"] = name
    if not created:
        current = get_lead_by_id(lead_id) or {}
        if phone and _digits10(current.get("phone")) != _digits10(phone):
            contact["contact_phone"] = phone
        if email and (current.get("email") or "").lower() != email:
            contact["contact_email"] = email
    update_outreach(lead_id, created_by=source, **contact)
    record_activity(
        lead_id, "NOTE",
        notes=" — ".join(filter(None, [reason + (f" ({product})" if product else ""), message])) or reason,
        created_by=source,
    )

    with get_connection() as con:
        con.execute(
            "INSERT OR IGNORE INTO inbound_events (source, external_id, lead_id, payload, received_at) VALUES (?, ?, ?, ?, ?)",
            (source, external_id, lead_id, json.dumps(payload or item, ensure_ascii=False, default=str)[:20000],
             datetime.now(timezone.utc).isoformat()),
        )
        con.commit()

    return {"lead_id": lead_id, "created": created, "duplicate": False, "lead": get_lead_by_id(lead_id)}


def ingest(payload, default_source="Website"):
    """Parse and save every enquiry in a payload; skip invalid ones."""
    results, errors = [], []
    for item in parse_payload(payload, default_source):
        if item.get("test"):
            results.append({"lead_id": None, "created": False, "duplicate": False, "test": True})
            continue
        try:
            result = save_inbound(item, payload=item)
            result.pop("lead", None)
            results.append(result)
        except ValueError as exc:
            errors.append(str(exc))
    return {
        "received": len(results) + len(errors),
        "created": sum(1 for r in results if r.get("created")),
        "merged": sum(1 for r in results if r.get("lead_id") and not r.get("created") and not r.get("duplicate")),
        "duplicates": sum(1 for r in results if r.get("duplicate")),
        "lead_ids": [r["lead_id"] for r in results if r.get("lead_id")],
        "errors": errors,
    }
