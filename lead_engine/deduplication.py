import re
from difflib import SequenceMatcher

from .normalization import normalize_website, normalize_text


def business_key(lead) -> str:
    website = normalize_website(getattr(lead, "website", ""))
    if website:
        return "web:" + website.replace("https://", "").replace("http://", "").replace("www.", "").rstrip("/")
    name = re.sub(r"[^a-z0-9]", "", (getattr(lead, "business_name", "") or "").lower())
    city = re.sub(r"[^a-z0-9]", "", (getattr(lead, "city", "") or "").lower())
    return f"namecity:{name}:{city}"


def merge_leads(leads):
    merged = {}
    for lead in leads:
        key = business_key(lead)
        if key not in merged:
            merged[key] = lead
            continue
        existing = merged[key]
        for field in ("address", "phone", "email", "website", "category", "source_url", "source_name", "osm_id"):
            if not getattr(existing, field, "") and getattr(lead, field, ""):
                setattr(existing, field, getattr(lead, field))
        if lead.latitude is not None and existing.latitude is None:
            existing.latitude = lead.latitude
        if lead.longitude is not None and existing.longitude is None:
            existing.longitude = lead.longitude
    return list(merged.values())


def _normalize_match_text(value):
    return re.sub(r"[^a-z0-9]", "", normalize_text(value or "").lower())


def find_near_duplicates(leads, threshold=0.85):
    candidates = []

    for index, first in enumerate(leads):
        first_name = _normalize_match_text(
            getattr(first, "business_name", "")
        )
        first_city = _normalize_match_text(
            getattr(first, "city", "")
        )
        first_website = normalize_website(
            getattr(first, "website", "")
        )

        if not first_name or not first_city:
            continue

        for second in leads[index + 1:]:
            second_name = _normalize_match_text(
                getattr(second, "business_name", "")
            )
            second_city = _normalize_match_text(
                getattr(second, "city", "")
            )
            second_website = normalize_website(
                getattr(second, "website", "")
            )

            if not second_name or first_city != second_city:
                continue

            if first_website and second_website and first_website != second_website:
                continue

            similarity = SequenceMatcher(
                None, first_name, second_name
            ).ratio()

            if similarity >= threshold:
                candidates.append((first, second, similarity))

    return candidates
