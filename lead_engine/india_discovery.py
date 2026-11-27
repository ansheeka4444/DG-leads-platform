"""
India-wide batch discovery with zone-level checkpoint tracking.

Modes:
- Default: dry-run planning
- --run: live zone discovery, preview only
- --run --save: live discovery + enrichment + persistence + checkpoints
"""

import argparse
import time

from .india_locations import (
    get_locations,
    get_location_batches,
    generate_search_zones,
)
from .discovery_engine import create_default_engine
from .pipeline import geocode_city
from .storage import (
    init_storage,
    upsert_lead,
    save_contact_evidence,
)
from .enrichment import EnrichmentService
from .discovery_state import (
    init_discovery_state,
    mark_started,
    mark_completed,
    mark_failed,
    get_run_status,
    get_run_summary,
    update_discovery_job,
)


TARGET_CATEGORIES = [
    "wholesale",
    "supermarket",
    "food",
    "bakery",
    "confectionery",
    "restaurant",
    "cafe",
    "hotel",
]

ZONE_SPACING_KM = 10.0
ZONE_ROWS = 3
ZONE_COLUMNS = 3


def show_plan(state=None, batch_size=10, batch_index=1):
    batches = get_location_batches(batch_size=batch_size, state=state)

    print("\n===== INDIA DISCOVERY DRY RUN =====")
    print("State filter:", state or "ALL INDIA")
    print("Total locations:", len(get_locations(state=state)))
    print("Batch size:", batch_size)
    print("Total batches:", len(batches))
    print("Selected batch:", batch_index)
    print("Categories:", ", ".join(TARGET_CATEGORIES))
    print(
        "Zone plan:",
        f"{ZONE_ROWS}x{ZONE_COLUMNS} grid per city",
    )

    if not batches:
        print("No locations available.")
        return

    if batch_index < 1 or batch_index > len(batches):
        print(f"Invalid batch number. Choose 1 to {len(batches)}.")
        return

    selected_batch = batches[batch_index - 1]

    print("\n===== SELECTED LOCATIONS =====")

    for i, location in enumerate(selected_batch, 1):
        print(f"{i}. {location['query_location']}")

    print("\nDry run only. No discovery requests were made.")
    print("To run actual discovery, pass --run.")


def run_batch(
    state=None,
    batch_size=10,
    batch_index=1,
    delay=3.0,
    save=False,
    force=False,
    job_id=None,
    custom_location=None,
):
    custom_location = " ".join(
        str(custom_location or "").strip().split()
    )

    if custom_location:
        if state:
            raise ValueError(
                "Choose either a state batch or a custom location"
            )

        location_query = custom_location
        if not location_query.lower().endswith(", india"):
            location_query = f"{location_query}, India"

        batches = [[{"query_location": location_query}]]
        batch_size = 1
        batch_index = 1
    else:
        batches = get_location_batches(
            batch_size=batch_size,
            state=state,
        )

    if not batches:
        print("No locations available.")
        return

    if batch_index < 1 or batch_index > len(batches):
        print(f"Invalid batch number. Choose 1 to {len(batches)}.")
        return

    selected_batch = batches[batch_index - 1]

    if save:
        init_storage()
        init_discovery_state()

    print("\n===== INDIA DISCOVERY RUN =====")
    print("State filter:", state or "ALL INDIA")
    print(f"Batch: {batch_index}/{len(batches)}")
    print("Locations in batch:", len(selected_batch))
    print("Categories:", ", ".join(TARGET_CATEGORIES))
    print("Save to database:", save)
    print("Force reprocess completed:", force)
    print(
        "Zones per location:",
        f"{ZONE_ROWS}x{ZONE_COLUMNS}",
    )
    print("Zone spacing (km):", ZONE_SPACING_KM)

    total_discovered = 0
    total_saved = 0
    total_evidence_saved = 0
    skipped = 0
    skipped_zones = 0
    processed = 0
    failed_locations = []

    if job_id:
        update_discovery_job(
            job_id,
            status="RUNNING",
            processed_locations=0,
            skipped_locations=0,
            discovered_count=0,
            saved_count=0,
            evidence_count=0,
            failed_locations=[],
            error_message=None,
        )

    service = EnrichmentService() if save else None
    discovery_engine = create_default_engine()

    for index, location in enumerate(selected_batch, 1):
        city_query = location["query_location"]
        checkpoint_location = (
            f"CUSTOM::{city_query}" if custom_location else city_query
        )
        city_discovered = 0
        city_saved = 0
        city_evidence = 0
        zone_failures = []

        print(
            f"\n[{index}/{len(selected_batch)}] "
            f"Preparing zones: {city_query}"
        )

        try:
            center = geocode_city(city_query)

            if not center or len(center) != 2:
                raise RuntimeError(
                    "City geocoding returned no valid coordinates"
                )

            zones = generate_search_zones(
                center_lat=float(center[0]),
                center_lon=float(center[1]),
                spacing_km=ZONE_SPACING_KM,
                rows=ZONE_ROWS,
                columns=ZONE_COLUMNS,
            )

            if not zones:
                raise RuntimeError("No search zones were generated")

        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            print(f"CITY PREPARATION FAILED: {error}")

            if save:
                mark_failed(checkpoint_location, TARGET_CATEGORIES, error)

            failed_locations.append(city_query)
            processed += 1

            if job_id:
                update_discovery_job(
                    job_id,
                    processed_locations=processed,
                    skipped_locations=skipped,
                    discovered_count=total_discovered,
                    saved_count=total_saved,
                    evidence_count=total_evidence_saved,
                    failed_locations=failed_locations,
                )

            continue

        print(f"City center: {center[0]}, {center[1]}")
        print("Generated zones:", len(zones))

        completed_zone_count = 0

        if save:
            mark_started(checkpoint_location, TARGET_CATEGORIES)

        for zone_index, zone in enumerate(zones, 1):
            zone_id = zone["zone_id"]
            zone_checkpoint = f"ZONE::{checkpoint_location}::{zone_id}"

            if save and not force:
                previous = get_run_status(
                    zone_checkpoint,
                    TARGET_CATEGORIES,
                )

                if previous and previous.get("status") == "COMPLETED":
                    completed_zone_count += 1
                    skipped_zones += 1
                    print(
                        f"  [{zone_index}/{len(zones)}] "
                        f"SKIPPED completed zone: {zone_id}"
                    )
                    continue

            print(
                f"\n  [{zone_index}/{len(zones)}] "
                f"Searching zone {zone_id}"
            )
            print(
                "  Coordinates:",
                zone["latitude"],
                zone["longitude"],
            )
            print("  Radius:", zone["radius_m"], "meters")

            if save:
                mark_started(zone_checkpoint, TARGET_CATEGORIES)

            try:
                leads = discovery_engine.discover(
                    city=city_query,
                    categories=TARGET_CATEGORIES,
                    center=(
                        zone["latitude"],
                        zone["longitude"],
                    ),
                    radius=zone["radius_m"],
                )

                provider_errors = discovery_engine.get_errors()
                provider_error = None

                if provider_errors:
                    details = "; ".join(
                        f"{item['source_id']}: {item['error']}"
                        for item in provider_errors
                    )
                    provider_error = (
                        f"Discovery provider failure: {details}"
                    )
                    print("  PROVIDER WARNING:", provider_error)

                count = len(leads)
                city_discovered += count
                total_discovered += count

                print("  Discovered:", count)

                for lead in leads[:5]:
                    print(
                        f"    - {lead.business_name} | "
                        f"{lead.category or 'Unknown'}"
                    )

                if count > 5:
                    print(f"    ... and {count - 5} more")

                saved_here = 0
                evidence_here = 0
                lead_failures = 0

                if save:
                    for lead_index, lead in enumerate(leads, 1):
                        try:
                            lead, crawl = service.enrich(lead)

                            lead_id = upsert_lead(
                                lead,
                                social_links=sorted(
                                    crawl.get("social_links", [])
                                ),
                            )

                            recovery = crawl.get(
                                "recovery_result",
                                {},
                            )

                            evidence_saved = save_contact_evidence(
                                lead_id,
                                recovery,
                            )

                            saved_here += 1
                            evidence_here += evidence_saved

                            print(
                                f"    [{lead_index}/{count}] "
                                f"{lead.business_name} | "
                                f"email={lead.email or '-'} | "
                                f"phone={lead.phone or '-'} | "
                                f"score={lead.score} | "
                                f"evidence={evidence_saved}"
                            )

                        except Exception as exc:
                            lead_failures += 1

                            print(
                                f"    ENRICHMENT FAILED: "
                                f"{lead.business_name} | "
                                f"{type(exc).__name__}: {exc}"
                            )

                            try:
                                upsert_lead(lead)
                                saved_here += 1
                                print(
                                    "    Raw lead saved as fallback."
                                )
                            except Exception as storage_exc:
                                print(
                                    "    RAW SAVE FAILED: "
                                    f"{type(storage_exc).__name__}: "
                                    f"{storage_exc}"
                                )

                    city_saved += saved_here
                    city_evidence += evidence_here
                    total_saved += saved_here
                    total_evidence_saved += evidence_here

                    print("  Leads saved:", saved_here)
                    print("  Evidence records:", evidence_here)
                    print("  Lead processing failures:", lead_failures)

                    failure_reasons = []

                    if provider_error:
                        failure_reasons.append(provider_error)

                    if lead_failures:
                        failure_reasons.append(
                            f"{lead_failures} lead(s) failed "
                            "enrichment or persistence"
                        )

                    if failure_reasons:
                        error = "; ".join(failure_reasons)
                        mark_failed(
                            zone_checkpoint,
                            TARGET_CATEGORIES,
                            error,
                        )
                        zone_failures.append(
                            f"{zone_id}: {error}"
                        )
                        print("  Zone checkpoint: FAILED - retry required")

                    else:
                        mark_completed(
                            zone_checkpoint,
                            TARGET_CATEGORIES,
                            count,
                        )
                        completed_zone_count += 1
                        print("  Zone checkpoint: COMPLETED")

                else:
                    if provider_error:
                        zone_failures.append(
                            f"{zone_id}: {provider_error}"
                        )
                        print("  Zone result: FAILED - provider error")
                    else:
                        completed_zone_count += 1

                if count == 0:
                    print(
                        "  No named businesses returned in this zone."
                    )

            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                print(f"  ZONE FAILED: {error}")

                if save:
                    mark_failed(
                        zone_checkpoint,
                        TARGET_CATEGORIES,
                        error,
                    )

                zone_failures.append(f"{zone_id}: {error}")

            if zone_index < len(zones) and delay:
                time.sleep(delay)

        if save:
            if not zone_failures and completed_zone_count == len(zones):
                mark_completed(
                    checkpoint_location,
                    TARGET_CATEGORIES,
                    city_discovered,
                )
                print(
                    f"\nCity checkpoint: COMPLETED "
                    f"({completed_zone_count}/{len(zones)} zones)"
                )
            else:
                error = (
                    f"{len(zone_failures)} zone(s) failed; "
                    f"{completed_zone_count}/{len(zones)} zones completed"
                )
                mark_failed(
                    checkpoint_location,
                    TARGET_CATEGORIES,
                    error,
                )
                failed_locations.append(city_query)

                print("\nCity checkpoint: FAILED - retry required")
                for failure in zone_failures:
                    print("  -", failure)

        total_city_zones = len(zones)
        print(
            f"\nCity summary: {city_query} | "
            f"zones={completed_zone_count}/{total_city_zones} | "
            f"discovered={city_discovered} | "
            f"saved={city_saved} | skipped_zones={skipped_zones}"
        )

        processed += 1

        if job_id:
            update_discovery_job(
                job_id,
                processed_locations=processed,
                skipped_locations=skipped,
                discovered_count=total_discovered,
                saved_count=total_saved,
                evidence_count=total_evidence_saved,
                failed_locations=failed_locations,
            )

        if index < len(selected_batch) and delay:
            time.sleep(delay)

    print("\n===== BATCH SUMMARY =====")
    print("Locations processed:", processed - skipped)
    print("Locations skipped:", skipped)
    print("Zones skipped (resume):", skipped_zones)
    print("Total discovered:", total_discovered)
    print("Total leads saved:", total_saved)
    print("Total evidence records saved:", total_evidence_saved)
    print("Failed locations:", len(failed_locations))

    if failed_locations:
        print("\nFailed location list:")
        for failed in failed_locations:
            print("  -", failed)

    if save:
        print("\n===== CHECKPOINT SUMMARY =====")
        print(get_run_summary())
        print("\nSaved to configured lead database.")
        print("Website enrichment and contact recovery were enabled.")

    summary = {
        "total_locations": len(selected_batch),
        "processed_locations": processed,
        "skipped_locations": skipped,
        "skipped_zones": skipped_zones,
        "discovered_count": total_discovered,
        "saved_count": total_saved,
        "evidence_count": total_evidence_saved,
        "failed_locations": failed_locations,
    }

    if job_id:
        update_discovery_job(
            job_id,
            status="FAILED" if failed_locations else "COMPLETED",
            processed_locations=processed,
            skipped_locations=skipped,
            discovered_count=total_discovered,
            saved_count=total_saved,
            evidence_count=total_evidence_saved,
            failed_locations=failed_locations,
            error_message=(
                f"{len(failed_locations)} location(s) failed"
                if failed_locations else None
            ),
        )

    return summary


def main():
    parser = argparse.ArgumentParser(
        description="India-wide batch business lead discovery"
    )

    parser.add_argument("--state", default=None)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--delay", type=float, default=3.0)

    args = parser.parse_args()

    if args.batch_size < 1:
        parser.error("--batch-size must be at least 1")

    if args.batch < 1:
        parser.error("--batch must be at least 1")

    if args.delay < 0:
        parser.error("--delay cannot be negative")

    if args.save and not args.run:
        parser.error("--save requires --run")

    if args.force and not args.save:
        parser.error("--force requires --save")

    if args.run:
        run_batch(
            state=args.state,
            batch_size=args.batch_size,
            batch_index=args.batch,
            delay=args.delay,
            save=args.save,
            force=args.force,
        )
    else:
        show_plan(
            state=args.state,
            batch_size=args.batch_size,
            batch_index=args.batch,
        )


if __name__ == "__main__":
    main()

