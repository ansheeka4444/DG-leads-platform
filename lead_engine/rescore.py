"""
Re-apply the current buyer-fit model to every stored lead (no network).

    python -m lead_engine.rescore            # update the database
    python -m lead_engine.rescore --dry-run  # only show the tier changes
"""

import argparse
import json
from collections import Counter
from types import SimpleNamespace

from .scoring import qualify_buyer
from .storage import get_connection, init_storage


def rescore_all(dry_run=False):
    init_storage()
    before, after = Counter(), Counter()

    with get_connection() as con:
        rows = con.execute(
            "SELECT id, business_name, category, notes, phone, email, website, "
            "buyer_fit_tier FROM contact_recovery"
        ).fetchall()

        updates = []
        for row in rows:
            fit = qualify_buyer(SimpleNamespace(**dict(row)))
            before[(row["buyer_fit_tier"] or "LOW").upper()] += 1
            after[fit["buyer_fit_tier"]] += 1
            updates.append((
                fit["buyer_fit_score"],
                fit["buyer_fit_tier"],
                json.dumps(fit["matched_keywords"], ensure_ascii=False),
                json.dumps(fit["reasons"], ensure_ascii=False),
                row["id"],
            ))

        if not dry_run:
            con.executemany(
                "UPDATE contact_recovery SET buyer_fit_score = ?, buyer_fit_tier = ?, "
                "buyer_fit_keywords = ?, buyer_fit_reasons = ? WHERE id = ?",
                updates,
            )
            con.commit()

    return {"total": len(rows), "before": dict(before), "after": dict(after)}


def main():
    parser = argparse.ArgumentParser(description="Re-score all leads with the current buyer-fit model")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = rescore_all(dry_run=args.dry_run)
    print(f"Leads: {result['total']}")
    for tier in ("HIGH", "MEDIUM", "LOW"):
        print(f"  {tier:<6} {result['before'].get(tier, 0):>6} -> {result['after'].get(tier, 0):>6}")
    print("(dry run, nothing written)" if args.dry_run else "Database updated.")


if __name__ == "__main__":
    main()
