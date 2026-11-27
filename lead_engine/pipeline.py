
import argparse
import requests
import time

from .config import USER_AGENT, REQUEST_TIMEOUT, OSM_RADIUS_METERS, MAX_OSM_RESULTS
from .models import Lead
from .normalization import normalize_phone, normalize_website, normalize_text
from .deduplication import merge_leads
from .enrichment import EnrichmentService
from .storage import init_storage, upsert_lead, save_contact_evidence


NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


# Remember the last server that answered so long runs stop re-trying a
# busy/blocked server first on every query.
_preferred_endpoint = None
# Servers that just failed every attempt are tried last for a while.
_cooldown_until = {}
COOLDOWN_SECONDS = 600


def _endpoint_order():
    now = time.time()
    ordered = list(OVERPASS_ENDPOINTS)
    if _preferred_endpoint in ordered:
        ordered.remove(_preferred_endpoint)
        ordered.insert(0, _preferred_endpoint)
    healthy = [e for e in ordered if _cooldown_until.get(e, 0) <= now]
    cooling = [e for e in ordered if _cooldown_until.get(e, 0) > now]
    return healthy + cooling


def fetch_overpass(query, http_timeout=60):
    global _preferred_endpoint

    for endpoint in _endpoint_order():
        print(f"\nTrying Overpass server: {endpoint}")

        for attempt in range(1, 3):
            try:
                response = requests.post(
                    endpoint,
                    data={"data": query},
                    headers={"User-Agent": USER_AGENT},
                    timeout=http_timeout
                )

                print(f"Attempt {attempt} | HTTP {response.status_code}")

                if response.status_code in (429, 500, 502, 503, 504):
                    wait_time = 5 * (2 ** (attempt - 1))
                    print(f"Server busy. Waiting {wait_time} seconds...")
                    time.sleep(wait_time)
                    continue

                response.raise_for_status()
                data = response.json()
                _preferred_endpoint = endpoint
                return data

            except requests.exceptions.RequestException as exc:
                print(f"Request failed: {type(exc).__name__}")

                if attempt < 2:
                    wait_time = 5 * (2 ** (attempt - 1))
                    print(f"Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)

        _cooldown_until[endpoint] = time.time() + COOLDOWN_SECONDS
        print("This server failed. Switching to next server...")

    raise RuntimeError("All Overpass servers failed. Try again later.")


def geocode_city(city):
    response = requests.get(
        NOMINATIM_URL,
        params={"q": city, "format": "json", "limit": 1, "countrycodes": "in"},
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()
    results = response.json()

    if not results:
        raise RuntimeError(f"Could not geocode city: {city}")

    return float(results[0]["lat"]), float(results[0]["lon"])


def osm_category(tags):
    """Pick the most descriptive business category from OSM tags."""
    if tags.get("industrial"):
        return f"{tags['industrial']}_industry"
    return (
        tags.get("amenity")
        or tags.get("shop")
        or tags.get("craft")
        or tags.get("tourism")
        or tags.get("office")
        or ""
    )


def discover_osm(city, categories, radius=OSM_RADIUS_METERS, center=None, query_timeout=40, max_results=MAX_OSM_RESULTS):
    if center is None:
        lat, lon = geocode_city(city)
    else:
        if len(center) != 2:
            raise ValueError('center must contain latitude and longitude')
        lat, lon = float(center[0]), float(center[1])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError('Invalid latitude or longitude')

    category_map = {
        "hotel": [
            ("tourism", "hotel"),
            ("tourism", "motel"),
            ("tourism", "guest_house")
        ],
        "restaurant": [("amenity", "restaurant")],
        "cafe": [("amenity", "cafe")],
        "bakery": [("shop", "bakery"), ("craft", "bakery")],
        "bar": [("amenity", "bar")],
        "fast_food": [("amenity", "fast_food")],
        "food": [("shop", "food")],
        "wholesale": [("shop", "wholesale")],
        "supermarket": [("shop", "supermarket")],
        "confectionery": [("shop", "confectionery")],
        "sweet_shop": [("shop", "confectionery")],
        "organic_store": [("shop", "organic")],
        "health_food": [("shop", "health_food")],
        "grocery": [
            ("shop", "supermarket"),
            ("shop", "convenience"),
            ("shop", "greengrocer"),
            ("shop", "food")
        ],
        "distributor": [("shop", "wholesale")],
        "food_manufacturer": [("industrial", "food")],
        "food_factory": [("industrial", "food")],
        "food_ingredients": [
            ("shop", "wholesale"),
            ("shop", "spices")
        ],
        "gift_shop": [("shop", "gift")],
        "sugar_mill": [("industrial", "sugar")],
        # High-consumption buyer categories used by hot-lead discovery.
        "food_industry": [("industrial", "food"), ("industrial", "beverages")],
        "confectionery_maker": [("craft", "confectionery")],
        "pastry": [("shop", "pastry")],
        "chocolate": [("shop", "chocolate")],
        "caterer": [("craft", "caterer")],
        "dairy": [("shop", "dairy")],
        "beverages": [("shop", "beverages")],
        "ice_cream": [("shop", "ice_cream"), ("amenity", "ice_cream")],
        "spices": [("shop", "spices")],
        "deli": [("shop", "deli")],
    }

    tag_pairs = []

    for cat in categories:
        key = cat.lower().replace(" ", "_")
        tag_pairs.extend(
            category_map.get(key, [("amenity", key), ("shop", key)])
        )

    tag_pairs = list(dict.fromkeys(tag_pairs))

    # One regex clause per OSM key (nwr = node/way/relation) instead of one
    # clause per tag and element type: far lighter for Overpass servers.
    values_by_key = {}
    for key, value in tag_pairs:
        values_by_key.setdefault(key, []).append(value)

    query_items = [
        f'nwr["{key}"~"^({"|".join(values)})$"]["name"]'
        f'(around:{radius},{lat},{lon});'
        for key, values in values_by_key.items()
    ]

    query = (
        f"[out:json][timeout:{int(query_timeout)}];("
        + "".join(query_items)
        + ");out center tags;"
    )

    data = fetch_overpass(query, http_timeout=max(60, int(query_timeout) + 20))
    elements = data.get("elements", [])

    leads, seen = [], set()

    for el in elements:
        tags = el.get("tags", {})
        name = normalize_text(tags.get("name", ""))

        if not name:
            continue

        eid = f"{el.get('type')}:{el.get('id')}"

        if eid in seen:
            continue

        seen.add(eid)

        website = normalize_website(
            tags.get("website")
            or tags.get("contact:website")
            or tags.get("url", "")
        )

        phone = normalize_phone(
            tags.get("phone")
            or tags.get("contact:phone", "")
        )

        email = (
            tags.get("email")
            or tags.get("contact:email")
            or ""
        ).strip().lower()

        address_parts = [
            tags.get(k, "")
            for k in (
                "addr:housenumber",
                "addr:street",
                "addr:suburb",
                "addr:city",
                "addr:state",
                "addr:postcode"
            )
        ]

        address = ", ".join(p for p in address_parts if p)

        lat0 = el.get("lat", el.get("center", {}).get("lat"))
        lon0 = el.get("lon", el.get("center", {}).get("lon"))

        leads.append(
            Lead(
                business_name=name,
                city=city,
                category=osm_category(tags),
                address=address,
                phone=phone,
                email=email,
                website=website,
                source_url=f"https://www.openstreetmap.org/{el.get('type')}/{el.get('id')}",
                source_name="OpenStreetMap",
                osm_id=eid,
                latitude=lat0,
                longitude=lon0,
            )
        )

        if len(leads) >= max_results:
            break

    return merge_leads(leads)


def run(city, categories):
    init_storage()

    leads = discover_osm(city, categories)

    print(f"Discovered {len(leads)} OSM leads in {city}.")

    service = EnrichmentService()

    for index, lead in enumerate(leads, 1):
        try:
            lead, crawl = service.enrich(lead)

            lead_id = upsert_lead(
                lead,
                social_links=sorted(
                    crawl.get("social_links", [])
                )
            )

            recovery = crawl.get("recovery_result", {})

            saved_evidence = save_contact_evidence(
                lead_id,
                recovery
            )

            found_count = len(recovery.get("found_contacts", []))
            review_count = len(recovery.get("review_required", []))
            rejected_count = len(recovery.get("rejected_contacts", []))

            print(
                f"[{index}/{len(leads)}] {lead.business_name} | "
                f"email={lead.email or '-'} | "
                f"phone={lead.phone or '-'} | "
                f"score={lead.score} | "
                f"evidence_saved={saved_evidence} | "
                f"FOUND={found_count} | "
                f"REVIEW={review_count} | "
                f"REJECTED={rejected_count}"
            )

        except Exception as exc:
            lead.notes = f"Pipeline error: {type(exc).__name__}"
            lead.score, lead.confidence = 0, "LOW"

            upsert_lead(lead)

            print(
                f"[{index}/{len(leads)}] ERROR "
                f"{lead.business_name}: {type(exc).__name__}"
            )

    print(
        "Done. Leads saved in contact_recovery "
        "and contact evidence saved in contact_evidence."
    )


def main():
    parser = argparse.ArgumentParser(
        description="Free-source business discovery and public contact recovery"
    )

    parser.add_argument(
        "--city",
        required=True,
        help="City/locality to search"
    )

    parser.add_argument(
        "--categories",
        nargs="+",
        default=["hotel", "restaurant", "cafe", "bakery"],
        help="OSM tag values to query"
    )

    args = parser.parse_args()

    run(args.city, args.categories)


if __name__ == "__main__":
    main()

