"""
Fast India-wide "hot lead" discovery.

Differences from the zone-based batch run (india_discovery.py):
- Queries only high-consumption buyer categories (manufacturers,
  wholesalers, confectioners, bakeries, dairies, caterers, ...), not the
  restaurant/hotel long tail.
- One Overpass query per city (wider radius) instead of a 3x3 zone grid.
- Scores every lead immediately; the slow website crawl only runs for
  hot candidates that are missing a phone or email, in a small thread pool.
- Checkpoints each city (HOT::<location>) so an interrupted run resumes.

Usage:
    python -m lead_engine.hot_discovery                  # all India
    python -m lead_engine.hot_discovery --state Bihar
    python -m lead_engine.hot_discovery --limit 5 --dry-run
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .discovery_state import (
    create_discovery_job,
    get_run_status,
    init_discovery_state,
    mark_completed,
    mark_failed,
    mark_started,
    update_discovery_job,
)
from .enrichment import EnrichmentService
from .india_locations import get_locations
from .pipeline import discover_osm, geocode_city
from .scoring import HOT_THRESHOLD, qualify_buyer, score_lead
from .storage import init_storage, save_contact_evidence, upsert_lead


HOT_CATEGORIES = [
    "food_industry",
    "sugar_mill",
    "wholesale",
    "confectionery",
    "confectionery_maker",
    "pastry",
    "chocolate",
    "bakery",
    "caterer",
    "dairy",
    "beverages",
    "ice_cream",
    "supermarket",
    "food",
    "spices",
    "deli",
]

DEFAULT_RADIUS_M = 15000
FALLBACK_RADIUS_M = 7000
DEFAULT_CRAWL_MIN_FIT = 60
DEFAULT_CRAWL_WORKERS = 6
NOMINATIM_INTERVAL_S = 1.1
MAX_RESULTS_PER_CITY = 2500


def _checkpoint(location):
    return f"HOT::{location}"


def _needs_crawl(lead, min_fit):
    return bool(
        lead.website
        and lead.buyer_fit_score >= min_fit
        and (not lead.phone or not lead.email)
    )


def _score_without_crawl(lead):
    lead.score, lead.confidence = score_lead(lead, None)
    fit = qualify_buyer(lead)
    lead.buyer_fit_score = fit["buyer_fit_score"]
    lead.buyer_fit_tier = fit["buyer_fit_tier"]
    lead.buyer_fit_keywords = fit["matched_keywords"]
    lead.buyer_fit_reasons = fit["reasons"]
    return lead


def _enrich(service, lead):
    try:
        return service.enrich(lead)
    except Exception as exc:  # crawl failure must not lose the lead
        lead.notes = f"Crawl error: {type(exc).__name__}"
        return _score_without_crawl(lead), {}


def _discover_city(location, radius):
    """Geocode + one Overpass query; retry once with a smaller radius."""
    center = geocode_city(location)
    time.sleep(NOMINATIM_INTERVAL_S)

    try:
        return discover_osm(
            location, HOT_CATEGORIES, radius=radius, center=center, query_timeout=50,
            max_results=MAX_RESULTS_PER_CITY,
        )
    except Exception as first_error:
        print(f"  Overpass failed at {radius}m ({first_error}); retrying smaller radius")
        time.sleep(5)
        return discover_osm(
            location, HOT_CATEGORIES, radius=FALLBACK_RADIUS_M, center=center, query_timeout=40,
            max_results=MAX_RESULTS_PER_CITY,
        )


def process_location(location, service, radius, crawl_min_fit, workers, save):
    leads = _discover_city(location, radius)
    for lead in leads:
        _score_without_crawl(lead)

    to_crawl = [lead for lead in leads if _needs_crawl(lead, crawl_min_fit)]
    crawls = {}

    if save and to_crawl:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_enrich, service, lead): lead for lead in to_crawl}
            for future in as_completed(futures):
                lead, crawl = future.result()
                crawls[id(lead)] = crawl

    stats = {"discovered": len(leads), "saved": 0, "hot": 0, "evidence": 0, "crawled": len(crawls)}

    for lead in leads:
        if lead.buyer_fit_score >= HOT_THRESHOLD:
            stats["hot"] += 1
        if not save:
            continue
        crawl = crawls.get(id(lead), {})
        lead_id = upsert_lead(lead, social_links=sorted(crawl.get("social_links", [])))
        stats["saved"] += 1
        if crawl.get("recovery_result"):
            stats["evidence"] += save_contact_evidence(lead_id, crawl["recovery_result"])

    return leads, stats


def run_hot_discovery(
    state=None,
    limit=None,
    radius=DEFAULT_RADIUS_M,
    crawl_min_fit=DEFAULT_CRAWL_MIN_FIT,
    workers=DEFAULT_CRAWL_WORKERS,
    delay=2.0,
    force=False,
    save=True,
    job_id=None,
):
    locations = [loc["query_location"] for loc in get_locations(state)]
    if limit:
        locations = locations[: int(limit)]

    if save:
        init_storage()
        init_discovery_state()
        if job_id is None:
            job_id = create_discovery_job(
                state=f"HOT: {state or 'ALL INDIA'}",
                batch_size=len(locations),
                batch_index=1,
                total_locations=len(locations),
            )

    print("===== HOT LEAD DISCOVERY =====")
    print("Scope:", state or "ALL INDIA", "| locations:", len(locations))
    print("Categories:", ", ".join(HOT_CATEGORIES))
    print(f"Radius: {radius}m | crawl when fit >= {crawl_min_fit} | workers: {workers}")

    totals = {"discovered": 0, "saved": 0, "hot": 0, "evidence": 0, "crawled": 0}
    processed = skipped = 0
    failed = []
    started = time.time()

    def report(status=None, error=None):
        if not job_id:
            return
        fields = dict(
            processed_locations=processed,
            skipped_locations=skipped,
            discovered_count=totals["discovered"],
            saved_count=totals["saved"],
            evidence_count=totals["evidence"],
            failed_locations=failed,
        )
        if status:
            fields["status"] = status
        if error is not None or status == "COMPLETED":
            fields["error_message"] = error
        update_discovery_job(job_id, **fields)

    report("RUNNING")

    for index, location in enumerate(locations, 1):
        checkpoint = _checkpoint(location)
        if save and not force:
            previous = get_run_status(checkpoint, HOT_CATEGORIES)
            if previous and previous.get("status") == "COMPLETED":
                skipped += 1
                processed += 1
                print(f"[{index}/{len(locations)}] SKIP (done) {location}")
                report()
                continue

        print(f"[{index}/{len(locations)}] {location}")
        if save:
            mark_started(checkpoint, HOT_CATEGORIES)

        try:
            service = EnrichmentService()
            _, stats = process_location(location, service, radius, crawl_min_fit, workers, save)
            for key in totals:
                totals[key] += stats[key]
            if save:
                mark_completed(checkpoint, HOT_CATEGORIES, stats["discovered"])
            print(
                f"  discovered={stats['discovered']} hot={stats['hot']} "
                f"crawled={stats['crawled']} saved={stats['saved']}"
            )
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            failed.append(location)
            print("  FAILED:", error)
            if save:
                mark_failed(checkpoint, HOT_CATEGORIES, error)

        processed += 1
        report()

        if index < len(locations) and delay:
            time.sleep(delay)

    elapsed = (time.time() - started) / 60
    print("\n===== HOT DISCOVERY SUMMARY =====")
    print(f"Locations: {processed} (skipped {skipped}, failed {len(failed)}) in {elapsed:.1f} min")
    print("Discovered:", totals["discovered"], "| hot:", totals["hot"], "| saved:", totals["saved"])
    if failed:
        print("Failed:", ", ".join(failed))

    report(
        "FAILED" if failed and len(failed) == len(locations) - skipped else "COMPLETED",
        f"{len(failed)} location(s) failed; rerun to retry them" if failed else None,
    )

    return {"job_id": job_id, "processed": processed, "skipped": skipped, "failed": failed, **totals}


def main():
    parser = argparse.ArgumentParser(description="Fast India-wide hot-lead discovery")
    parser.add_argument("--state", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--radius", type=int, default=DEFAULT_RADIUS_M)
    parser.add_argument("--crawl-min-fit", type=int, default=DEFAULT_CRAWL_MIN_FIT)
    parser.add_argument("--workers", type=int, default=DEFAULT_CRAWL_WORKERS)
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--force", action="store_true", help="Re-process completed cities")
    parser.add_argument("--dry-run", action="store_true", help="Discover and score without saving")
    args = parser.parse_args()

    run_hot_discovery(
        state=args.state,
        limit=args.limit,
        radius=args.radius,
        crawl_min_fit=args.crawl_min_fit,
        workers=args.workers,
        delay=args.delay,
        force=args.force,
        save=not args.dry_run,
    )


if __name__ == "__main__":
    main()
