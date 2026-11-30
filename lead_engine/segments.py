"""
Lead segmentation (B2B / B2C) and location parsing helpers.

Segment logic (Dhampur Green context):
- B2C  -> retail outlets that sell packaged products straight to consumers
          (supermarkets, grocery / kirana, convenience & department stores).
- B2B  -> institutional / bulk buyers that use the product as an input or
          resell in bulk (HoReCa, bakeries, confectioners, wholesalers, ...).

Any category not explicitly listed as B2C is treated as B2B, because every
lead in the database is a business discovered from OSM business tags.
Edit B2C_CATEGORIES to move a category between segments.

Locations are stored as "City, State, India" (or "City, District, State,
India" for custom locations), so city/state are derived from that string.
"""

from functools import lru_cache

import phonenumbers

from .audiences import audience_label, classify_audience
from .india_locations import get_states


SEGMENT_B2B = "B2B"
SEGMENT_B2C = "B2C"
SEGMENTS = (SEGMENT_B2B, SEGMENT_B2C)

B2C_CATEGORIES = frozenset({
    "supermarket",
    "convenience",
    "grocery",
    "greengrocer",
    "general",
    "department_store",
    "kiosk",
    "mall",
    "health_food",
    "organic",
    "deli",
    "variety_store",
})

def classify_segment(category):
    """Return 'B2B' or 'B2C' for a lead category."""
    value = str(category or "").strip().lower().replace(" ", "_")
    return SEGMENT_B2C if value in B2C_CATEGORIES else SEGMENT_B2B


@lru_cache(maxsize=1)
def _state_lookup():
    return {state.lower(): state for state in get_states()}


def _parts(location):
    parts = [p.strip() for p in str(location or "").split(",") if p.strip()]
    if parts and parts[-1].lower() == "india":
        parts = parts[:-1]
    return parts


@lru_cache(maxsize=131072)
def parse_state(location):
    """Extract the Indian state / UT name from a stored location string."""
    parts = _parts(location)
    lookup = _state_lookup()

    for part in reversed(parts):
        match = lookup.get(part.lower())
        if match:
            return match

    return parts[-1] if len(parts) >= 2 else ""


@lru_cache(maxsize=131072)
def parse_city(location):
    """Extract the city / locality name from a stored location string."""
    parts = _parts(location)
    return parts[0] if parts else ""


_MOBILE_TYPES = {
    phonenumbers.PhoneNumberType.MOBILE,
    phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE,
}


@lru_cache(maxsize=131072)
def whatsapp_number(phone):
    """Digits for a wa.me link when the number is a valid Indian mobile, else ''."""
    text = str(phone or "").strip()
    if not text:
        return ""
    try:
        number = phonenumbers.parse(text, "IN")
    except phonenumbers.NumberParseException:
        return ""
    if not phonenumbers.is_valid_number(number) or phonenumbers.number_type(number) not in _MOBILE_TYPES:
        return ""
    return f"{number.country_code}{number.national_number}"


def is_mobile(phone):
    return 1 if whatsapp_number(phone) else 0


# Priority points per audience learned from replies (lead_engine/learning.py).
LEARNED_BONUS = {}


def learned_bonus(category, business_name):
    if not LEARNED_BONUS:
        return 0
    return LEARNED_BONUS.get(classify_audience(category, business_name), 0)


def register_sql_functions(con):
    """Expose the helpers to SQLite so filters/aggregations run in SQL."""
    con.create_function("lead_is_mobile", 1, is_mobile, deterministic=True)
    con.create_function("lead_segment", 1, classify_segment, deterministic=True)
    con.create_function("lead_audience", 2, classify_audience, deterministic=True)
    con.create_function("lead_learned_bonus", 2, learned_bonus)
    con.create_function("lead_state", 1, parse_state, deterministic=True)
    con.create_function("lead_city", 1, parse_city, deterministic=True)


def annotate(item):
    """Add derived segment / state / city fields to a lead dict."""
    item["segment"] = classify_segment(item.get("category"))
    item["state_name"] = parse_state(item.get("city"))
    item["city_name"] = parse_city(item.get("city"))
    item["audience"] = classify_audience(item.get("category"), item.get("business_name"))
    item["audience_label"] = audience_label(item["audience"], short=True)
    return item
