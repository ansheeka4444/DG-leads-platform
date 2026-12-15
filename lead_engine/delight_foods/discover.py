"""
Delight Foods' own lead finder (separate from the Dhampur Green discovery engine and its database).
Finds the buyers that fit Delight best and saves them straight into delight.db:

  Google Maps (Places API, Delight's own key saved in the Studio): supermarkets, gourmet / dry-fruit /
      organic stores, caterers, wedding planners, banquet halls, hotels & resorts, corporate gifting firms
  OpenStreetMap (free, no key): supermarkets, department / health-food / wholesale stores, caterers,
      event venues, hotels & resorts
  Website email finder: opens each new lead's website (home + contact page) and keeps the business email

Every lead gets its persona and Delight fit (fit.py); only fit 50+ leads are emailed. Searches rotate
through persona x city so each run finds new places; each run is capped.
"""

import logging
import re
import threading
import time
from datetime import datetime
from urllib.parse import urlparse

import requests

from . import fit, store
from .outreach import _first_phone
from .rocketreach_pull import CITIES

log = logging.getLogger("delight.discover")
UA = {"User-Agent": "DelightFoodsLeadFinder/1.0 (+https://www.delightfoods.com)"}
PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ",".join("places." + f for f in ("id", "displayName", "formattedAddress", "nationalPhoneNumber",
                                         "internationalPhoneNumber", "websiteUri", "types", "businessStatus",
                                         "userRatingCount", "rating"))
OVERPASS = "https://overpass-api.de/api/interpreter"
NOMINATIM = "https://nominatim.openstreetmap.org/search"

# persona -> Google searches (query, category stored for fit.py) and OpenStreetMap tags
PLANS = [
    ("retail-partners", [("supermarket", "supermarket"), ("gourmet food store", "supermarket"),
                         ("dry fruits store", "spices"), ("organic food store", "health_food"),
                         ("departmental store", "department_store"), ("FMCG distributor", "wholesale")],
     [('shop', 'supermarket|department_store|deli|health_food|wholesale|spices')]),
    ("weddings-events", [("wedding planner", "event_planner"), ("caterers", "caterer"),
                         ("banquet hall", "banquet"), ("event management company", "event_planner")],
     [('craft', 'caterer'), ('amenity', 'events_venue|conference_centre')]),
    ("hotels-restaurants", [("5 star hotel", "hotel"), ("resort", "resort"), ("fine dining restaurant", "restaurant")],
     [('tourism', 'hotel|resort')]),
    ("corporate-gifting", [("corporate gifting company", "corporate_gifting"), ("gift hamper shop", "gift_shop")],
     [('shop', 'gift')]),
]
OSM_CATEGORY = {"supermarket": "supermarket", "department_store": "department_store", "deli": "food",
                "health_food": "health_food", "wholesale": "wholesale", "spices": "spices", "caterer": "caterer",
                "events_venue": "banquet", "conference_centre": "banquet", "hotel": "hotel", "resort": "resort",
                "gift": "gift_shop"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JUNK_EMAIL = re.compile(r"example\.|sentry|wixpress|\.png|\.jpg|\.webp|domain\.com|email\.com|yourname|"
                        r"godaddy|@2x|noreply|no-reply", re.I)
CONTACT_HINT = re.compile(r"contact|about|reach|enquir|support", re.I)


# ------------------------------------------------------------------ settings / status

def init():
    fit.init()


def settings():
    return {"auto": bool(store.get_setting("disc_auto", True)),
            "google_key": bool(google_key()),
            "google_per_run": int(store.get_setting("disc_google_per_run", 8)),
            "google_per_day": int(store.get_setting("disc_google_per_day", 60)),
            "osm_per_run": int(store.get_setting("disc_osm_per_run", 2)),
            "crawl_per_run": int(store.get_setting("disc_crawl_per_run", 40))}


def save_settings(auto=None, google_key_value=None, google_per_day=None):
    if auto is not None:
        store.set_setting("disc_auto", bool(auto))
    if google_key_value is not None:
        store.set_setting("disc_google_key", google_key_value.strip())
    if google_per_day is not None:
        store.set_setting("disc_google_per_day", max(0, min(int(google_per_day), 1000)))
    return status()


def google_key():
    return str(store.get_setting("disc_google_key", "") or "").strip()


def _count(key):
    day = datetime.now().strftime("%Y-%m-%d")
    c = store.get_setting(key, {}) or {}
    return int(c.get(day, 0))


def _bump(key, n=1):
    day = datetime.now().strftime("%Y-%m-%d")
    c = store.get_setting(key, {}) or {}
    store.set_setting(key, {day: int(c.get(day, 0)) + n})


def status():
    init()
    by = store.rows("SELECT source, COUNT(*) n, SUM(email IS NOT NULL AND email!='') with_email, "
                    "SUM(COALESCE(delight_fit,0) >= ?) fit FROM leads WHERE source IN ('google_maps','osm') "
                    "GROUP BY source", (fit.FIT_MIN,))
    return {**settings(), "sources": by, "google_today": _count("disc_google_count"),
            "last_run": store.get_setting("disc_last_run"),
            "waiting_for_email": store.one("SELECT COUNT(*) n FROM leads WHERE website IS NOT NULL AND website!='' "
                                           "AND (email IS NULL OR email='') AND COALESCE(delight_fit,0) >= ? "
                                           "AND notes NOT LIKE '%[site checked]%'", (fit.FIT_MIN,))["n"]}


# ------------------------------------------------------------------ saving

def _known_phones():
    return {re.sub(r"\D", "", r["phone"])[-10:] for r in store.rows("SELECT phone FROM leads WHERE phone IS NOT NULL")
            if r["phone"]}


def _save(rows):
    """rows: dicts for store.add_lead. Skips places already stored (same id, or same phone)."""
    phones, added = _known_phones(), 0
    for row in rows:
        tail = re.sub(r"\D", "", row.get("phone") or "")[-10:]
        if tail and tail in phones:
            continue
        if store.add_lead(kind="b2b", status="new", **row):
            added += 1
            if tail:
                phones.add(tail)
    if added:
        fit.refresh(missing_only=True)
    return added


# ------------------------------------------------------------------ Google Maps

def _cursor(name, plans_len):
    c = store.get_setting(name, {}) or {}
    return int(c.get("plan", 0)) % plans_len, int(c.get("city", 0)) % len(CITIES), int(c.get("q", 0))


def google_once():
    """One Text Search (20 places) for the next persona x query x city."""
    key = google_key()
    if not key:
        return {"added": 0, "reason": "no Google key"}
    plan_i, city_i, q_i = _cursor("disc_google_cursor", len(PLANS))
    persona, queries, _ = PLANS[plan_i]
    query, category = queries[q_i % len(queries)]
    city = CITIES[city_i]
    r = requests.post(PLACES_URL, json={"textQuery": f"{query} in {city}", "regionCode": "IN", "pageSize": 20},
                      headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS}, timeout=30)
    _bump("disc_google_count")
    if r.status_code != 200:
        raise RuntimeError(f"Google Places {r.status_code}: {r.text[:200]}")
    rows = []
    for p in r.json().get("places", []):
        if p.get("businessStatus") == "CLOSED_PERMANENTLY":
            continue
        name = (p.get("displayName") or {}).get("text", "").strip()
        if not name:
            continue
        rows.append({"persona": persona, "business_name": name, "city": city, "category": category,
                     "phone": _first_phone(p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber")),
                     "website": (p.get("websiteUri") or "").strip() or None, "source": "google_maps",
                     "external_id": f"gmap:{p.get('id')}",
                     "notes": f"Google Maps: {query} · {p.get('formattedAddress', '')}"[:280] +
                              (f" · {p.get('userRatingCount')} reviews" if p.get("userRatingCount") else "")})
    added = _save(rows)
    # next: next query of this persona; after all queries, next city; after all cities, next persona
    q_i += 1
    if q_i >= len(queries):
        q_i, city_i = 0, city_i + 1
        if city_i >= len(CITIES):
            city_i, plan_i = 0, plan_i + 1
    store.set_setting("disc_google_cursor", {"plan": plan_i % len(PLANS), "city": city_i, "q": q_i})
    return {"added": added, "found": len(rows), "search": f"{query} in {city}"}


# ------------------------------------------------------------------ OpenStreetMap

def _bbox(city):
    cache = store.get_setting("disc_bbox", {}) or {}
    if city in cache:
        return cache[city]
    r = requests.get(NOMINATIM, params={"q": f"{city}, India", "format": "json", "limit": 1}, headers=UA, timeout=30)
    r.raise_for_status()
    hit = (r.json() or [None])[0]
    if not hit:
        return None
    s, n, w, e = (float(x) for x in hit["boundingbox"])
    cache[city] = [s, w, n, e]
    store.set_setting("disc_bbox", cache)
    time.sleep(1.1)  # Nominatim: at most one request a second
    return cache[city]


def osm_once():
    plan_i, city_i, _ = _cursor("disc_osm_cursor", len(PLANS))
    persona, _, tags = PLANS[plan_i]
    city = CITIES[city_i]
    box = _bbox(city)
    rows = []
    if box:
        s, w, n, e = box
        parts = "".join(f'nwr["{k}"~"^({v})$"]["name"]({s},{w},{n},{e});' for k, v in tags)
        q = f"[out:json][timeout:90];({parts});out center tags 400;"
        r = requests.post(OVERPASS, data={"data": q}, headers=UA, timeout=120)
        r.raise_for_status()
        for el in r.json().get("elements", []):
            t = el.get("tags", {})
            kind = next((t[k] for k, _ in tags if k in t), "")
            email = (t.get("email") or t.get("contact:email") or "").split(";")[0].strip().lower() or None
            rows.append({"persona": persona, "business_name": t.get("name", "").strip(), "city": city,
                         "category": OSM_CATEGORY.get(kind, kind), "email": email,
                         "phone": _first_phone(t.get("phone") or t.get("contact:phone") or t.get("contact:mobile")),
                         "website": (t.get("website") or t.get("contact:website") or "").strip() or None,
                         "source": "osm", "external_id": f"osm:{el.get('type', 'n')[0]}{el.get('id')}",
                         "notes": "OpenStreetMap: " + ", ".join(x for x in (t.get("addr:street"), t.get("addr:suburb")) if x)})
        rows = [x for x in rows if x["business_name"] and (x["phone"] or x["website"] or x["email"])]
    added = _save(rows)
    city_i += 1
    if city_i >= len(CITIES):
        city_i, plan_i = 0, plan_i + 1
    store.set_setting("disc_osm_cursor", {"plan": plan_i % len(PLANS), "city": city_i})
    return {"added": added, "found": len(rows), "search": f"{persona} in {city} (OpenStreetMap)"}


# ------------------------------------------------------------------ website email finder

def _site_emails(url):
    from ..contact_extractor import extract_contacts
    if not url.startswith("http"):
        url = "https://" + url
    seen, emails, phones = set(), set(), set()
    root = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    queue = [url]
    guesses = [root + "/contact-us", root + "/pages/contact", root + "/contact"]
    while (queue or guesses) and len(seen) < 4 and not emails:
        if not queue:
            queue.append(guesses.pop(0))
        page = queue.pop(0)
        if page in seen:
            continue
        seen.add(page)
        try:
            r = requests.get(page, headers=UA, timeout=12)
            if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                continue
        except requests.RequestException:
            continue
        found = extract_contacts(r.text[:400000], page)
        emails |= {e.lower() for e in found.get("emails", []) if EMAIL_RE.fullmatch(e) and not JUNK_EMAIL.search(e)}
        phones |= set(found.get("phones", []))
        queue += [l for l in found.get("contact_links", []) if CONTACT_HINT.search(l) and urlparse(l).netloc == urlparse(page).netloc][:2]
    host = urlparse(url).netloc.lower().removeprefix("www.")
    ranked = sorted(emails, key=lambda e: (not e.endswith("@" + host), not re.match(r"(info|sales|contact|enquir|purchase|order|hello)", e), e))
    return (ranked[0] if ranked else None), next(iter(phones), None)


def crawl_emails(limit=40):
    """Find the business email on the website of fit leads that have a website but no email."""
    rows = store.rows("SELECT id, website, phone, notes FROM leads WHERE website IS NOT NULL AND website!='' "
                      "AND (email IS NULL OR email='') AND COALESCE(delight_fit,0) >= ? "
                      "AND COALESCE(notes,'') NOT LIKE '%[site checked]%' "
                      "ORDER BY (source IN ('google_maps','osm')) DESC, COALESCE(delight_fit,0) DESC, id DESC LIMIT ?",
                      (fit.FIT_MIN, limit))
    found = 0
    from .mailer import dead_emails
    dead = dead_emails()
    for r in rows:
        email, phone = _site_emails(r["website"])
        if email and email.lower() in dead:
            email = None
        data = {"notes": ((r["notes"] or "") + " [site checked]").strip()}
        if email and not store.one("SELECT 1 x FROM leads WHERE LOWER(email)=?", (email,)):
            data["email"] = email
            found += 1
        if phone and not r["phone"]:
            data["phone"] = _first_phone(phone)
        store.update_lead(r["id"], **{k: v for k, v in data.items() if v})
    return {"checked": len(rows), "emails": found}


# ------------------------------------------------------------------ one run / background

_lock = threading.Lock()


def run(force=False):
    if not _lock.acquire(blocking=False):
        return {"busy": True}
    try:
        init()
        s = settings()
        out = {"google": [], "osm": [], "errors": []}
        if s["google_key"]:
            for _ in range(s["google_per_run"]):
                if _count("disc_google_count") >= s["google_per_day"]:
                    break
                try:
                    out["google"].append(google_once())
                except Exception as exc:
                    out["errors"].append(str(exc)[:200])
                    break
        for _ in range(s["osm_per_run"]):
            try:
                out["osm"].append(osm_once())
            except Exception as exc:
                out["errors"].append(f"OpenStreetMap: {str(exc)[:150]}")
                break
            time.sleep(2)
        out["websites"] = crawl_emails(s["crawl_per_run"])
        out["added"] = sum(x.get("added", 0) for x in out["google"] + out["osm"])
        store.set_setting("disc_last_run", {"at": store.now(), "added": out["added"],
                                            "emails": out["websites"]["emails"], "errors": out["errors"][:3]})
        return out
    finally:
        _lock.release()


class AutoDiscover:
    """Every 3 hours between 08:00 and 21:00: one lead-finding run (when switched on)."""

    def __init__(self, interval=10800):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="delight-discover", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        self._stop.wait(300)
        while not self._stop.is_set():
            try:
                last = (store.get_setting("disc_last_run") or {}).get("at") or ""
                fresh = last and (datetime.now() - datetime.fromisoformat(last[:19])).total_seconds() < self.interval - 60
                if settings()["auto"] and 8 <= datetime.now().hour < 21 and not fresh:
                    log.info("delight discover: %s", run())
            except Exception as exc:
                log.warning("delight discover: %s", exc)
            self._stop.wait(900)
