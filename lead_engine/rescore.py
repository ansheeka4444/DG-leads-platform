"""
Re-apply the current buyer-fit model to every stored lead (no network).

Uses everything stored for a lead: name, category, notes, website domain,
email, social handles and the products named on its website. Inbound
enquiries keep their HIGH buyer-fit (only the ingredient flag is updated).

    python -m lead_engine.rescore            # update the database
    python -m lead_engine.rescore --dry-run  # only show the tier changes
"""

import argparse
from collections import Counter

from .size import update_size_scores
from .storage import REFRESH_COLUMNS, REFRESH_SQL, archive_junk, get_connection, init_storage, refresh_buyer_fit


def rescore_all(dry_run=False):
    init_storage()
    before, after = Counter(), Counter()
    ingredient_users = 0

    with get_connection() as con:
        rows = con.execute(
            f"SELECT {REFRESH_COLUMNS}, buyer_fit_tier FROM contact_recovery"
        ).fetchall()

        updates = []
        for row in rows:
            params = refresh_buyer_fit(None, row)
            old_tier = (row["buyer_fit_tier"] or "LOW").upper()
            kept = bool(params[3])  # inbound enquiry: buyer-fit unchanged
            before[old_tier] += 1
            after[old_tier if kept else params[6]] += 1
            ingredient_users += params[2]
            updates.append(params)

        big = None
        if not dry_run:
            con.executemany(REFRESH_SQL, updates)
            con.commit()
            big = update_size_scores(con)
    removed = archive_junk() if not dry_run else 0
    if not dry_run:
        from .lead_quality import update_all

        update_all()

    return {
        "total": len(rows),
        "before": dict(before),
        "after": dict(after),
        "ingredient_users": ingredient_users,
        "big": big,
        "removed": removed,
    }


def main():
    parser = argparse.ArgumentParser(description="Re-score all leads with the current buyer-fit model")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = rescore_all(dry_run=args.dry_run)
    print(f"Leads: {result['total']}")
    for tier in ("HIGH", "MEDIUM", "LOW"):
        print(f"  {tier:<6} {result['before'].get(tier, 0):>6} -> {result['after'].get(tier, 0):>6}")
    print(f"  Ingredient users (make products with sugar / jaggery): {result['ingredient_users']}")
    if result.get("removed"):
        print(f"  Removed (archived) non-buyer leads: {result['removed']}")
    if result["big"] is not None:
        print(f"  Big buyers by size (chains, companies, factories): {result['big']}")
    print("(dry run, nothing written)" if args.dry_run else "Database updated.")


if __name__ == "__main__":
    main()
