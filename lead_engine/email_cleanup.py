"""
Remove email addresses that cannot receive mail.

An address is taken off its leads (the lead, phone and history stay) when

  bounced        Gmail reported that it could not be delivered
  dead_domain    two addresses of the same company domain bounced
  invalid        not a possible address, or its domain has no mail server
  foreign        business address in another country (map leads only)
  wrong_contact  looked-up person at another company, or a personal mailbox that
                 is not proven to belong to the lead's company

Removed addresses are kept in the removed_emails table with their leads, so
they are never emailed again even when a website scan finds them again, and
restore() can put one back.

    python -m lead_engine.email_cleanup --dry-run
    python -m lead_engine.email_cleanup --csv removed.csv
"""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

from .scoring import FREE_MAIL_DOMAINS
from .storage import get_connection, init_storage

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS removed_emails (
    email TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    detail TEXT,
    leads TEXT,
    removed_at TEXT NOT NULL
)
"""
REASONS = {
    "bounced": "Bounced: address does not accept mail",
    "dead_domain": "Company domain bounced for two addresses",
    "invalid": "Not a working address",
    "foreign": "Business in another country",
    "wrong_contact": "Looked-up person not confirmed at this company",
}
# Wrong for this lead, but not proven undeliverable: never a global block.
LEAD_ONLY = ("wrong_contact",)
BOUNCE_RE = re.compile(r"Email bounced:\s*(\S+@\S+)")


def _table(con):
    con.execute(CREATE_TABLE)


def blocked_addresses(con=None):
    """Addresses that must never be emailed."""
    if con is None:
        init_storage()
        with get_connection() as own:
            return blocked_addresses(own)
    _table(con)
    marks = ", ".join("?" for _ in LEAD_ONLY)
    return {r["email"] for r in con.execute(f"SELECT email FROM removed_emails WHERE reason NOT IN ({marks})", LEAD_ONLY)}


def is_blocked(address):
    return (address or "").strip().lower() in blocked_addresses()


def bounced_addresses(con):
    out = set()
    for row in con.execute("SELECT notes FROM lead_activities WHERE notes LIKE 'Email bounced:%'"):
        match = BOUNCE_RE.search(row["notes"] or "")
        if match:
            out.add(match.group(1).lower().rstrip(".,"))
    return out


def find(con, deep=False):
    """[(lead_id, column, address, reason, detail)] to take off leads.

    ``deep`` also checks mail servers (DNS) and looked-up contacts; the
    automatic run only acts on bounces, so a network problem removes nothing."""
    from . import lead_quality
    from .email_quality import check_many, confirm_dead, normalise

    rows = [dict(r) for r in con.execute(
        "SELECT l.id, l.email, l.website, l.business_name, l.source_name, o.contact_email FROM contact_recovery l "
        "LEFT JOIN lead_outreach o ON o.lead_id = l.id WHERE l.email LIKE '%@%' OR o.contact_email LIKE '%@%'")]
    bounced = bounced_addresses(con)
    blocked = blocked_addresses(con)
    by_domain = defaultdict(set)
    for address in bounced:
        by_domain[address.rsplit("@", 1)[1]].add(address)
    dead = {d for d, found in by_domain.items() if len(found) >= 2 and d not in FREE_MAIL_DOMAINS}

    ctx = lead_quality.Context(con) if deep else None
    checks = {}
    if deep:
        checks = check_many([a for r in rows for a in ((r["email"] or "").strip(), (r["contact_email"] or "").strip())
                             if "@" in a])
        suspects = {normalise(a)[0].rsplit("@", 1)[1] for a, (_, why) in checks.items() if "mail server" in why}
        alive = suspects - confirm_dead(suspects)
        checks = {a: (a, "") if "mail server" in why and normalise(a)[0].rsplit("@", 1)[1] in alive else (ok, why)
                  for a, (ok, why) in checks.items()}

    hits = []
    for row in rows:
        for column in ("email", "contact_email"):
            raw = (row[column] or "").strip()
            address = raw.lower()
            if "@" not in address:
                continue
            fixed = normalise(address)[0]
            domain = fixed.rsplit("@", 1)[1]
            reason = detail = None
            if address in bounced or address in blocked:
                reason = "bounced"
            elif domain in dead:
                reason = "dead_domain"
            elif deep:
                problem = checks.get(raw, (raw, ""))[1]
                looked_up = ctx.looked_up.get((row["id"], address)) if column == "contact_email" else None
                inbound = row["source_name"] == lead_quality.INBOUND_FORM and column == "email"
                if problem:
                    reason, detail = "invalid", problem
                elif lead_quality.email_desk(fixed) == "foreign" and not inbound:
                    reason = "foreign"
                elif looked_up is not None and not lead_quality.trusted_contact(row, looked_up):
                    reason, detail = "wrong_contact", f"found at: {looked_up}"
            if reason:
                hits.append((row["id"], column, address, reason, detail or REASONS[reason]))
    return hits


def clean(deep=False, dry_run=False):
    """Take bad addresses off their leads. Returns counts per reason."""
    init_storage()
    with get_connection() as con:
        _table(con)
        hits = find(con, deep)
        if hits and not dry_run:
            now = datetime.now(timezone.utc).isoformat()
            grouped = defaultdict(list)
            for hit in hits:
                grouped[hit[2]].append(hit)
            for address, group in grouped.items():
                reason, detail = group[0][3], group[0][4]
                old = con.execute("SELECT leads, reason FROM removed_emails WHERE email = ?", (address,)).fetchone()
                leads = json.loads(old["leads"] or "[]") if old else []
                leads += [[h[0], h[1]] for h in group if [h[0], h[1]] not in leads]
                con.execute(
                    "INSERT INTO removed_emails (email, reason, detail, leads, removed_at) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(email) DO UPDATE SET leads = excluded.leads, "
                    "reason = CASE WHEN removed_emails.reason = 'wrong_contact' THEN excluded.reason ELSE removed_emails.reason END",
                    (address, reason, detail, json.dumps(leads), now))
            for lead_id, column, *_ in hits:
                if column == "email":
                    con.execute("UPDATE contact_recovery SET email = '' WHERE id = ?", (lead_id,))
                else:
                    con.execute("UPDATE lead_outreach SET contact_email = NULL WHERE lead_id = ?", (lead_id,))
        if not dry_run:  # bounced addresses that are on no lead any more stay blocked too
            now = datetime.now(timezone.utc).isoformat()
            for address in bounced_addresses(con):
                con.execute("INSERT OR IGNORE INTO removed_emails (email, reason, detail, leads, removed_at) "
                            "VALUES (?, 'bounced', ?, '[]', ?)", (address, REASONS["bounced"], now))
            con.commit()
    return {"addresses": len({h[2] for h in hits}), "leads": len({h[0] for h in hits}),
            "by_reason": dict(Counter(r for _, r in {(h[2], h[3]) for h in hits})), "hits": hits}


def restore(address):
    """Put a removed address back on its leads."""
    init_storage()
    address = (address or "").strip().lower()
    with get_connection() as con:
        _table(con)
        row = con.execute("SELECT leads FROM removed_emails WHERE email = ?", (address,)).fetchone()
        if row is None:
            return False
        for lead_id, column in json.loads(row["leads"] or "[]"):
            if column == "email":
                con.execute("UPDATE contact_recovery SET email = ? WHERE id = ? AND COALESCE(email, '') = ''", (address, lead_id))
            else:
                con.execute("UPDATE lead_outreach SET contact_email = ? WHERE lead_id = ? "
                            "AND COALESCE(contact_email, '') = ''", (address, lead_id))
        con.execute("DELETE FROM removed_emails WHERE email = ?", (address,))
        con.commit()
    return True


def main():
    parser = argparse.ArgumentParser(description="Remove email addresses that cannot receive mail")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--csv", help="also save the list of removed addresses to this file")
    args = parser.parse_args()
    result = clean(deep=True, dry_run=args.dry_run)
    if args.csv:
        with get_connection() as con:
            names = {r["id"]: r["business_name"] for r in con.execute("SELECT id, business_name FROM contact_recovery")}
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Business", "Removed email", "Reason", "Detail"])
            for lead_id, _column, address, reason, detail in result["hits"]:
                writer.writerow([names.get(lead_id, ""), address, REASONS[reason], detail])
    print({k: v for k, v in result.items() if k != "hits"})


if __name__ == "__main__":
    main()
