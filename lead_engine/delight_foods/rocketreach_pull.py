"""
RocketReach autopilot for Delight Foods: finds the people who buy for each business persona
(corporate HR / admin heads, wedding planners, retail category buyers, hotel F&B / purchase heads)
across Indian cities, looks up their verified email, and files them as persona leads in delight.db.
The email autopilot (mailer.py) then sends them the persona sequence.

Every run (every 2 hours, 08:00-21:00, when switched on):
  1. a few people searches, rotating persona x city x page   (search quota, shared with Dhampur)
  2. contact lookups for the best new people                  (verified A/B / SMTP-valid emails only)
  3. imports RocketReach contacts the Dhampur engine already found (free, cached)

Settings (delight.db settings table): rr_auto, rr_searches_per_run, rr_lookups_per_day.
"""

import logging
import threading
import time
from datetime import datetime

from .. import rocketreach as rr
from . import outreach, store

log = logging.getLogger(__name__)

CITIES = ["Delhi", "Mumbai", "Bengaluru", "Gurugram", "Hyderabad", "Chennai", "Pune", "Noida", "Kolkata",
          "Ahmedabad", "Jaipur", "Chandigarh", "Lucknow", "Kochi", "Coimbatore", "Indore", "Surat", "Nagpur"]

# persona -> people search (no "location"; added per city). Order = priority.
PLANS = [
    ("corporate-gifting", {"current_title": ["HR Manager", "Head HR", "HR Business Partner", "Admin Manager",
                                             "Administration Head", "Employee Engagement", "Office Manager",
                                             "Facility Manager", "Procurement Manager"],
                           "company_size": ["201-500", "501-1000", "1001-5000", "5001-10000", "10001+"]}),
    ("weddings-events", {"current_title": ["Wedding Planner", "Founder", "Owner", "Event Manager", "Director"],
                         "keyword": "wedding planner"}),
    ("retail-partners", {"current_title": ["Category Manager", "Purchase Manager", "Buyer", "Sourcing Manager"],
                         "company_industry": ["Retail", "Supermarkets", "Food & Beverages"]}),
    ("hotels-restaurants", {"current_title": ["Purchase Manager", "F&B Manager", "Food and Beverage Manager",
                                              "Executive Chef", "Procurement Manager"],
                            "company_industry": ["Hospitality", "Restaurants"]}),
]
PAGE_SIZE = 25
MAX_PAGES = 4               # per persona x city, then move on
PER_EMPLOYER = 2            # people kept per company
RANK_WORDS = [("head", 30), ("director", 28), ("founder", 28), ("owner", 26), ("manager", 20), ("purchase", 18),
              ("procurement", 18), ("hr", 15), ("admin", 12), ("planner", 15), ("buyer", 14), ("chef", 10)]

SCHEMA = """
CREATE TABLE IF NOT EXISTS rr_prospects (
    rr_id TEXT PRIMARY KEY,
    lead_id INTEGER, persona TEXT, name TEXT, title TEXT, employer TEXT, city TEXT, linkedin_url TEXT,
    rank INTEGER DEFAULT 0, found_at TEXT, looked_up_at TEXT, email TEXT, lookup_status TEXT
);
CREATE INDEX IF NOT EXISTS ix_rr_prospects_todo ON rr_prospects(looked_up_at, rank DESC);
"""


def init():
    store.init()
    with store.connect() as con:
        con.executescript(SCHEMA)


def settings():
    return {"auto": bool(store.get_setting("rr_auto", True)),
            "searches_per_run": int(store.get_setting("rr_searches_per_run", 6)),
            "lookups_per_day": int(store.get_setting("rr_lookups_per_day", 60))}


def save_settings(auto=None, searches_per_run=None, lookups_per_day=None):
    if auto is not None:
        store.set_setting("rr_auto", bool(auto))
    if searches_per_run is not None:
        store.set_setting("rr_searches_per_run", max(0, min(int(searches_per_run), 20)))
    if lookups_per_day is not None:
        store.set_setting("rr_lookups_per_day", max(0, min(int(lookups_per_day), 300)))
    return status()


def _rank(title):
    t = (title or "").lower()
    return sum(score for word, score in RANK_WORDS if word in t.split() or word in t)


def _cursor():
    c = store.get_setting("rr_cursor", None) or {}
    return int(c.get("plan", 0)) % len(PLANS), int(c.get("city", 0)) % len(CITIES), max(1, int(c.get("page", 1)))


def _advance(plan, city, page, total):
    if page < MAX_PAGES and page * PAGE_SIZE < total:
        nxt = {"plan": plan, "city": city, "page": page + 1}
    else:  # next persona; after the last persona, next city
        plan2 = (plan + 1) % len(PLANS)
        nxt = {"plan": plan2, "city": (city + 1) % len(CITIES) if plan2 == 0 else city, "page": 1}
    store.set_setting("rr_cursor", nxt)


def search_once():
    """One people search at the cursor; new people saved to rr_prospects."""
    plan, city, page = _cursor()
    persona, base = PLANS[plan]
    query = {**base, "location": [f"{CITIES[city]}, India"]}
    data = rr._request("POST", "/person/search", json={"start": (page - 1) * PAGE_SIZE + 1,
                                                        "page_size": PAGE_SIZE, "query": query})
    total = int((data.get("pagination") or {}).get("total") or 0)
    saved = 0
    with store.connect() as con:
        per_employer = {}
        for p in data.get("profiles") or []:
            employer = (p.get("current_employer") or "").strip()
            if not employer or employer.lower() in ("self-employed", "freelance", "freelancer"):
                if persona != "weddings-events":
                    continue
                employer = employer or p.get("name") or ""
            key = employer.lower()
            if key not in per_employer:
                per_employer[key] = con.execute("SELECT COUNT(*) FROM rr_prospects WHERE LOWER(employer)=?",
                                                (key,)).fetchone()[0]
            if per_employer[key] >= PER_EMPLOYER:
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO rr_prospects(rr_id, persona, name, title, employer, city, linkedin_url, rank, found_at)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (str(p["id"]), persona, p.get("name"), p.get("current_title"), employer,
                 p.get("city") or CITIES[city], p.get("linkedin_url"), _rank(p.get("current_title")), store.now()))
            if cur.rowcount:
                per_employer[key] += 1
                saved += 1
    _advance(plan, city, page, total)
    return {"persona": persona, "city": CITIES[city], "page": page, "total": total, "saved": saved}


def lookups_today():
    day = datetime.now().strftime("%Y-%m-%d")
    return store.one("SELECT COUNT(*) n FROM rr_prospects WHERE looked_up_at LIKE ?", (day + "%",))["n"]


def _lookup_profile(rr_id):
    profile = rr._request("GET", "/person/lookup", params={"id": rr_id})
    for _ in range(6):  # lookups can take a few seconds
        if (profile.get("status") or "complete").lower() in rr.DONE_STATUSES:
            break
        time.sleep(5)
        checked = rr._request("GET", "/person/checkStatus", params={"ids": rr_id})
        profile = (checked[0] if isinstance(checked, list) and checked else profile) or profile
    return profile


def lookup_one(row):
    """Verified email / phone for one prospect; a verified one becomes a Delight lead."""
    profile = _lookup_profile(row["rr_id"])
    email, grade, _ = rr.best_email(profile)
    phone = rr._phone(profile)
    lead_id = None
    if email:
        external = f"rr:{row['rr_id']}"
        lead_id = store.add_lead(
            kind="b2b", persona=row["persona"], business_name=row["employer"], contact_name=row["name"],
            email=email, phone=phone, city=row["city"], category=row["title"],
            website=profile.get("current_employer_website") or profile.get("current_employer_domain"),
            source="rocketreach", external_id=external, score=70 + min(row["rank"] or 0, 25),
            notes=f"{row['title'] or ''} · {row['linkedin_url'] or ''}".strip(" ·"))
        lead_id = lead_id or (store.one("SELECT id FROM leads WHERE external_id=?", (external,)) or {}).get("id")
        if lead_id:
            store.upsert_lead_contact(lead_id, external, name=row["name"], title=row["title"], email=email,
                                      email_grade=grade, phone=phone, linkedin_url=row["linkedin_url"],
                                      source="rocketreach", rank=row["rank"] or 0)
            store.log_activity(lead_id, "rocketreach", "found", f"{row['name']} - {row['title']}")
    with store.connect() as con:
        con.execute("UPDATE rr_prospects SET looked_up_at=?, email=?, lead_id=?, lookup_status=? WHERE rr_id=?",
                    (store.now(), email, lead_id, profile.get("status") or "complete", row["rr_id"]))
    return bool(email)


def run(force=False):
    """One autopilot cycle. Returns what it did."""
    init()
    s = settings()
    out = {"searches": [], "lookups": 0, "new_leads": 0, "errors": []}
    if not rr.api_key():
        out["errors"].append("ROCKETREACH_API_KEY is not set in .env")
        return out
    for _ in range(s["searches_per_run"]):
        try:
            out["searches"].append(search_once())
        except Exception as exc:  # rate limit etc.: stop searching this run
            out["errors"].append(str(exc)[:200])
            break
    budget = max(0, s["lookups_per_day"] - lookups_today())
    if force:
        budget = min(max(budget, 5), 25)
    todo = store.rows("SELECT * FROM rr_prospects WHERE looked_up_at IS NULL ORDER BY "
                      "CASE persona WHEN 'corporate-gifting' THEN 0 WHEN 'weddings-events' THEN 1 "
                      "WHEN 'retail-partners' THEN 2 ELSE 3 END, rank DESC, found_at LIMIT ?",
                      (min(budget, 20),))
    failures = 0
    for row in todo:
        try:
            out["lookups"] += 1
            out["new_leads"] += int(lookup_one(row))
        except Exception as exc:
            failures += 1
            out["errors"].append(str(exc)[:200])
            with store.connect() as con:  # don't retry the same person forever
                con.execute("UPDATE rr_prospects SET looked_up_at=?, lookup_status='error' WHERE rr_id=?",
                            (store.now(), row["rr_id"]))
            if failures >= 3 or "rate limit" in str(exc).lower():
                break
        time.sleep(1)
    try:
        cached = outreach.pull_rocketreach_contacts()
        out["dhampur_contacts"] = cached.get("added", 0) + cached.get("new_leads", 0)
    except Exception as exc:
        out["errors"].append(f"cached contacts: {str(exc)[:150]}")
    store.set_setting("rr_last_run", {"at": store.now(), **{k: v for k, v in out.items() if k != "searches"},
                                      "searched": len(out["searches"])})
    return out


def status():
    init()
    counts = store.one("SELECT COUNT(*) found, SUM(looked_up_at IS NOT NULL) looked, "
                       "SUM(email IS NOT NULL AND email!='') with_email FROM rr_prospects") or {}
    by_persona = store.rows("SELECT persona, COUNT(*) found, SUM(email IS NOT NULL AND email!='') with_email "
                            "FROM rr_prospects GROUP BY persona ORDER BY found DESC")
    return {**settings(), "configured": bool(rr.api_key()),
            "found": counts.get("found") or 0, "looked_up": counts.get("looked") or 0,
            "with_email": counts.get("with_email") or 0, "lookups_today": lookups_today(),
            "waiting": (counts.get("found") or 0) - (counts.get("looked") or 0),
            "by_persona": by_persona, "last_run": store.get_setting("rr_last_run", None)}


class AutoPull:
    """Every 2 hours between 08:00 and 21:00: one RocketReach cycle (when switched on)."""

    def __init__(self, interval=7200):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        init()
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="delight-rocketreach", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        self._stop.wait(120)
        while not self._stop.is_set():
            try:
                last = (store.get_setting("rr_last_run", None) or {}).get("at") or ""
                fresh = last and (datetime.now() - datetime.fromisoformat(last[:19])).total_seconds() < self.interval - 60
                if settings()["auto"] and 8 <= datetime.now().hour < 21 and not fresh:
                    log.info("delight rocketreach: %s", run())
            except Exception as exc:
                log.warning("delight rocketreach: %s", exc)
            self._stop.wait(600)
