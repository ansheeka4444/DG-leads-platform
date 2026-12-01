"""
Full-India lead import from the Geofabrik OpenStreetMap extract.

Instead of querying the (often overloaded) public Overpass servers city by
city, this downloads the complete India extract once and scans it locally,
so every city, town and village with mapped businesses is covered.

Steps
1. Download india-latest.osm.pbf (~1.7 GB) to a local cache outside the
   project folder; re-used for EXTRACT_MAX_AGE_DAYS.
2. Fetch the 36 state/UT boundaries from Nominatim (one request, cached).
3. Scan the extract with pyosmium in three light passes (no node-location
   index, so memory stays low): business ways -> tagged nodes (businesses and
   places) -> reference nodes for way positions.
4. Assign each business a state (point in polygon) and a locality (nearest
   city/town, else its addr:city, else nearest village).
5. Score every lead, bulk-upsert, then crawl websites for the hottest leads
   that are missing a phone or email.

    python -m lead_engine.osm_extract                   # full India
    python -m lead_engine.osm_extract --include-horeca  # + restaurants/cafes/hotels
    python -m lead_engine.osm_extract --state Bihar --dry-run
"""

import argparse
import json
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from .config import USER_AGENT
from .discovery_state import create_discovery_job, init_discovery_state, update_discovery_job
from .enrichment import EnrichmentService
from .india_locations import get_states
from .models import Lead
from .normalization import normalize_email, normalize_phone, normalize_text, normalize_website
from .pipeline import osm_category
from .scoring import HOT_THRESHOLD, qualify_buyer, score_lead
from .storage import bulk_upsert_leads, init_storage, refresh_size_scores, save_contact_evidence, upsert_lead


CACHE_DIR = Path(
    os.getenv(
        "LEAD_ENGINE_OSM_DIR",
        Path(os.getenv("LOCALAPPDATA", Path.home())) / "DhampurGreen" / "osm",
    )
)
EXTRACT_URL = "https://download.geofabrik.de/asia/india-latest.osm.pbf"
EXTRACT_NAME = "india-latest.osm.pbf"
EXTRACT_MAX_AGE_DAYS = 7
NOMINATIM_LOOKUP = "https://nominatim.openstreetmap.org/lookup"

# OSM relation ids of the 36 states / UTs (names match india_locations).
STATE_RELATIONS = {
    "Andaman and Nicobar Islands": 2025855, "Andhra Pradesh": 2022095,
    "Arunachal Pradesh": 2027346, "Assam": 2025886, "Bihar": 1958982,
    "Chandigarh": 1942809, "Chhattisgarh": 1972004,
    "Dadra and Nagar Haveli and Daman and Diu": 1952530, "Delhi": 1942586,
    "Goa": 11251493, "Gujarat": 1949080, "Haryana": 1942601,
    "Himachal Pradesh": 364186, "Jammu and Kashmir": 1943188,
    "Jharkhand": 1960191, "Karnataka": 2019939, "Kerala": 2018151,
    "Ladakh": 5515045, "Lakshadweep": 2027460, "Madhya Pradesh": 1950071,
    "Maharashtra": 1950884, "Manipur": 2027869, "Meghalaya": 2027521,
    "Mizoram": 2029046, "Nagaland": 2027973, "Odisha": 1984022,
    "Puducherry": 107001, "Punjab": 1942686, "Rajasthan": 1942920,
    "Sikkim": 1791324, "Tamil Nadu": 96905, "Telangana": 3250963,
    "Tripura": 2026458, "Uttar Pradesh": 1942587, "Uttarakhand": 9987086,
    "West Bengal": 1960177,
}

# High-consumption buyers (B2B) + retail outlets (B2C).
LEAD_TAGS = {
    "shop": {
        "wholesale", "confectionery", "pastry", "chocolate", "bakery", "dairy",
        "beverages", "ice_cream", "supermarket", "food", "spices", "deli",
        "convenience", "general", "department_store", "variety_store",
        "health_food", "organic",
        # Ingredient users / sweetener resellers.
        "tea", "coffee", "frozen_food",
    },
    "craft": {"confectionery", "bakery", "caterer", "brewery", "distillery", "winery"},
    "industrial": {"food", "beverages", "sugar", "brewery", "distillery"},
    "amenity": {"ice_cream"},
}
HORECA_TAGS = {
    "amenity": {"restaurant", "cafe", "fast_food", "food_court"},
    "tourism": {"hotel", "motel", "guest_house", "resort"},
}

TOWN_PLACES = {"city", "town"}
VILLAGE_PLACES = {"village"}
TOWN_RADIUS_DEG = 0.15      # ~15 km
VILLAGE_RADIUS_DEG = 0.06   # ~6 km
STATE_EDGE_DEG = 0.05       # simplified borders: snap points just outside

DEFAULT_CRAWL_LIMIT = 400
DEFAULT_CRAWL_WORKERS = 6


def log(message):
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


# ---------------------------------------------------------------- downloads

def _lead_count():
    from .storage import get_connection

    with get_connection() as con:
        return con.execute("SELECT COUNT(*) FROM contact_recovery").fetchone()[0]


def ensure_extract(refresh=False):
    """Return the local extract path, downloading it when missing or stale."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / EXTRACT_NAME

    if path.exists() and not refresh:
        age = datetime.now(timezone.utc) - datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        if age < timedelta(days=EXTRACT_MAX_AGE_DAYS):
            log(f"Using cached extract ({path.stat().st_size / 1e9:.2f} GB, {age.days} day(s) old)")
            return path

    part = path.with_suffix(".pbf.part")
    offset = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": USER_AGENT}
    if offset:
        headers["Range"] = f"bytes={offset}-"

    log(f"Downloading {EXTRACT_URL} -> {path}")
    with requests.get(EXTRACT_URL, headers=headers, stream=True, timeout=60) as response:
        if response.status_code == 200:
            offset = 0  # server ignored the range request
        elif response.status_code != 206:
            response.raise_for_status()
        total = offset + int(response.headers.get("Content-Length", 0))
        done, last = offset, time.time()
        with part.open("ab" if offset else "wb") as file:
            for chunk in response.iter_content(chunk_size=1 << 20):
                file.write(chunk)
                done += len(chunk)
                if time.time() - last > 15:
                    log(f"  {done / 1e9:.2f} / {total / 1e9:.2f} GB")
                    last = time.time()

    part.replace(path)
    return path


def load_state_shapes(refresh=False):
    """{state name: prepared shapely geometry}, cached as GeoJSON."""
    from shapely import prepare
    from shapely.geometry import shape

    cache = CACHE_DIR / "india_states.geojson"
    if refresh or not cache.exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        response = requests.get(
            NOMINATIM_LOOKUP,
            params={
                "osm_ids": ",".join(f"R{rid}" for rid in STATE_RELATIONS.values()),
                "format": "geojson",
                "polygon_geojson": 1,
                "polygon_threshold": 0.003,
            },
            headers={"User-Agent": USER_AGENT},
            timeout=120,
        )
        response.raise_for_status()
        cache.write_text(response.text, encoding="utf-8")

    by_id = {rid: name for name, rid in STATE_RELATIONS.items()}
    shapes = {}
    for feature in json.loads(cache.read_text(encoding="utf-8"))["features"]:
        name = by_id.get(int(feature["properties"].get("osm_id", 0)))
        if name:
            geometry = shape(feature["geometry"])
            prepare(geometry)
            shapes[name] = geometry

    missing = set(STATE_RELATIONS) - set(shapes)
    if missing:
        raise RuntimeError(f"State boundaries missing: {sorted(missing)}")
    return shapes


# ------------------------------------------------------------------ scanning

def _tags(obj):
    return {tag.k: tag.v for tag in obj.tags}


def _matches(tags, tag_sets):
    return any(tags.get(key) in values for key, values in tag_sets.items())


def _business(tags, osm_id, lat=None, lon=None, ref=None):
    return {"tags": tags, "osm_id": osm_id, "lat": lat, "lon": lon, "ref": ref}


def scan_extract(pbf_path, tag_sets):
    """Return (businesses, places) from the extract in three filtered passes."""
    import osmium

    keys = sorted(tag_sets)
    pbf = str(pbf_path)
    businesses, places = [], []

    log("Pass 1/3: business buildings and areas (ways)")
    for way in osmium.FileProcessor(pbf, osmium.osm.WAY).with_filter(osmium.filter.KeyFilter(*keys)):
        tags = _tags(way)
        if tags.get("name") and _matches(tags, tag_sets) and len(way.nodes):
            businesses.append(_business(tags, f"way:{way.id}", ref=way.nodes[0].ref))
    log(f"  {len(businesses)} business ways")

    log("Pass 2/3: business points and city/town/village names (nodes)")
    for node in osmium.FileProcessor(pbf, osmium.osm.NODE).with_filter(osmium.filter.KeyFilter(*keys, "place")):
        tags = _tags(node)
        place = tags.get("place")
        if place in TOWN_PLACES or place in VILLAGE_PLACES:
            name = tags.get("name:en") or tags.get("name")
            if name:
                places.append((name, place, node.location.lat, node.location.lon))
        if tags.get("name") and _matches(tags, tag_sets):
            businesses.append(_business(tags, f"node:{node.id}", node.location.lat, node.location.lon))
    log(f"  {len(businesses)} businesses, {len(places)} places")

    needed = {b["ref"] for b in businesses if b["ref"] is not None}
    log(f"Pass 3/3: positions for {len(needed)} business ways")
    positions = {}
    for node in osmium.FileProcessor(pbf, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(needed)):
        positions[node.id] = (node.location.lat, node.location.lon)
    for b in businesses:
        if b["ref"] is not None and b["ref"] in positions:
            b["lat"], b["lon"] = positions[b["ref"]]

    return [b for b in businesses if b["lat"] is not None], places


# ---------------------------------------------------------------- assignment

def assign_states(businesses, state_shapes):
    import numpy as np
    from shapely import STRtree, points

    names = list(state_shapes)
    tree = STRtree([state_shapes[n] for n in names])
    pts = points([(b["lon"], b["lat"]) for b in businesses])

    states = [None] * len(businesses)
    inside_point, inside_state = tree.query(pts, predicate="within")
    for p, s in zip(inside_point, inside_state):
        states[p] = names[s]

    unassigned = np.array([i for i, s in enumerate(states) if s is None], dtype=int)
    if len(unassigned):
        idx, _ = tree.query_nearest(pts[unassigned], max_distance=STATE_EDGE_DEG, return_distance=True, all_matches=False)
        for p, s in zip(idx[0], idx[1]):
            states[unassigned[p]] = names[s]
    return states


def assign_localities(businesses, places):
    """Nearest city/town (else addr:city, else nearest village) per business."""
    from shapely import STRtree, points

    towns = [p for p in places if p[1] in TOWN_PLACES]
    villages = [p for p in places if p[1] in VILLAGE_PLACES]
    pts = points([(b["lon"], b["lat"]) for b in businesses])

    def nearest(group, max_distance=None):
        found = [None] * len(businesses)
        if not group:
            return found
        tree = STRtree(points([(p[3], p[2]) for p in group]))
        kwargs = {"all_matches": False, "return_distance": True}
        if max_distance:
            kwargs["max_distance"] = max_distance
        idx, _ = tree.query_nearest(pts, **kwargs)
        for b, g in zip(idx[0], idx[1]):
            found[b] = group[g][0]
        return found

    near_town = nearest(towns, TOWN_RADIUS_DEG)
    near_village = nearest(villages, VILLAGE_RADIUS_DEG)
    any_town = nearest(towns)

    localities = []
    for i, b in enumerate(businesses):
        addr_city = (b["tags"].get("addr:city") or "").strip()
        if addr_city.isdigit() or len(addr_city) > 40:
            addr_city = ""
        localities.append(
            near_town[i] or (addr_city.title() if addr_city else None) or near_village[i] or any_town[i] or "Unknown"
        )
    return localities


# OSM stores contacts under several keys; values may hold several entries ("a; b").
PHONE_KEYS = ("phone", "contact:phone", "mobile", "contact:mobile", "phone:mobile", "contact:whatsapp", "whatsapp")
EMAIL_KEYS = ("email", "contact:email")
WEBSITE_KEYS = ("website", "contact:website", "url", "contact:url", "brand:website")
SOCIAL_KEYS = {
    "facebook": "https://www.facebook.com/", "contact:facebook": "https://www.facebook.com/",
    "instagram": "https://www.instagram.com/", "contact:instagram": "https://www.instagram.com/",
    "contact:twitter": "https://x.com/", "twitter": "https://x.com/",
    "contact:linkedin": "https://www.linkedin.com/company/", "contact:youtube": "https://www.youtube.com/",
}


def _first_tag(tags, keys):
    for key in keys:
        for value in str(tags.get(key) or "").replace(",", ";").split(";"):
            if value.strip():
                return value.strip()
    return ""


def _first_phone(tags):
    for key in PHONE_KEYS:
        for value in str(tags.get(key) or "").replace(",", ";").replace("/", ";").split(";"):
            phone = normalize_phone(value.strip())
            if phone:
                return phone
    return ""


def _social_links(tags):
    links = []
    for key, base in SOCIAL_KEYS.items():
        value = str(tags.get(key) or "").strip()
        if not value:
            continue
        url = value if value.startswith(("http://", "https://")) else base + value.lstrip("@/")
        if url not in links:
            links.append(url)
    return links


def to_lead(business, locality, state):
    tags = business["tags"]
    address = ", ".join(
        tags[k] for k in (
            "addr:housenumber", "addr:street", "addr:suburb",
            "addr:city", "addr:district", "addr:postcode",
        ) if tags.get(k)
    )
    kind, _, number = business["osm_id"].partition(":")
    lead = Lead(
        business_name=normalize_text(tags.get("name", "")),
        city=f"{locality}, {state}, India",
        category=osm_category(tags),
        address=address,
        phone=_first_phone(tags),
        email=normalize_email(_first_tag(tags, EMAIL_KEYS)),
        website=normalize_website(_first_tag(tags, WEBSITE_KEYS)),
        source_name="OpenStreetMap",
        source_url=f"https://www.openstreetmap.org/{kind}/{number}",
        osm_id=business["osm_id"],
        latitude=business["lat"],
        longitude=business["lon"],
    )
    lead.social_links = _social_links(tags)
    lead.score, lead.confidence = score_lead(lead, None)
    fit = qualify_buyer(lead)
    lead.buyer_fit_score = fit["buyer_fit_score"]
    lead.buyer_fit_tier = fit["buyer_fit_tier"]
    lead.buyer_fit_keywords = fit["matched_keywords"]
    lead.buyer_fit_reasons = fit["reasons"]
    return lead


# --------------------------------------------------------------------- run

def _crawl_hot_leads(leads, limit, workers, report):
    candidates = sorted(
        (l for l in leads if l.website and l.buyer_fit_score >= HOT_THRESHOLD and (not l.phone or not l.email)),
        key=lambda l: -l.buyer_fit_score,
    )[:limit]
    if not candidates:
        return 0, 0

    log(f"Crawling websites of {len(candidates)} hot leads missing phone/email")
    service = EnrichmentService()
    evidence = 0

    def enrich(lead):
        try:
            return service.enrich(lead)
        except Exception:
            return lead, {}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(enrich, lead) for lead in candidates]
        for done, future in enumerate(as_completed(futures), 1):
            lead, crawl = future.result()
            lead_id = upsert_lead(lead, social_links=sorted(crawl.get("social_links", [])))
            if crawl.get("recovery_result"):
                evidence += save_contact_evidence(lead_id, crawl["recovery_result"])
            if done % 25 == 0:
                log(f"  crawled {done}/{len(candidates)}")
                report(evidence=evidence)
    return len(candidates), evidence


def run_india_import(
    state=None,
    include_horeca=False,
    crawl_limit=DEFAULT_CRAWL_LIMIT,
    workers=DEFAULT_CRAWL_WORKERS,
    refresh_extract=False,
    save=True,
    job_id=None,
):
    started = time.time()
    scope = [s for s in get_states() if not state or s.lower() == state.strip().lower()]
    if not scope:
        raise ValueError(f"Unknown state: {state}")

    if save:
        init_storage()
        init_discovery_state()
        if job_id is None:
            job_id = create_discovery_job(
                state=f"OSM IMPORT: {scope[0] if state else 'ALL INDIA'}",
                batch_size=len(scope), batch_index=1, total_locations=len(scope),
            )

    counters = {"processed": 0, "discovered": 0, "saved": 0, "evidence": 0}
    keep = object()  # sentinel: leave the job's message unchanged

    def report(status=None, error=keep, **values):
        counters.update(values)
        if not job_id:
            return
        fields = dict(
            processed_locations=counters["processed"],
            discovered_count=counters["discovered"],
            saved_count=counters["saved"],
            evidence_count=counters["evidence"],
        )
        if status:
            fields["status"] = status
        if error is not keep:
            fields["error_message"] = error
        update_discovery_job(job_id, **fields)

    try:
        report("RUNNING", error="Downloading / reading the India OpenStreetMap extract")
        pbf = ensure_extract(refresh=refresh_extract)
        shapes = load_state_shapes()

        tag_sets = {k: set(v) for k, v in LEAD_TAGS.items()}
        if include_horeca:
            for key, values in HORECA_TAGS.items():
                tag_sets.setdefault(key, set()).update(values)

        businesses, places = scan_extract(pbf, tag_sets)
        log("Assigning states and localities")
        states = assign_states(businesses, shapes)
        localities = assign_localities(businesses, places)

        horeca_categories = {v for values in HORECA_TAGS.values() for v in values}
        dropped = 0
        by_state = defaultdict(list)
        for business, st, locality in zip(businesses, states, localities):
            if st in scope:
                lead = to_lead(business, locality, st)
                # Restaurants / cafes / hotels are numerous: keep only reachable ones
                # (phone, email or website) so the list stays efficient to work.
                if (include_horeca and lead.category in horeca_categories
                        and not (lead.phone or lead.email or lead.website)):
                    dropped += 1
                    continue
                by_state[st].append(lead)
        if dropped:
            log(f"{dropped} restaurants / cafes / hotels without any contact skipped")

        total = sum(len(v) for v in by_state.values())
        log(f"{total} leads inside scope ({len(businesses) - total} outside India/state scope skipped)")
        report(discovered=total, error=None)

        all_leads = []
        before = _lead_count() if save else 0
        for st in scope:
            leads = by_state.get(st, [])
            if save and leads:
                bulk_upsert_leads(leads)
            all_leads.extend(leads)
            hot = sum(l.buyer_fit_score >= HOT_THRESHOLD for l in leads)
            towns = len({l.city for l in leads})
            log(f"  {st}: {len(leads)} leads, {hot} hot, {towns} localities")
            # "saved" = NEW leads; businesses already in the list are only refreshed.
            report(processed=counters["processed"] + 1, saved=(_lead_count() - before) if save else 0)

        crawled = 0
        if save and crawl_limit:
            crawled, evidence = _crawl_hot_leads(all_leads, crawl_limit, workers, report)
            report(evidence=evidence)

        if save:
            refresh_size_scores()
        tiers = Counter(l.buyer_fit_tier for l in all_leads)
        new = counters["saved"]
        summary = (
            f"{new:,} new leads added, {max(0, total - new):,} already in your list were refreshed "
            f"(from {len(by_state)} states, {len({l.city for l in all_leads}):,} localities); "
            f"{crawled} hot-lead websites visited for missing phone / email"
        )
        log(f"Done in {(time.time() - started) / 60:.1f} min: {summary}")
        report("COMPLETED", error=summary)
        return {"job_id": job_id, "total": total, "tiers": dict(tiers), "crawled": crawled,
                "states": {st: len(v) for st, v in by_state.items()}}

    except Exception as exc:
        report("FAILED", error=f"{type(exc).__name__}: {exc}")
        raise


def main():
    parser = argparse.ArgumentParser(description="Import leads for all of India from the OSM extract")
    parser.add_argument("--state", default=None, help="Limit to one state/UT")
    parser.add_argument("--include-horeca", action="store_true", help="Also import restaurants, cafes and hotels")
    parser.add_argument("--crawl-limit", type=int, default=DEFAULT_CRAWL_LIMIT,
                        help="Max hot leads whose websites are crawled for contacts (0 = skip)")
    parser.add_argument("--workers", type=int, default=DEFAULT_CRAWL_WORKERS)
    parser.add_argument("--refresh-extract", action="store_true", help="Force a fresh download")
    parser.add_argument("--dry-run", action="store_true", help="Scan and score without saving")
    args = parser.parse_args()

    run_india_import(
        state=args.state,
        include_horeca=args.include_horeca,
        crawl_limit=args.crawl_limit,
        workers=args.workers,
        refresh_extract=args.refresh_extract,
        save=not args.dry_run,
    )


if __name__ == "__main__":
    main()
