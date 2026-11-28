"""
Website traffic and Google search demand for dhampurgreen.com.

Two Google sources, read-only, through one Google Cloud service account:

* Google Analytics 4 (G-E0HFBGR76L on the Shopify store): visitors, sessions,
  enquiries / orders per day, split by where visitors came from - Google
  search, ChatGPT and other AI assistants, direct, social, ads, other sites.
* Google Search Console: what people searched on Google before seeing the
  site (queries, impressions = search demand, clicks, position), grouped by
  product (jaggery, brown sugar, khandsari, ...) and by buyer intent
  (wholesale, bulk, supplier, price ...).

Setup (once): Google Cloud console > new project > enable "Google Analytics
Data API", "Google Analytics Admin API" and "Google Search Console API" >
IAM > Service accounts > create one > Keys > add JSON key > upload it on the
dashboard's Website & search page. Then add the service account's email as
a Viewer in GA4 (Admin > Property access management) and as a user in Search
Console (Settings > Users and permissions). The property / site are found
automatically (or set GA4_PROPERTY_ID / GSC_SITE_URL in .env).

No API access? Exports work too: GA4 "Traffic acquisition" CSV (with the
"Session source / medium" dimension) and the Search Console Performance
export (zip or Queries.csv / Dates.csv / Pages.csv).
"""

import csv
import io
import json
import os
import re
import threading
import zipfile
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

from .config import PROJECT_ROOT
from .storage import get_connection, init_storage

STATE_KEY = "web_analytics"
DAYS = 120  # ~4 months
SECRETS_DIR = PROJECT_ROOT / "secrets"
KEY_FILE = SECRETS_DIR / "google_service_account.json"
SCOPES = [
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
]
GA_DATA = "https://analyticsdata.googleapis.com/v1beta"
GA_ADMIN = "https://analyticsadmin.googleapis.com/v1beta/accountSummaries"
GSC = "https://www.googleapis.com/webmasters/v3"
REFRESH_HOURS = 6

# Channel groups, in fixed chart order (colours follow the channel).
CHANNELS = ("Google search", "ChatGPT & AI assistants", "Direct", "Social media", "Paid ads", "Other sites & search")
AI_SOURCES = {
    "chatgpt": "ChatGPT", "openai": "ChatGPT", "perplexity": "Perplexity", "gemini": "Gemini",
    "bard.google": "Gemini", "copilot": "Microsoft Copilot", "bing.com/chat": "Microsoft Copilot",
    "claude.ai": "Claude", "meta.ai": "Meta AI", "deepseek": "DeepSeek", "you.com": "You.com", "grok": "Grok",
}
_SOCIAL = ("facebook", "instagram", "linkedin", "lnkd.in", "t.co", "twitter", "x.com", "youtube", "pinterest",
           "whatsapp", "wa.me", "fb.com", "threads", "snapchat", "reddit", "quora", "sharechat", "moj")

# Search Console query groups: product demand and buyer intent.
PRODUCTS = (
    ("Jaggery (gur)", ("jaggery", "gur ", " gur", "gud ", " gud", "jaggery powder", "gurh", "panela")),
    ("Brown sugar", ("brown sugar",)),
    ("Demerara sugar", ("demerara",)),
    ("Khandsari", ("khandsari",)),
    ("Sulphur-free sugar", ("sulphur free", "sulphurless", "sulfur free", "sulphur-free", "sulfurless", "sulphitation")),
    ("Raw / organic / natural sugar", ("raw sugar", "organic sugar", "natural sugar", "unrefined sugar", "desi khand")),
    ("Icing / caster sugar", ("icing sugar", "caster sugar", "powdered sugar", "castor sugar")),
    ("Sugar cubes & syrup", ("sugar cube", "sugar syrup", "golden syrup", "liquid jaggery")),
    ("Other sugar searches", ("sugar", "sweetener", "shakkar", "cheeni", "chini")),
)
BRAND_TERMS = ("dhampur",)
INTENT_TERMS = ("wholesale", "bulk", "supplier", "suppliers", "manufacturer", "manufacturers", "distributor",
                "dealer", "dealers", "price", "rate", "per kg", "50 kg", "25 kg", "b2b", "near me", "buy",
                "exporter", "trader", "quintal", "tonne", "ton ")


# ------------------------------------------------------------------ helpers

def classify_source(source, medium=""):
    """GA4 session source / medium -> (channel group, AI assistant name or '')."""
    s, m = (source or "").lower().strip(), (medium or "").lower().strip()
    for needle, name in AI_SOURCES.items():
        if needle in s:
            return "ChatGPT & AI assistants", name
    if m == "organic" and "google" in s:
        return "Google search", ""
    if m in ("cpc", "ppc", "paid", "paidsearch", "paid_search", "display", "cpm", "paid_social", "paidsocial") \
            or "googleads" in s or "doubleclick" in s:
        return "Paid ads", ""
    if s in ("(direct)", "direct", "") and m in ("(none)", "(not set)", "none", ""):
        return "Direct", ""
    if m in ("social", "social-network", "sm") or any(x in s for x in _SOCIAL):
        return "Social media", ""
    return "Other sites & search", ""


def classify_channel_group(group):
    """GA4 default channel group (exports without source / medium)."""
    g = (group or "").lower()
    if "organic search" in g:
        return "Google search"
    if "direct" in g:
        return "Direct"
    if "paid" in g or "display" in g or "cross-network" in g:
        return "Paid ads"
    if "social" in g:
        return "Social media"
    return "Other sites & search"


def product_of(query):
    q = f" {(query or '').lower()} "
    for name, terms in PRODUCTS:
        if any(t in q for t in terms):
            return name
    return ""


def is_branded(query):
    return any(t in (query or "").lower() for t in BRAND_TERMS)


_INTENT_RE = re.compile(r"\b(" + "|".join(re.escape(t.strip()) for t in INTENT_TERMS) + r")\b")


def has_intent(query):
    return bool(_INTENT_RE.search((query or "").lower()))


def _num(value):
    try:
        text = str(value).replace(",", "").replace("%", "").strip()
        return float(text) if text not in ("", "-", "(not set)") else 0.0
    except ValueError:
        return 0.0


def _state(con, value=None):
    if value is None:
        row = con.execute("SELECT value FROM integration_state WHERE key = ?", (STATE_KEY,)).fetchone()
        return json.loads(row["value"]) if row and row["value"] else {}
    con.execute(
        "INSERT INTO integration_state (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (STATE_KEY, json.dumps(value), datetime.now(timezone.utc).isoformat()),
    )
    con.commit()


def load():
    init_storage()
    with get_connection() as con:
        return _state(con)


def save(snapshot):
    init_storage()
    with get_connection() as con:
        _state(con, snapshot)


# ------------------------------------------------------------ summarising

def summarise_ga(rows, totals=None, pages=None, cities=None):
    """rows: dicts with day (optional), source, medium, sessions, users,
    engaged, key_events, purchases, revenue (channel optional)."""
    daily, channels, sources, ai = {}, {}, {}, {}
    for r in rows:
        channel = r.get("channel") or classify_source(r.get("source"), r.get("medium"))[0]
        ai_name = classify_source(r.get("source"), r.get("medium"))[1] if not r.get("channel") else ""
        sessions = r.get("sessions", 0)
        if r.get("day"):
            day = daily.setdefault(r["day"], {c: 0 for c in CHANNELS})
            day[channel] += sessions
        c = channels.setdefault(channel, {"channel": channel, "sessions": 0, "users": 0, "key_events": 0, "purchases": 0})
        for k in ("sessions", "users", "key_events", "purchases"):
            c[k] += r.get(k, 0)
        if r.get("source") is not None:
            key = f"{r.get('source')} / {r.get('medium')}"
            src = sources.setdefault(key, {"source": key, "channel": channel, "sessions": 0, "users": 0, "key_events": 0})
            for k in ("sessions", "users", "key_events"):
                src[k] += r.get(k, 0)
        if ai_name:
            a = ai.setdefault(ai_name, {"assistant": ai_name, "sessions": 0, "users": 0, "key_events": 0})
            for k in ("sessions", "users", "key_events"):
                a[k] += r.get(k, 0)

    if totals is None:
        totals = {k: sum(c[k] for c in channels.values()) for k in ("sessions", "users", "key_events", "purchases")}
        totals["revenue"] = sum(r.get("revenue", 0) for r in rows)
    order = {c: i for i, c in enumerate(CHANNELS)}
    return {
        "totals": {k: round(v, 2) if isinstance(v, float) else v for k, v in totals.items()},
        "daily": [{"day": d, **v} for d, v in sorted(daily.items())],
        "channels": sorted(channels.values(), key=lambda c: order[c["channel"]]),
        "sources": sorted(sources.values(), key=lambda s: -s["sessions"])[:25],
        "ai_assistants": sorted(ai.values(), key=lambda a: -a["sessions"]),
        "pages": pages or [],
        "cities": cities or [],
    }


def summarise_gsc(queries, daily=None, pages=None):
    """queries: dicts query, clicks, impressions, position."""
    products, branded, intent = {}, {"clicks": 0, "impressions": 0}, []
    for q in queries:
        q["product"] = product_of(q["query"])
        q["branded"] = is_branded(q["query"])
        q["intent"] = has_intent(q["query"])
        q["ctr"] = round(100 * q["clicks"] / q["impressions"], 1) if q["impressions"] else 0.0
        if q["product"]:
            p = products.setdefault(q["product"], {"product": q["product"], "impressions": 0, "clicks": 0,
                                                    "queries": 0, "top_query": q["query"], "_top": 0})
            p["impressions"] += q["impressions"]
            p["clicks"] += q["clicks"]
            p["queries"] += 1
            if q["impressions"] > p["_top"]:
                p["_top"], p["top_query"] = q["impressions"], q["query"]
        if q["branded"]:
            branded["clicks"] += q["clicks"]
            branded["impressions"] += q["impressions"]
        if q["intent"]:
            intent.append(q)
    for p in products.values():
        p.pop("_top", None)
        p["ctr"] = round(100 * p["clicks"] / p["impressions"], 1) if p["impressions"] else 0.0
    daily = daily or []
    total_clicks = sum(d["clicks"] for d in daily) if daily else sum(q["clicks"] for q in queries)
    total_impr = sum(d["impressions"] for d in daily) if daily else sum(q["impressions"] for q in queries)
    return {
        "totals": {"clicks": int(total_clicks), "impressions": int(total_impr),
                   "ctr": round(100 * total_clicks / total_impr, 2) if total_impr else 0.0},
        "daily": daily,
        "products": sorted(products.values(), key=lambda p: -p["impressions"]),
        "branded": branded,
        "queries": sorted(queries, key=lambda q: -q["impressions"])[:150],
        "intent_queries": sorted(intent, key=lambda q: -q["impressions"])[:50],
        "pages": (pages or [])[:25],
    }


# --------------------------------------------------------------- Google API

def key_info():
    if not KEY_FILE.exists():
        return None
    try:
        data = json.loads(KEY_FILE.read_text(encoding="utf-8"))
        return {"client_email": data.get("client_email", ""), "project_id": data.get("project_id", "")}
    except (OSError, ValueError):
        return None


def save_key(raw_bytes):
    try:
        data = json.loads(raw_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("That is not a JSON key file") from exc
    if data.get("type") != "service_account" or not data.get("private_key") or not data.get("client_email"):
        raise ValueError("Upload the service-account JSON key (type: service_account) from Google Cloud")
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(json.dumps(data), encoding="utf-8")
    return {"client_email": data["client_email"], "project_id": data.get("project_id", "")}


def _session():
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    creds = service_account.Credentials.from_service_account_file(str(KEY_FILE), scopes=SCOPES)
    return AuthorizedSession(creds)


def _check(response, what):
    if response.status_code == 200:
        return response.json()
    try:
        message = response.json().get("error", {}).get("message", response.text)
    except ValueError:
        message = response.text
    raise RuntimeError(f"{what}: {message[:300]}")


def find_ga_property(session):
    configured = os.getenv("GA4_PROPERTY_ID", "").strip()
    if configured:
        return configured.removeprefix("properties/")
    data = _check(session.get(GA_ADMIN, timeout=30), "Google Analytics Admin API")
    props = [p for a in data.get("accountSummaries", []) for p in a.get("propertySummaries", [])]
    if not props:
        raise RuntimeError("The service account has no Google Analytics property: add its email as a Viewer in GA4")
    preferred = next((p for p in props if "dhampur" in p.get("displayName", "").lower()), props[0])
    return preferred["property"].removeprefix("properties/")


def find_gsc_site(session):
    configured = os.getenv("GSC_SITE_URL", "").strip()
    if configured:
        return configured
    data = _check(session.get(f"{GSC}/sites", timeout=30), "Search Console API")
    sites = [s["siteUrl"] for s in data.get("siteEntry", []) if s.get("permissionLevel") != "siteUnverifiedUser"]
    if not sites:
        raise RuntimeError("The service account has no Search Console site: add its email under Users and permissions")
    return next((s for s in sites if "dhampur" in s), sites[0])


def _ga_report(session, prop, dimensions, metrics, limit=100000, order_metric=None):
    body = {
        "dateRanges": [{"startDate": f"{DAYS}daysAgo", "endDate": "today"}],
        "dimensions": [{"name": d} for d in dimensions],
        "metrics": [{"name": m} for m in metrics],
        "limit": limit,
    }
    if order_metric:
        body["orderBys"] = [{"metric": {"metricName": order_metric}, "desc": True}]
    data = _check(session.post(f"{GA_DATA}/properties/{prop}:runReport", json=body, timeout=60), "Google Analytics")
    out = []
    for row in data.get("rows", []):
        dims = [d.get("value", "") for d in row.get("dimensionValues", [])]
        mets = [_num(m.get("value")) for m in row.get("metricValues", [])]
        out.append((dims, mets))
    return out


def fetch_ga(session):
    prop = find_ga_property(session)
    metrics = ["sessions", "totalUsers", "engagedSessions", "keyEvents", "ecommercePurchases", "purchaseRevenue"]
    rows = []
    for (day, source, medium), m in _ga_report(session, prop, ["date", "sessionSource", "sessionMedium"], metrics):
        rows.append({"day": f"{day[:4]}-{day[4:6]}-{day[6:]}", "source": source, "medium": medium,
                     "sessions": int(m[0]), "users": int(m[1]), "engaged": int(m[2]),
                     "key_events": int(m[3]), "purchases": int(m[4]), "revenue": m[5]})
    total = _ga_report(session, prop, [], ["totalUsers", "sessions", "keyEvents", "ecommercePurchases",
                                           "purchaseRevenue", "newUsers"])
    t = total[0][1] if total else [0] * 6
    totals = {"users": int(t[0]), "sessions": int(t[1]), "key_events": int(t[2]), "purchases": int(t[3]),
              "revenue": round(t[4], 2), "new_users": int(t[5])}
    pages = [{"page": d[0], "sessions": int(m[0]), "key_events": int(m[1])}
             for d, m in _ga_report(session, prop, ["landingPage"], ["sessions", "keyEvents"], 20, "sessions")]
    cities = [{"city": d[0], "region": d[1], "users": int(m[0])}
              for d, m in _ga_report(session, prop, ["city", "region"], ["totalUsers"], 20, "totalUsers")
              if d[0] not in ("(not set)", "")]
    summary = summarise_ga(rows, totals, pages, cities)
    summary["property"] = prop
    return summary


def _gsc_query(session, site, dimensions, row_limit=1000):
    end = date.today() - timedelta(days=2)  # Search Console data lags ~2 days
    start = end - timedelta(days=DAYS - 1)
    body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": dimensions,
            "rowLimit": row_limit}
    url = f"{GSC}/sites/{quote(site, safe='')}/searchAnalytics/query"
    return _check(session.post(url, json=body, timeout=60), "Search Console").get("rows", [])


def fetch_gsc(session):
    site = find_gsc_site(session)
    queries = [{"query": r["keys"][0], "clicks": int(r["clicks"]), "impressions": int(r["impressions"]),
                "position": round(r["position"], 1)} for r in _gsc_query(session, site, ["query"], 2000)]
    daily = [{"day": r["keys"][0], "clicks": int(r["clicks"]), "impressions": int(r["impressions"])}
             for r in _gsc_query(session, site, ["date"], 500)]
    pages = [{"page": r["keys"][0], "clicks": int(r["clicks"]), "impressions": int(r["impressions"])}
             for r in _gsc_query(session, site, ["page"], 25)]
    summary = summarise_gsc(queries, sorted(daily, key=lambda d: d["day"]), pages)
    summary["site"] = site
    return summary


def refresh():
    """Pull GA4 + Search Console through the API; keeps whichever part works."""
    if not KEY_FILE.exists():
        raise RuntimeError("Upload the Google service-account key first")
    snapshot = load()
    session = _session()
    errors = {}
    for part, fetch in (("ga", fetch_ga), ("gsc", fetch_gsc)):
        try:
            snapshot[part] = fetch(session)
            snapshot[part]["source"] = "api"
            snapshot[part]["updated_at"] = datetime.now(timezone.utc).isoformat()
        except Exception as exc:  # report per source, keep the other
            errors[part] = str(exc)[:400]
    snapshot["errors"] = errors
    snapshot["refreshed_at"] = datetime.now(timezone.utc).isoformat()
    save(snapshot)
    return snapshot


# ------------------------------------------------------------- file uploads

def _csv_rows(text):
    """CSV text (GA4 exports start with '#' comment lines) -> (header, rows)."""
    lines = [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    rows = list(csv.reader(io.StringIO("\n".join(lines))))
    return (rows[0], rows[1:]) if rows else ([], [])


def _find(header, *names):
    norm = [re.sub(r"[^a-z0-9]+", " ", h.lower()).strip() for h in header]
    for name in names:
        for i, h in enumerate(norm):
            if h == name or h.startswith(name):
                return i
    return None


def _decode(data):
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_ga_csv(text):
    header, rows = _csv_rows(text)
    i_src = _find(header, "session source medium", "source medium", "first user source medium")
    i_group = _find(header, "session primary channel group", "session default channel group",
                    "primary channel group", "default channel group", "channel group")
    i_day = _find(header, "date", "day")
    i_sess = _find(header, "sessions")
    i_users = _find(header, "total users", "users", "active users")
    i_key = _find(header, "key events", "conversions")
    i_buy = _find(header, "ecommerce purchases", "purchases", "transactions")
    if i_sess is None or (i_src is None and i_group is None):
        raise ValueError("GA4 export needs a Sessions column and 'Session source / medium' (or channel group)")
    out = []
    for r in rows:
        if len(r) <= i_sess:
            continue
        label = r[i_src] if i_src is not None else r[i_group]
        if label.lower() in ("total", "grand total", "totals"):
            continue
        item = {"sessions": int(_num(r[i_sess])),
                "users": int(_num(r[i_users])) if i_users is not None and i_users < len(r) else 0,
                "key_events": int(_num(r[i_key])) if i_key is not None and i_key < len(r) else 0,
                "purchases": int(_num(r[i_buy])) if i_buy is not None and i_buy < len(r) else 0}
        if i_src is not None:
            source, _, medium = label.partition(" / ")
            item.update(source=source.strip(), medium=medium.strip())
        else:
            item["channel"] = classify_channel_group(label)
        if i_day is not None and i_day < len(r):
            raw = re.sub(r"\D", "", r[i_day])
            if len(raw) == 8:
                item["day"] = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        out.append(item)
    return summarise_ga(out)


def parse_gsc_files(files):
    """{filename: text} from a Search Console Performance export."""
    queries, daily, pages = [], [], []
    for name, text in files.items():
        header, rows = _csv_rows(text)
        i_clicks, i_impr = _find(header, "clicks"), _find(header, "impressions")
        if i_clicks is None or i_impr is None:
            continue
        i_pos = _find(header, "position", "average position")
        first = re.sub(r"[^a-z]+", " ", header[0].lower()).strip()
        for r in rows:
            if len(r) <= max(i_clicks, i_impr):
                continue
            base = {"clicks": int(_num(r[i_clicks])), "impressions": int(_num(r[i_impr]))}
            if "quer" in first:
                queries.append({"query": r[0], **base,
                                "position": round(_num(r[i_pos]), 1) if i_pos is not None else 0})
            elif first.startswith("date"):
                daily.append({"day": r[0][:10], **base})
            elif "page" in first:
                pages.append({"page": r[0], **base})
    if not queries and not daily:
        raise ValueError("No Search Console data found: upload the Performance export (zip or Queries.csv)")
    return summarise_gsc(queries, sorted(daily, key=lambda d: d["day"]), pages)


def import_upload(data, filename):
    """GA4 CSV, Search Console zip or Search Console CSV -> stored snapshot."""
    name = (filename or "").lower()
    snapshot = load()
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            files = {n: _decode(zf.read(n)) for n in zf.namelist() if n.lower().endswith(".csv")}
        snapshot["gsc"] = parse_gsc_files(files)
        part = "gsc"
    elif name.endswith(".csv"):
        text = _decode(data)
        header, _rows = _csv_rows(text)
        first = (header[0] if header else "").lower()
        if any(k in first for k in ("quer", "date", "page")) and _find(header, "impressions") is not None:
            snapshot["gsc"] = parse_gsc_files({filename: text})
            part = "gsc"
        else:
            snapshot["ga"] = parse_ga_csv(text)
            part = "ga"
    else:
        raise ValueError("Upload a .csv export or the Search Console .zip")
    snapshot[part]["source"] = "upload"
    snapshot[part]["updated_at"] = datetime.now(timezone.utc).isoformat()
    save(snapshot)
    return {"part": part, "snapshot": snapshot}


# ------------------------------------------------------------------ status

def status():
    snapshot = load()
    return {
        "key": key_info(),
        "days": DAYS,
        "ga_connected": bool(snapshot.get("ga")),
        "gsc_connected": bool(snapshot.get("gsc")),
        "errors": snapshot.get("errors", {}),
        "refreshed_at": snapshot.get("refreshed_at"),
        "measurement_id": "G-E0HFBGR76L",
        "website": "https://www.dhampurgreen.com",
    }


def report():
    snapshot = load()
    return {"status": status(), "ga": snapshot.get("ga"), "gsc": snapshot.get("gsc"), "channels": list(CHANNELS)}


class AutoRefresh:
    """Refresh the API data every REFRESH_HOURS while the dashboard runs."""

    def __init__(self):
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="web-analytics", daemon=True)
        self._thread.start()

    def _run(self):
        self._stop.wait(60)
        while not self._stop.is_set():
            if KEY_FILE.exists():
                try:
                    refresh()
                except Exception:
                    pass
            self._stop.wait(REFRESH_HOURS * 3600)

    def stop(self):
        self._stop.set()
