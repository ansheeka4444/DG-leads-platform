"""
RocketReach: decision makers (owner, director, purchase / procurement head)
at big buyers, with their LinkedIn profile and verified email.

* search_people(lead)  - people search at the lead's company (search quota:
                         ~50 / hour, 500 / day on the current plan)
* lookup(person)       - contact details for one person (standard lookup)
Only VERIFIED emails are used (grade A/B or SMTP-valid): invalid addresses
bounce and hurt Gmail's trust in care@dhampurgreen.com.

The best decision maker found becomes the lead's contact person, so the
lead's reachability and priority go up and emails go to a real buyer.

Key: ROCKETREACH_API_KEY in .env. ROCKETREACH_MAX_LOOKUPS caps a bulk run.
"""

import json
import os
import re
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

from .config import PROJECT_ROOT
from .discovery_state import create_discovery_job, init_discovery_state, update_discovery_job
from .outreach import update_outreach
from .size import BIG_MIN_FIT, BIG_THRESHOLD, brand_key
from .storage import get_connection, get_lead_by_id, init_storage

load_dotenv(PROJECT_ROOT / ".env")

API = "https://api.rocketreach.co/api/v2"
TIMEOUT = 45
DONE_STATUSES = {"complete", "not queued", "failed"}
# Who buys sugar / jaggery for a company, best first.
TITLES = [
    "purchase", "procurement", "purchasing", "sourcing", "supply chain", "buyer", "category manager",
    "owner", "founder", "co-founder", "proprietor", "managing director", "director", "ceo", "partner",
    "general manager", "operations",
]
_TITLE_RANK = [
    (re.compile(r"purchas|procure|sourcing|buyer|category", re.I), 100),
    (re.compile(r"supply chain|materials|vendor", re.I), 85),
    (re.compile(r"owner|founder|proprietor|managing director|\bmd\b|ceo|chairman", re.I), 80),
    (re.compile(r"director|partner|president", re.I), 70),
    (re.compile(r"general manager|operations|plant head|production", re.I), 55),
]
GOOD_GRADES = {"A", "A-", "B", "B+", "B-"}

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS decision_makers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES contact_recovery(id),
    rr_id INTEGER NOT NULL,
    name TEXT,
    title TEXT,
    employer TEXT,
    location TEXT,
    linkedin_url TEXT,
    rank INTEGER DEFAULT 0,
    email TEXT,
    email_grade TEXT,
    emails_invalid INTEGER DEFAULT 0,
    phone TEXT,
    lookup_status TEXT,
    looked_up_at TEXT,
    created_at TEXT,
    UNIQUE(lead_id, rr_id)
)
"""


class RocketReachError(RuntimeError):
    pass


def api_key():
    return os.getenv("ROCKETREACH_API_KEY", "").strip()


def max_lookups():
    try:
        return max(1, int(os.getenv("ROCKETREACH_MAX_LOOKUPS", "50")))
    except ValueError:
        return 50


def _init():
    init_storage()
    with get_connection() as con:
        con.execute(CREATE_TABLE)
        con.execute("CREATE INDEX IF NOT EXISTS idx_dm_lead ON decision_makers(lead_id)")
        con.commit()


def _request(method, path, session=None, **kwargs):
    key = api_key()
    if not key:
        raise RocketReachError("ROCKETREACH_API_KEY is not set in .env")
    for attempt in range(3):
        response = (session or requests).request(
            method, f"{API}{path}", headers={"Api-Key": key}, timeout=TIMEOUT, **kwargs
        )
        if response.status_code == 429 and attempt < 2:
            wait = int(response.headers.get("Retry-After", "20") or 20)
            time.sleep(min(wait, 60))
            continue
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail") or response.text
            except ValueError:
                detail = response.text
            raise RocketReachError(f"RocketReach {response.status_code}: {str(detail)[:250]}")
        return response.json()
    raise RocketReachError("RocketReach rate limit reached - try again in a few minutes")


def status():
    if not api_key():
        return {"configured": False}
    try:
        account = _request("GET", "/account")
    except (RocketReachError, requests.RequestException) as exc:
        return {"configured": True, "ok": False, "message": str(exc)[:200]}
    credits = {c["credit_type"]: c for c in account.get("credit_usage", [])}
    limits = {
        f"{l['action']}:{l['duration']}": l.get("remaining")
        for l in account.get("rate_limits", [])
        if l.get("action") in ("person_search", "person_lookup")
    }
    return {
        "configured": True,
        "ok": True,
        "lookups_remaining": (credits.get("standard_lookup") or {}).get("remaining"),
        "searches_left_hour": limits.get("person_search:one_hour"),
        "searches_left_day": limits.get("person_search:one_day"),
        "phone_lookups": (credits.get("phone_lookup") or {}).get("remaining"),
    }


def title_rank(title):
    for pattern, score in _TITLE_RANK:
        if pattern.search(title or ""):
            return score
    return 20


def company_name(lead):
    """'Adyar Ananda Bhavan - T Nagar' -> 'Adyar Ananda Bhavan'."""
    name = (lead.get("business_name") or "").strip()
    name = re.split(r"\s[-|–(]\s?|,|\(", name)[0]
    return re.sub(r"\s+(pvt\.?|private)?\s*(ltd\.?|limited)\.?$", "", name, flags=re.I).strip() or name


def search_people(lead, session=None, page_size=10):
    """People at the lead's company with buying titles; saved, best first."""
    _init()
    company = company_name(lead)
    if not company:
        return []
    body = {"start": 1, "page_size": page_size,
            "query": {"current_employer": [company], "current_title": TITLES, "location": ["India"]}}
    profiles = _request("POST", "/person/search", session, json=body).get("profiles", [])
    now = datetime.now(timezone.utc).isoformat()
    key = brand_key(company) or company.lower()
    with get_connection() as con:
        for p in profiles:
            employer = p.get("current_employer") or ""
            # Skip people at a different company with a similar name.
            if key and brand_key(employer) and key.split()[0] not in employer.lower():
                continue
            con.execute(
                """
                INSERT INTO decision_makers (lead_id, rr_id, name, title, employer, location, linkedin_url, rank, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(lead_id, rr_id) DO UPDATE SET title = excluded.title, employer = excluded.employer,
                    location = excluded.location, linkedin_url = excluded.linkedin_url, rank = excluded.rank
                """,
                (lead["id"], p["id"], p.get("name"), p.get("current_title"), employer, p.get("location"),
                 p.get("linkedin_url"), title_rank(p.get("current_title")), now),
            )
        con.commit()
    return list_people(lead["id"])


def best_email(profile):
    """(email, grade, n_invalid): only verified addresses are returned."""
    candidates, invalid = [], 0
    for e in profile.get("emails") or []:
        grade = (e.get("grade") or "").upper()
        smtp = (e.get("smtp_valid") or "").lower()
        if smtp == "invalid" or grade in ("F", "D"):
            invalid += 1
            continue
        if grade in GOOD_GRADES or smtp == "valid":
            score = (2 if e.get("type") == "professional" else 1) * 10 + (5 if smtp == "valid" else 0)
            candidates.append((score, e.get("email"), grade or smtp))
    recommended = profile.get("recommended_professional_email") or profile.get("recommended_email")
    if recommended and not candidates and not invalid:
        candidates.append((1, recommended, "recommended"))
    if not candidates:
        return "", "", invalid
    candidates.sort(reverse=True)
    return candidates[0][1], candidates[0][2], invalid


def _phone(profile):
    for p in profile.get("phones") or []:
        number = (p.get("number") or "").strip()
        if number and "X" not in number.upper():
            return number
    return ""


def lookup(person_row_id, session=None, apply=True):
    """Contact details for one saved decision maker (one standard lookup)."""
    _init()
    with get_connection() as con:
        row = con.execute("SELECT * FROM decision_makers WHERE id = ?", (person_row_id,)).fetchone()
    if row is None:
        raise RocketReachError("Decision maker not found")
    profile = _request("GET", "/person/lookup", session, params={"id": row["rr_id"]})
    for _ in range(6):  # lookups can take a few seconds
        if (profile.get("status") or "complete").lower() in DONE_STATUSES:
            break
        time.sleep(5)
        checked = _request("GET", "/person/checkStatus", session, params={"ids": row["rr_id"]})
        profile = (checked[0] if isinstance(checked, list) and checked else profile) or profile
    email, grade, invalid = best_email(profile)
    phone = _phone(profile)
    with get_connection() as con:
        con.execute(
            "UPDATE decision_makers SET email = ?, email_grade = ?, emails_invalid = ?, phone = ?, "
            "lookup_status = ?, looked_up_at = ?, linkedin_url = COALESCE(linkedin_url, ?) WHERE id = ?",
            (email, grade, invalid, phone, profile.get("status") or "complete",
             datetime.now(timezone.utc).isoformat(), profile.get("linkedin_url"), person_row_id),
        )
        con.commit()
    if apply and (email or phone):
        _apply_to_lead(row["lead_id"], row["name"], row["title"], email, phone)
    return {"email": email, "grade": grade, "invalid_emails": invalid, "phone": phone}


def _apply_to_lead(lead_id, name, title, email, phone):
    """Make this person the lead's contact unless one with a better title is set."""
    lead = get_lead_by_id(lead_id) or {}
    current = lead.get("designation") or ""
    if lead.get("contact_person") and title_rank(current) >= title_rank(title) and lead.get("contact_email"):
        return
    fields = {"contact_person": name, "designation": title}
    if email:
        fields["contact_email"] = email
    if phone:
        fields["contact_phone"] = phone
    update_outreach(lead_id, created_by="RocketReach", **fields)


def list_people(lead_id):
    _init()
    with get_connection() as con:
        rows = con.execute(
            "SELECT * FROM decision_makers WHERE lead_id = ? ORDER BY rank DESC, id", (int(lead_id),)
        ).fetchall()
    return [dict(r) for r in rows]


def find_for_lead(lead_id, lookups=1, session=None):
    """Search the company, then look up the best-ranked people (verified emails)."""
    lead = get_lead_by_id(lead_id)
    if lead is None:
        raise RocketReachError("Lead not found")
    people = search_people(lead, session)
    found = 0
    for person in people[:max(0, lookups) * 2]:
        if found >= lookups:
            break
        if person.get("looked_up_at"):
            found += int(bool(person.get("email")))
            continue
        result = lookup(person["id"], session)
        found += int(bool(result["email"] or result["phone"]))
    return {"people": list_people(lead_id), "with_contact": found}


def big_buyer_targets(limit):
    """One lead per chain / company, not yet searched: big buyers first, then
    hot leads that still have no email address (so new emails keep coming)."""
    _init()
    with get_connection() as con:
        rows = con.execute(
            f"""
            SELECT l.id, l.business_name FROM contact_recovery l
            LEFT JOIN lead_outreach o ON o.lead_id = l.id
            WHERE NOT EXISTS (SELECT 1 FROM decision_makers d WHERE d.lead_id = l.id)
              AND COALESCE(o.outcome, '') NOT IN ('NOT_INTERESTED', 'CONVERTED')
              AND (
                (COALESCE(l.size_score, 0) >= {BIG_THRESHOLD} AND COALESCE(l.buyer_fit_score, 0) >= {BIG_MIN_FIT})
                OR (COALESCE(l.buyer_fit_score, 0) >= 70 AND COALESCE(l.email, '') NOT LIKE '%@%'
                    AND COALESCE(o.contact_email, '') NOT LIKE '%@%')
              )
            ORDER BY (COALESCE(l.size_score, 0) >= {BIG_THRESHOLD}) DESC, l.size_score DESC,
                     l.buyer_fit_score DESC, l.id
            """
        ).fetchall()
        searched = {brand_key(r["employer"]) for r in con.execute("SELECT DISTINCT employer FROM decision_makers")}
    targets, seen = [], set(searched)
    for row in rows:
        key = brand_key(row["business_name"]) or row["business_name"].lower()
        if key in seen:
            continue
        seen.add(key)
        targets.append(row["id"])
        if len(targets) >= limit:
            break
    return targets


LOOKUPS_PER_COMPANY = 8


def deepen(max_per_company=LOOKUPS_PER_COMPANY, session=None):
    """Companies already searched but still without a verified email: look up
    the next-best people (purchase heads first) until one has a valid email."""
    _init()
    with get_connection() as con:
        leads = [r["lead_id"] for r in con.execute(
            "SELECT lead_id FROM decision_makers GROUP BY lead_id "
            "HAVING SUM(CASE WHEN COALESCE(email, '') <> '' THEN 1 ELSE 0 END) = 0"
        )]
    stats = {"companies": len(leads), "lookups": 0, "found": 0}
    for lead_id in leads:
        people = [p for p in list_people(lead_id) if not p.get("looked_up_at")]
        tried = sum(1 for p in list_people(lead_id) if p.get("looked_up_at"))
        for person in people[:max(0, max_per_company - tried)]:
            try:
                result = lookup(person["id"], session)
            except RocketReachError:
                break
            stats["lookups"] += 1
            if result["email"]:
                stats["found"] += 1
                break
            time.sleep(1)
    return stats


def run_big_buyers(limit=25, lookups_per_company=1, job_id=None):
    """Bulk: decision makers for the top big buyers (one per chain)."""
    init_discovery_state()
    targets = big_buyer_targets(limit)
    budget = max_lookups()
    if job_id is None:
        job_id = create_discovery_job(state="ROCKETREACH: big buyers", batch_size=len(targets), batch_index=1,
                                      total_locations=len(targets))
    update_discovery_job(job_id, status="RUNNING", error_message="Finding decision makers at big buyers")
    stats = {"companies": 0, "people": 0, "with_email": 0, "lookups": 0}
    failures = []
    session = requests.Session()
    network_errors = 0
    try:
        deep = deepen(session=session)
        stats["with_email"] += deep["found"]
        stats["lookups"] += deep["lookups"]
    except Exception as exc:  # never block the new search
        failures.append(f"deepen: {exc}")
    try:
        for done, lead_id in enumerate(targets, 1):
            try:
                lead = get_lead_by_id(lead_id)
                people = search_people(lead, session)
                stats["companies"] += 1
                stats["people"] += len(people)
                for person in people[:LOOKUPS_PER_COMPANY]:
                    if stats["lookups"] >= budget or sum(1 for p in list_people(lead_id) if p.get("email")) >= lookups_per_company:
                        break
                    if person.get("looked_up_at"):
                        continue
                    result = lookup(person["id"], session)
                    stats["lookups"] += 1
                    stats["with_email"] += int(bool(result["email"]))
            except RocketReachError as exc:
                failures.append(f"{lead_id}: {exc}")
                if "rate limit" in str(exc).lower() or " 401" in str(exc) or " 403" in str(exc):
                    break
            except requests.RequestException as exc:
                # Internet blip (DNS / timeout): wait and carry on instead of failing the whole run.
                network_errors += 1
                failures.append(f"{lead_id}: network {type(exc).__name__}")
                if network_errors >= 8:
                    raise
                time.sleep(min(300, 30 * network_errors))
                continue
            else:
                network_errors = 0
            update_discovery_job(job_id, processed_locations=done, discovered_count=stats["people"],
                                 saved_count=stats["with_email"], failed_locations=failures[-20:])
            # Stay under RocketReach's limits: 15 searches / minute, 50 / hour.
            time.sleep(75 if len(targets) > 45 else 4.5)
    except Exception as exc:
        update_discovery_job(job_id, status="FAILED", error_message=f"{type(exc).__name__}: {exc}")
        raise
    summary = (f"{stats['companies']} big buyers searched: {stats['people']} decision makers found, "
               f"{stats['with_email']} verified emails ({stats['lookups']} lookups)")
    update_discovery_job(job_id, status="COMPLETED", error_message=summary)
    return {"job_id": job_id, **stats, "failures": failures}


def list_all(search=None, with_email=None, limit=100, offset=0):
    """All decision makers with their company lead, for the Decision makers page."""
    _init()
    where, params = [], []
    if search:
        where.append("(d.name LIKE ? OR d.title LIKE ? OR d.employer LIKE ? OR l.business_name LIKE ?)")
        params += [f"%{search}%"] * 4
    if with_email is not None:
        where.append("COALESCE(d.email, '') <> ''" if with_email else "COALESCE(d.email, '') = ''")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    base = f"FROM decision_makers d JOIN contact_recovery l ON l.id = d.lead_id {clause}"
    with get_connection() as con:
        total = con.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
        rows = con.execute(
            f"SELECT d.*, l.business_name, l.city AS lead_city, l.size_score, l.branch_count {base} "
            "ORDER BY COALESCE(d.email, '') = '', d.rank DESC, l.size_score DESC, d.id LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()
        companies = con.execute("SELECT COUNT(DISTINCT lead_id) FROM decision_makers").fetchone()[0]
        emails = con.execute("SELECT COUNT(*) FROM decision_makers WHERE COALESCE(email, '') <> ''").fetchone()[0]
        linkedin = con.execute(
            "SELECT COUNT(*) FROM decision_makers WHERE COALESCE(linkedin_url, '') <> ''").fetchone()[0]
    return {"total": total, "companies": companies, "with_email": emails, "with_linkedin": linkedin,
            "items": [dict(r) for r in rows]}
