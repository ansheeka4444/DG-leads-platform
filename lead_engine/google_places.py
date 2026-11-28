"""
Google Maps lead source (official Google Places API, "Text Search").

Google Maps lists far more Indian businesses than OpenStreetMap, with phone,
website, rating and review count (a strong size signal for "big" buyers).
Searches like "mithai manufacturer in Lucknow" run for each city; results are
scored, de-duplicated against existing leads (same name nearby or same phone)
and saved with source "Google Maps".

Setup: Google Cloud console > enable "Places API (New)" > create an API key >
put it in .env as GOOGLE_PLACES_API_KEY=... Google bills per search beyond its
free monthly allowance, so every run is capped (GOOGLE_PLACES_MAX_REQUESTS).

    python -m lead_engine.google_places --city "Lucknow, Uttar Pradesh"
    python -m lead_engine.google_places --state "Uttar Pradesh" --max-requests 100
"""

import argparse
import os
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

from .config import PROJECT_ROOT
from .discovery_state import create_discovery_job, init_discovery_state, update_discovery_job
from .india_locations import get_locations
from .models import Lead
from .normalization import normalize_phone, normalize_text, normalize_website
from .scoring import qualify_buyer, score_lead
from .storage import (
    REFRESH_COLUMNS, get_connection, init_storage, refresh_buyer_fit, refresh_size_scores, upsert_lead,
)

load_dotenv(PROJECT_ROOT / ".env")

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join([
    "places.id", "places.displayName", "places.formattedAddress", "places.location",
    "places.types", "places.nationalPhoneNumber", "places.internationalPhoneNumber",
    "places.websiteUri", "places.rating", "places.userRatingCount", "places.businessStatus",
    "places.googleMapsUri", "nextPageToken",
])
SOURCE_NAME = "Google Maps"
REQUEST_TIMEOUT = 30

# Search phrase -> lead category (drives scoring, audience and template).
# Ingredient users and bulk buyers first: the bigger, better leads.
QUERIES = {
    "mithai manufacturer": "confectionery",
    "sweet shop": "confectionery",
    "bakery": "bakery",
    "cake shop": "pastry",
    "biscuit manufacturer": "food_industry",
    "confectionery manufacturer": "food_industry",
    "chocolate manufacturer": "food_industry",
    "namkeen manufacturer": "food_industry",
    "jam pickle sauce manufacturer": "food_industry",
    "food processing company": "food_industry",
    "ice cream manufacturer": "ice_cream",
    "dairy plant": "dairy",
    "beverage manufacturer": "beverages_industry",
    "juice manufacturer": "beverages_industry",
    "caterers": "caterer",
    "sugar wholesaler": "wholesale",
    "grocery wholesaler": "wholesale",
    "FMCG distributor": "wholesale",
}
DEFAULT_QUERIES = list(QUERIES)


def log(message):
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def api_key():
    return os.getenv("GOOGLE_PLACES_API_KEY", "").strip()


def max_requests_default():
    try:
        return max(1, int(os.getenv("GOOGLE_PLACES_MAX_REQUESTS", "200")))
    except ValueError:
        return 200


def status():
    return {
        "configured": bool(api_key()),
        "max_requests": max_requests_default(),
        "queries": DEFAULT_QUERIES,
    }


class PlacesError(RuntimeError):
    pass


def search(query, page_token=None, session=None):
    """One Text Search request -> (places, next_page_token)."""
    key = api_key()
    if not key:
        raise PlacesError("GOOGLE_PLACES_API_KEY is not set in .env")
    body = {"textQuery": query, "regionCode": "IN", "languageCode": "en", "pageSize": 20}
    if page_token:
        body["pageToken"] = page_token
    response = (session or requests).post(
        SEARCH_URL,
        json=body,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELD_MASK},
        timeout=REQUEST_TIMEOUT,
    )
    if response.status_code != 200:
        try:
            message = response.json().get("error", {}).get("message", response.text)
        except ValueError:
            message = response.text
        raise PlacesError(f"Google Places API {response.status_code}: {message[:300]}")
    data = response.json()
    return data.get("places", []), data.get("nextPageToken")


def to_lead(place, location, category):
    """Google place -> Lead (None for closed or nameless places)."""
    if place.get("businessStatus") == "CLOSED_PERMANENTLY":
        return None
    name = normalize_text((place.get("displayName") or {}).get("text", ""))
    if not name:
        return None
    types = [t.replace("_", " ") for t in place.get("types", []) if t not in ("point of interest", "establishment")]
    phone = normalize_phone(place.get("internationalPhoneNumber") or place.get("nationalPhoneNumber") or "")
    coords = place.get("location") or {}
    lead = Lead(
        business_name=name,
        city=location,
        category=category,
        address=normalize_text(place.get("formattedAddress", "")),
        phone=phone or "",
        website=normalize_website(place.get("websiteUri", "")) or "",
        source_name=SOURCE_NAME,
        source_url=place.get("googleMapsUri", ""),
        osm_id=f"google:{place.get('id', '')}",
        latitude=coords.get("latitude"),
        longitude=coords.get("longitude"),
        notes=("Google Maps: " + ", ".join(types))[:300] if types else "",
    )
    lead.score, lead.confidence = score_lead(lead, {})
    fit = qualify_buyer(lead)
    lead.buyer_fit_score, lead.buyer_fit_tier = fit["buyer_fit_score"], fit["buyer_fit_tier"]
    lead.buyer_fit_keywords, lead.buyer_fit_reasons = fit["matched_keywords"], fit["reasons"]
    lead.review_count = int(place.get("userRatingCount") or 0)
    lead.rating = place.get("rating")
    return lead


def _find_existing(con, lead):
    """Same business already stored (from OSM or an earlier search)?"""
    row = con.execute(
        "SELECT id FROM contact_recovery WHERE osm_id = ? LIMIT 1", (lead.osm_id,)
    ).fetchone()
    if row:
        return row["id"]
    if lead.phone:
        row = con.execute(
            "SELECT id FROM contact_recovery WHERE phone = ? AND LOWER(business_name) = LOWER(?) LIMIT 1",
            (lead.phone, lead.business_name),
        ).fetchone()
        if row:
            return row["id"]
    if lead.latitude is not None and lead.longitude is not None:
        row = con.execute(
            "SELECT id FROM contact_recovery WHERE LOWER(business_name) = LOWER(?) "
            "AND ABS(COALESCE(latitude, 999) - ?) < 0.005 AND ABS(COALESCE(longitude, 999) - ?) < 0.005 LIMIT 1",
            (lead.business_name, lead.latitude, lead.longitude),
        ).fetchone()
        if row:
            return row["id"]
    return None


def save_place(lead):
    """Merge into an existing lead (fill gaps, add popularity) or insert.
    Returns (lead_id, created)."""
    with get_connection() as con:
        existing = _find_existing(con, lead)
        if existing is not None:
            con.execute(
                """
                UPDATE contact_recovery SET
                    phone = COALESCE(NULLIF(phone, ''), ?),
                    website = COALESCE(NULLIF(website, ''), ?),
                    address = COALESCE(NULLIF(address, ''), ?),
                    review_count = MAX(COALESCE(review_count, 0), ?),
                    rating = COALESCE(?, rating),
                    updated_at = ?
                WHERE id = ?
                """,
                (lead.phone, lead.website, lead.address, lead.review_count, lead.rating,
                 datetime.now().isoformat(timespec="seconds"), existing),
            )
            row = con.execute(f"SELECT {REFRESH_COLUMNS} FROM contact_recovery WHERE id = ?", (existing,)).fetchone()
            refresh_buyer_fit(con, row, on_save=True)
            con.commit()
            return existing, False

    lead_id = upsert_lead(lead)
    with get_connection() as con:
        con.execute(
            "UPDATE contact_recovery SET review_count = ?, rating = ? WHERE id = ?",
            (lead.review_count, lead.rating, lead_id),
        )
        con.commit()
    return lead_id, True


def plan_searches(state=None, city=None, queries=None):
    """(search text, location string, category) in priority order:
    every query for the first city, then the next city, ..."""
    queries = [q for q in (queries or DEFAULT_QUERIES) if q in QUERIES] or DEFAULT_QUERIES
    if city:
        text = " ".join(city.split())
        location = text if text.lower().endswith(", india") else f"{text}, India"
        locations = [location]
    else:
        locations = [loc["query_location"] for loc in get_locations(state)]
    return [
        (f"{query} in {location.removesuffix(', India')}", location, QUERIES[query])
        for location in locations
        for query in queries
    ]


def run_google_discovery(state=None, city=None, queries=None, max_requests=None, max_pages=1, job_id=None):
    init_storage()
    init_discovery_state()
    max_requests = max_requests or max_requests_default()
    searches = plan_searches(state, city, queries)
    label = city or state or "ALL INDIA"
    if job_id is None:
        job_id = create_discovery_job(
            state=f"GOOGLE MAPS: {label}", batch_size=len(searches), batch_index=1,
            total_locations=min(len(searches), max_requests),
        )
    update_discovery_job(job_id, status="RUNNING", error_message=f"Searching Google Maps ({label})")

    stats = {"requests": 0, "found": 0, "new": 0, "merged": 0, "hot": 0}
    failures = []
    session = requests.Session()
    try:
        for done, (text, location, category) in enumerate(searches, 1):
            token = None
            for _page in range(max_pages):
                if stats["requests"] >= max_requests:
                    break
                try:
                    places, token = search(text, token, session)
                except PlacesError as exc:
                    if "API" in str(exc) and any(code in str(exc) for code in ("400", "401", "403")):
                        raise  # bad key / API not enabled: stop instead of burning requests
                    failures.append(f"{text}: {exc}")
                    break
                except requests.RequestException as exc:
                    failures.append(f"{text}: {type(exc).__name__}")
                    break
                stats["requests"] += 1
                for place in places:
                    lead = to_lead(place, location, category)
                    if lead is None:
                        continue
                    stats["found"] += 1
                    _lead_id, created = save_place(lead)
                    stats["new" if created else "merged"] += 1
                    stats["hot"] += int(lead.buyer_fit_tier == "HIGH")
                if not token:
                    break
                time.sleep(2)  # next-page tokens need a moment to become valid
            update_discovery_job(
                job_id, processed_locations=min(done, max_requests), discovered_count=stats["found"],
                saved_count=stats["new"], failed_locations=failures[-20:],
            )
            if stats["requests"] >= max_requests:
                break
    except Exception as exc:
        update_discovery_job(job_id, status="FAILED", error_message=f"{type(exc).__name__}: {exc}")
        raise

    refresh_size_scores()
    summary = (
        f"{stats['requests']} Google searches: {stats['found']} businesses, {stats['new']} new leads, "
        f"{stats['merged']} merged into existing ones, {stats['hot']} hot"
    )
    log(summary)
    update_discovery_job(job_id, status="COMPLETED", error_message=summary)
    return {"job_id": job_id, **stats, "failures": failures}


def main():
    parser = argparse.ArgumentParser(description="Find leads on Google Maps (Places API)")
    parser.add_argument("--state", default=None)
    parser.add_argument("--city", default=None, help='e.g. "Lucknow, Uttar Pradesh"')
    parser.add_argument("--query", action="append", choices=DEFAULT_QUERIES, help="Repeat to pick searches")
    parser.add_argument("--max-requests", type=int, default=None)
    parser.add_argument("--pages", type=int, default=1, help="Result pages per search (20 each, max 3)")
    args = parser.parse_args()
    run_google_discovery(args.state, args.city, args.query, args.max_requests, max(1, min(args.pages, 3)))


if __name__ == "__main__":
    main()
