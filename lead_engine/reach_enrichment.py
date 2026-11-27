"""
Contact enrichment for approachable leads.

Crawls the websites of leads that have a website but are missing a phone or
email (and were never crawled), so website-only leads become directly
reachable. Results merge into the existing rows; evidence is stored.

    python -m lead_engine.reach_enrichment               # all candidates
    python -m lead_engine.reach_enrichment --limit 100 --hot-first
"""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from .discovery_state import create_discovery_job, init_discovery_state, update_discovery_job
from .enrichment import EnrichmentService
from .models import Lead
from .storage import get_connection, init_storage, save_contact_evidence, upsert_lead


CANDIDATE_SQL = """
    SELECT * FROM contact_recovery
    WHERE COALESCE(website, '') <> ''
      AND (COALESCE(phone, '') = '' OR COALESCE(email, '') = '')
      AND COALESCE(contact_source_urls, '[]') IN ('', '[]')
    ORDER BY (COALESCE(phone, '') = '' AND COALESCE(email, '') = '') DESC,
             COALESCE(buyer_fit_score, 0) DESC, id
"""

LEAD_FIELDS = (
    "business_name", "city", "category", "address", "phone", "email", "website",
    "source_url", "source_name", "osm_id", "confidence", "score", "notes",
    "latitude", "longitude",
)


def log(message):
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def _row_to_lead(row):
    values = {key: row[key] for key in LEAD_FIELDS if key in row.keys()}
    values = {k: ("" if v is None and k not in ("latitude", "longitude") else v) for k, v in values.items()}
    lead = Lead(**values)
    try:
        lead.contact_source_urls = json.loads(row["contact_source_urls"] or "[]")
    except (TypeError, ValueError):
        lead.contact_source_urls = []
    return lead


def find_candidates(limit=None):
    init_storage()
    sql = CANDIDATE_SQL + (" LIMIT ?" if limit else "")
    with get_connection() as con:
        rows = con.execute(sql, (int(limit),) if limit else ()).fetchall()
    return [_row_to_lead(row) for row in rows]


def run_reach_enrichment(limit=None, workers=6, job_id=None):
    leads = find_candidates(limit)
    log(f"{len(leads)} leads with a website but missing phone/email")
    if not leads:
        return {"crawled": 0, "gained_phone": 0, "gained_email": 0}

    init_discovery_state()
    if job_id is None:
        job_id = create_discovery_job(
            state="ENRICH: website contacts", batch_size=len(leads), batch_index=1, total_locations=len(leads),
        )
    update_discovery_job(job_id, status="RUNNING", error_message="Crawling lead websites for phone and email")

    service = EnrichmentService()
    before = {id(lead): (bool(lead.phone), bool(lead.email)) for lead in leads}
    stats = {"crawled": 0, "gained_phone": 0, "gained_email": 0, "evidence": 0}
    started = time.time()

    def enrich(lead):
        try:
            return service.enrich(lead)
        except Exception as exc:
            lead.contact_source_urls = [lead.website]  # mark as attempted
            lead.notes = (lead.notes or f"Crawl error: {type(exc).__name__}")[:500]
            return lead, {}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(enrich, lead) for lead in leads]
        for done, future in enumerate(as_completed(futures), 1):
            lead, crawl = future.result()
            if not lead.contact_source_urls:
                lead.contact_source_urls = [lead.website]  # never pick it again
            had_phone, had_email = before.get(id(lead), (True, True))
            stats["gained_phone"] += int(bool(lead.phone) and not had_phone)
            stats["gained_email"] += int(bool(lead.email) and not had_email)
            lead_id = upsert_lead(lead, social_links=sorted(crawl.get("social_links", [])))
            if crawl.get("recovery_result"):
                stats["evidence"] += save_contact_evidence(lead_id, crawl["recovery_result"])
            stats["crawled"] = done
            if done % 20 == 0 or done == len(leads):
                log(f"  {done}/{len(leads)} crawled · +{stats['gained_phone']} phones · +{stats['gained_email']} emails")
                update_discovery_job(
                    job_id, processed_locations=done, discovered_count=stats["gained_phone"] + stats["gained_email"],
                    saved_count=done, evidence_count=stats["evidence"],
                )

    summary = (
        f"Crawled {stats['crawled']} websites in {(time.time() - started) / 60:.1f} min: "
        f"+{stats['gained_phone']} phones, +{stats['gained_email']} emails"
    )
    log(summary)
    update_discovery_job(job_id, status="COMPLETED", error_message=summary)
    return stats


def main():
    parser = argparse.ArgumentParser(description="Crawl lead websites to find phone numbers and emails")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    run_reach_enrichment(limit=args.limit, workers=args.workers)


if __name__ == "__main__":
    main()
