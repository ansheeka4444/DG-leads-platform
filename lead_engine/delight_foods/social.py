"""
Delight Foods social media autopilot.

1. Plans a content calendar: every platform gets its own rhythm, every post a
   persona (festive gifting moves up before festivals), a real in-stock product
   from delightfoods.com with its photo, and a caption written for that
   platform and persona.
2. Checks every caption against the FSSAI claim words before it can go out.
3. Posts by itself when the platform is connected and the post is approved
   (or "auto-approve" is on): Instagram and Facebook (Meta Graph API),
   Pinterest (API v5) and LinkedIn (Company Page). YouTube Shorts get a shot
   list and script to film, WhatsApp gets a Status / broadcast text: those two
   are posted by a person, and the team page marks them done.

Every link carries UTM tags (utm_source=<platform>, utm_campaign=<persona>), so
the store's Google Analytics and our own counters show which platform and
persona brought each visit and order.
"""

import logging
import random
import re
import threading
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

import requests

from . import captions, catalog, config, personas, store

log = logging.getLogger("delight.social")

BRAND_TAGS = ["#DelightFoods", "#TraditionsOnYourPlate"]

PLATFORMS = {
    "instagram": {"label": "Instagram", "auto": True, "times": ["12:30", "19:30"], "days": "daily", "audience": "b2c",
                  "tags": 12, "note": "Needs an Instagram Business account linked to the Facebook Page."},
    "facebook": {"label": "Facebook Page", "auto": True, "times": ["13:00", "20:00"], "days": "daily", "audience": "mixed",
                 "tags": 3, "note": "Posts as the Delight Foods India Page."},
    "pinterest": {"label": "Pinterest", "auto": True, "times": ["11:00", "21:00"], "days": "daily", "audience": "b2c",
                  "tags": 0, "note": "Product pins; food is the most searched topic on Pinterest India."},
    "linkedin": {"label": "LinkedIn Page", "auto": True, "times": ["10:00", "17:30"], "days": "daily", "audience": "b2b",
                 "tags": 4, "note": "Corporate gifting, HoReCa and retail partner posts."},
    "youtube": {"label": "YouTube Shorts", "auto": False, "times": ["12:00", "18:00"], "days": "daily", "audience": "b2c",
                "tags": 5, "note": "Connect the channel, attach a finished MP4, then publish approved Shorts at their scheduled time."},
    "whatsapp": {"label": "WhatsApp Status / broadcast", "auto": False, "times": ["09:00", "18:30"], "days": "daily",
                 "audience": "b2c", "tags": 0, "note": "Copy to the Delight Foods WhatsApp Status or broadcast list."},
}

# Dates that change the mix (festive gifting leads in the run-up).
FESTIVALS = [
    ("12-25", "Christmas", 10), ("01-01", "New Year", 7), ("01-13", "Lohri", 5), ("01-14", "Makar Sankranti", 7),
    ("01-26", "Republic Day", 3), ("02-14", "Valentine's Day", 6), ("08-15", "Independence Day", 3),
]

CLAIM_CHECK = re.compile(
    r"\b(health(y|ier)?|probiotic|immun\w*|digest\w*|gut health|superfood|guilt[- ]free|detox|boost\w*|weight loss|"
    r"diabet\w*|cholesterol|nutritious|cure|remedy|chemical[- ]free|low[- ]gi|protein|fib(re|er))\b", re.I)


# ------------------------------------------------------------------ connections

def _creds(platform):
    return store.get_setting(f"social:{platform}", {}) or {}


def connected(platform):
    c = _creds(platform)
    return {
        "facebook": bool(c.get("page_id") and c.get("page_token")),
        "instagram": bool(c.get("ig_user_id") and c.get("page_token")),
        "pinterest": bool(c.get("token") and c.get("board_id")),
        "linkedin": bool(c.get("token") and c.get("org_id")),
        "youtube": bool(c.get("refresh_token") and c.get("channel_id")),
    }.get(platform, False)


def status():
    out = []
    for key, p in PLATFORMS.items():
        c = _creds(key)
        out.append({"platform": key, "label": p["label"], "auto": p["auto"], "connected": connected(key),
                    "account": c.get("account_name") or c.get("board_name") or "", "note": p["note"]})
    return {"platforms": out, "auto_approve": bool(store.get_setting("social_auto_approve", False)),
            "autofill": bool(store.get_setting("social_autofill", True))}


GRAPH = "https://graph.facebook.com/v27.0"


def connect_meta(token):
    """Paste one Meta access token (Graph API Explorer / Business settings). Finds the
    Delight Foods Page, its long-lived Page token and the linked Instagram account."""
    r = requests.get(f"{GRAPH}/me/accounts", params={
        "access_token": token, "fields": "id,name,access_token,instagram_business_account{id,username}"}, timeout=20)
    data = r.json()
    if "error" in data:
        raise ValueError(data["error"].get("message", "Meta rejected the token"))
    pages = data.get("data") or []
    if not pages:
        raise ValueError("This token has no Facebook Page. Log in as an admin of the Delight Foods Page.")
    page = next((p for p in pages if "delight" in p["name"].lower()), pages[0])
    ig = page.get("instagram_business_account") or {}
    fb = {"page_id": page["id"], "page_token": page["access_token"], "account_name": page["name"]}
    store.set_setting("social:facebook", fb)
    store.set_setting("social:instagram", {**fb, "ig_user_id": ig.get("id"),
                                           "account_name": f"@{ig['username']}" if ig.get("username") else ""})
    return {"page": page["name"], "instagram": ig.get("username"),
            "warning": None if ig else "No Instagram Business account is linked to this Page yet."}


def connect_pinterest(token, board_name=""):
    r = requests.get("https://api.pinterest.com/v5/boards", headers={"Authorization": f"Bearer {token}"},
                     params={"page_size": 100}, timeout=20)
    if r.status_code != 200:
        raise ValueError(f"Pinterest rejected the token ({r.status_code}): {r.text[:200]}")
    boards = r.json().get("items") or []
    if not boards:
        raise ValueError("No boards on this Pinterest account. Create a board such as 'Delight Foods' first.")
    board = next((b for b in boards if board_name and board_name.lower() in b["name"].lower()), boards[0])
    store.set_setting("social:pinterest", {"token": token, "board_id": board["id"], "board_name": board["name"]})
    return {"board": board["name"], "boards": [b["name"] for b in boards]}


def connect_linkedin(token, org_id):
    org_id = re.sub(r"\D", "", str(org_id))
    if not org_id:
        raise ValueError("Enter the Company Page ID (the number in linkedin.com/company/<id>/admin).")
    store.set_setting("social:linkedin", {"token": token, "org_id": org_id, "account_name": f"Company {org_id}"})
    return {"org_id": org_id}


def disconnect(platform):
    store.set_setting(f"social:{platform}", {})


# ------------------------------------------------------------------ content

def utm_link(url, platform, persona, medium="social"):
    sep = "&" if "?" in url else "?"
    return url + sep + urlencode({"utm_source": platform, "utm_medium": medium, "utm_campaign": persona})


def landing_link(persona, platform):
    """Landing page when it has a fixed public address, else the store itself."""
    base = config.public_url()
    if base:
        return utm_link(f"{base}/delight/p/{persona}", platform, persona)
    if personas.get(persona)["type"] == "b2b":
        return utm_link(f"{config.STORE_URL}/pages/bulk-orders", platform, persona)
    return None


def upcoming_festival(day):
    for mmdd, name, lead_days in FESTIVALS:
        month, dom = map(int, mmdd.split("-"))
        for year in (day.year, day.year + 1):
            fest = date(year, month, dom)
            if 0 <= (fest - day).days <= lead_days:
                return name, fest
    return None, None


def _occasion(day):
    name, _ = upcoming_festival(day)
    if name:
        return name
    return "weekend" if day.weekday() >= 4 else "festive season" if day.month in (9, 10, 11) else "family get-together"


def _region(product):
    hay = f"{product['title']} {' '.join(product['tags'])}".lower()
    return next((f"{place} {word}" for word, place in personas.REGION_FOOD.items() if word in hay), "home food")


def claims_in(text):
    return sorted({m.group(0).lower() for m in CLAIM_CHECK.finditer(text or "")})


def _price(product):
    line = f"₹{product['price']:,.0f}"
    if product.get("mrp"):
        line += f" (MRP ₹{product['mrp']:,.0f})"
    return line


def write_post(platform, slug, product, day, rng=random):
    """Caption (and title) for one platform, persona and product."""
    p = personas.get(slug)
    occasion = _occasion(day)
    angle = rng.choice(p["angles"]).format(product=product["title"], occasion=occasion, region_food=_region(product))
    points = " · ".join(product.get("bullets", [])[:3])
    product_link = utm_link(product["url"], platform, slug)
    link = landing_link(slug, platform) if p["type"] == "b2b" else product_link
    link = link or product_link
    tags = (p["hashtags"] + BRAND_TAGS)[:PLATFORMS[platform]["tags"]] if PLATFORMS[platform]["tags"] else []
    hashtags = " ".join(tags)
    title = f"{product['title']} | {config.BRAND}"
    fest, _ = upcoming_festival(day)

    region = _region(product)
    if platform == "instagram":
        caption = captions.instagram(p, slug, product, occasion, region, _price(product), rng=rng,
                                     claims_in=claims_in, tags=tags, phone=config.phone())
    elif platform == "facebook":
        caption = captions.facebook(p, slug, product, occasion, region, _price(product), link, rng=rng,
                                    claims_in=claims_in, tags=tags, phone=config.phone())
    elif platform == "pinterest":
        title = f"{product['title']}: {p['label']} pick"[:100]
        caption = (f"{angle} {points}. {p['sub']} Order online from Delight Foods, delivered across India.")[:480]
    elif platform == "linkedin":
        caption = (f"{angle}\n\n{p['sub']}\n\n" + "\n".join(f"• {w}" for w in p["why"]) +
                   f"\n\nEnquire: {link} or WhatsApp {config.phone()}.\n\n{hashtags}")
    elif platform == "youtube":
        title = f"{product['title']} 🤤 {'#' + fest.replace(' ', '') if fest else '#Shorts'} #DelightFoods"[:100]
        caption = (
            "SHORT (20-30 sec, vertical, phone camera)\n"
            f"0-3s HOOK (text on screen): \"{angle}\"\n"
            f"3-10s: unbox the {product['title']} pack on a kitchen counter, close-up of the product.\n"
            f"10-20s: serve it the way {p['label'].lower()}s love it; one bite or pour shot.\n"
            f"20-30s: pack shot with the price {_price(product)} and \"Order on delightfoods.com\".\n"
            f"Voice-over (Hinglish): \"{angle}\"\n\n"
            f"DESCRIPTION\n{angle}\nOrder: {link}\n{' '.join(tags)}")
    else:  # whatsapp
        caption = captions.whatsapp(p, slug, product, occasion, region, _price(product), link, rng=rng, claims_in=claims_in)
    return {"caption": caption.strip(), "title": title, "link": link,
            "image_url": catalog.image_url(product["image"], 1080) + "&format=pjpg" if product["image"] else ""}


def _days_for(platform):
    days = PLATFORMS[platform]["days"]
    return range(7) if days == "daily" else days


def _persona_for(platform, day, index):
    audience = PLATFORMS[platform]["audience"]
    fest, fest_day = upcoming_festival(day)
    if audience == "b2b":
        pool = personas.B2B
    elif audience == "mixed":
        pool = personas.B2C + (["corporate-gifting"] if day.weekday() == 2 else [])
        if day.weekday() == 2:
            return "corporate-gifting"  # Wednesday: B2B post on Facebook
    else:
        pool = personas.B2C
    if fest and audience != "b2b" and (index % 2 == 0 or fest_day == day):
        return "festive-gifting"
    if fest and audience == "b2b":
        return "corporate-gifting" if index % 2 == 0 else pool[index % len(pool)]
    return pool[index % len(pool)]


def plan(days=14, start=None, platforms=None, seed=None):
    """Create draft (or approved) posts for the coming days. Skips slots that already have one."""
    rng = random.Random(seed)
    start = start or date.today() + timedelta(days=1)
    approve = bool(store.get_setting("social_auto_approve", False))
    platforms = platforms or list(PLATFORMS)
    recent = {(r["platform"], r["product"]) for r in store.rows(
        "SELECT platform, product FROM social_posts WHERE scheduled_at >= ?",
        ((start - timedelta(days=21)).isoformat(),))}
    existing = {(r["platform"], r["scheduled_at"][:16]) for r in store.rows(
        "SELECT platform, scheduled_at FROM social_posts WHERE status != 'skipped' AND scheduled_at >= ?",
        (start.isoformat(),))}
    created = 0
    with store.connect() as con:
        for platform in platforms:
            counter = store.one("SELECT COUNT(*) n FROM social_posts WHERE platform=?", (platform,))["n"]
            for offset, slot_time in [(o, t) for o in range(days) for t in PLATFORMS[platform]["times"]]:
                day = start + timedelta(days=offset)
                when = f"{day.isoformat()}T{slot_time}:00"
                if day.weekday() not in _days_for(platform) or (platform, when[:16]) in existing:
                    continue
                slug = _persona_for(platform, day, counter)
                picks = personas.products_for(slug, 24)
                fresh = [p for p in picks if (platform, p["handle"]) not in recent] or picks
                if not fresh:
                    continue
                product = rng.choice(fresh[:10])
                recent.add((platform, product["handle"]))
                post = write_post(platform, slug, product, day, rng)
                flagged = claims_in(post["caption"] + " " + post["title"])
                status = "draft" if flagged or not approve else "approved"
                con.execute(
                    "INSERT INTO social_posts(platform, persona, product, theme, caption, image_url, link, title, "
                    "scheduled_at, status, error, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (platform, slug, product["handle"], _occasion(day), post["caption"], post["image_url"],
                     post["link"], post["title"], when, status,
                     f"Check wording: {', '.join(flagged)}" if flagged else None, store.now()))
                counter += 1
                created += 1
    return created


def calendar(start=None, days=21):
    start = start or (date.today() - timedelta(days=2))
    end = start + timedelta(days=days)
    return store.rows("SELECT * FROM social_posts WHERE scheduled_at >= ? AND scheduled_at < ? AND status != 'skipped' "
                      "ORDER BY scheduled_at, platform", (start.isoformat(), end.isoformat()))


def regenerate(post_id):
    post = store.one("SELECT * FROM social_posts WHERE id=?", (post_id,))
    if not post or post["status"] == "posted":
        raise ValueError("Only unposted posts can be rewritten")
    picks = personas.products_for(post["persona"], 24)
    product = random.choice([p for p in picks if p["handle"] != post["product"]] or picks)
    day = date.fromisoformat(post["scheduled_at"][:10])
    new = write_post(post["platform"], post["persona"], product, day)
    with store.connect() as con:
        con.execute("UPDATE social_posts SET product=?, caption=?, title=?, image_url=?, link=?, error=NULL, "
                    "status='draft' WHERE id=?",
                    (product["handle"], new["caption"], new["title"], new["image_url"], new["link"], post_id))


def update_post(post_id, caption=None, status=None, scheduled_at=None):
    sets, params = [], []
    if caption is not None:
        flagged = claims_in(caption)
        if flagged and status == "approved":
            raise ValueError(f"Remove claim words before approving: {', '.join(flagged)}")
        sets += ["caption=?", "error=?"]
        params += [caption, f"Check wording: {', '.join(flagged)}" if flagged else None]
    if status:
        if status == "approved" and caption is None:
            post = store.one("SELECT caption FROM social_posts WHERE id=?", (post_id,))
            flagged = claims_in(post["caption"]) if post else []
            if flagged:
                raise ValueError(f"Remove claim words before approving: {', '.join(flagged)}")
        sets.append("status=?")
        params.append(status)
        if status == "posted":
            sets.append("posted_at=?")
            params.append(store.now())
    if scheduled_at:
        sets.append("scheduled_at=?")
        params.append(scheduled_at)
    if sets:
        with store.connect() as con:
            con.execute(f"UPDATE social_posts SET {', '.join(sets)} WHERE id=?", [*params, post_id])


def approve_all(until=None):
    until = until or (date.today() + timedelta(days=8)).isoformat()
    with store.connect() as con:
        cur = con.execute("UPDATE social_posts SET status='approved' WHERE status='draft' AND error IS NULL "
                          "AND scheduled_at < ?", (until,))
        return cur.rowcount


# ------------------------------------------------------------------ publishing

def _meta_post(post):
    c = _creds(post["platform"])
    token = c["page_token"]
    if post["platform"] == "facebook":
        if post["image_url"]:
            r = requests.post(f"{GRAPH}/{c['page_id']}/photos", timeout=60,
                              data={"url": post["image_url"], "caption": post["caption"], "access_token": token})
        else:
            r = requests.post(f"{GRAPH}/{c['page_id']}/feed", timeout=60,
                              data={"message": post["caption"], "link": post["link"], "access_token": token})
        data = r.json()
        if "error" in data:
            raise RuntimeError(data["error"].get("message"))
        rid = data.get("post_id") or data.get("id")
        return rid, f"https://www.facebook.com/{rid}"
    # Instagram: create the media container, wait until it is ready, publish.
    ig = c["ig_user_id"]
    r = requests.post(f"{GRAPH}/{ig}/media", timeout=60,
                      data={"image_url": post["image_url"], "caption": post["caption"], "access_token": token}).json()
    if "error" in r:
        raise RuntimeError(r["error"].get("message"))
    creation = r["id"]
    for _ in range(10):
        state = requests.get(f"{GRAPH}/{creation}", params={"fields": "status_code", "access_token": token},
                             timeout=30).json().get("status_code")
        if state in ("FINISHED", None):
            break
        if state == "ERROR":
            raise RuntimeError("Instagram could not process the image")
        time.sleep(3)
    done = requests.post(f"{GRAPH}/{ig}/media_publish", timeout=60,
                         data={"creation_id": creation, "access_token": token}).json()
    if "error" in done:
        raise RuntimeError(done["error"].get("message"))
    link = requests.get(f"{GRAPH}/{done['id']}", params={"fields": "permalink", "access_token": token},
                        timeout=30).json().get("permalink", "")
    return done["id"], link


def _pinterest_post(post):
    c = _creds("pinterest")
    r = requests.post("https://api.pinterest.com/v5/pins", timeout=60,
                      headers={"Authorization": f"Bearer {c['token']}"},
                      json={"board_id": c["board_id"], "title": post["title"][:100],
                            "description": post["caption"][:500], "link": post["link"],
                            "media_source": {"source_type": "image_url", "url": post["image_url"]}})
    if r.status_code >= 300:
        raise RuntimeError(f"Pinterest {r.status_code}: {r.text[:300]}")
    pin = r.json()["id"]
    return pin, f"https://www.pinterest.com/pin/{pin}/"


def _linkedin_post(post):
    c = _creds("linkedin")
    body = {
        "author": f"urn:li:organization:{c['org_id']}", "commentary": post["caption"], "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": {"article": {"source": post["link"], "title": post["title"][:200]}},
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
    }
    r = requests.post("https://api.linkedin.com/rest/posts", json=body, timeout=60, headers={
        "Authorization": f"Bearer {c['token']}", "LinkedIn-Version": c.get("version", "202510"),
        "X-Restli-Protocol-Version": "2.0.0"})
    if r.status_code >= 300:
        raise RuntimeError(f"LinkedIn {r.status_code}: {r.text[:300]}")
    urn = r.headers.get("x-restli-id", "")
    return urn, f"https://www.linkedin.com/feed/update/{urn}/" if urn else ""


PUBLISHERS = {"facebook": _meta_post, "instagram": _meta_post, "pinterest": _pinterest_post,
              "linkedin": _linkedin_post}


def publish(post_id):
    post = store.one("SELECT * FROM social_posts WHERE id=?", (post_id,))
    if not post:
        raise ValueError("Post not found")
    if post["status"] == "posted":
        return post
    if claims_in(post["caption"]):
        raise ValueError("The caption has claim words; edit it first")
    if post["platform"] not in PUBLISHERS:
        raise ValueError(f"{PLATFORMS[post['platform']]['label']} is posted by hand: copy the caption, post it, "
                         "then press 'Mark posted'")
    if not connected(post["platform"]):
        raise ValueError(f"{PLATFORMS[post['platform']]['label']} is not connected (Connect tab)")
    try:
        remote_id, url = PUBLISHERS[post["platform"]](post)
    except Exception as exc:  # network / API errors are shown on the post
        with store.connect() as con:
            con.execute("UPDATE social_posts SET status='failed', error=? WHERE id=?", (str(exc)[:500], post_id))
        raise
    with store.connect() as con:
        con.execute("UPDATE social_posts SET status='posted', remote_id=?, remote_url=?, posted_at=?, error=NULL "
                    "WHERE id=?", (remote_id, url, store.now(), post_id))
    return store.one("SELECT * FROM social_posts WHERE id=?", (post_id,))


def run_due():
    """Publish every approved post whose time has come (in the last 6 hours), on connected platforms.
    Older missed posts are left alone, so connecting an account never fires a backlog at once."""
    since = (datetime.now() - timedelta(hours=6)).isoformat(timespec="seconds")
    due = store.rows("SELECT id, platform FROM social_posts WHERE status='approved' AND scheduled_at <= ? "
                     "AND scheduled_at >= ?", (store.now(), since))
    done = 0
    for row in due:
        if PLATFORMS[row["platform"]]["auto"] and connected(row["platform"]):
            try:
                publish(row["id"])
                done += 1
            except Exception as exc:
                log.warning("social post %s failed: %s", row["id"], exc)
    return done


def summary():
    by = store.rows("SELECT platform, status, COUNT(*) n FROM social_posts GROUP BY platform, status")
    clicks = store.rows("SELECT source, COUNT(*) n FROM events WHERE kind IN ('view','click') "
                        "AND source IN ('instagram','facebook','pinterest','linkedin','youtube','whatsapp') "
                        "GROUP BY source")
    return {"posts": by, "visits_from_social": {r["source"]: r["n"] for r in clicks}}


# ------------------------------------------------------------------ background

class Autopilot:
    """Every 5 minutes: publish due posts. Every day: refresh the catalogue and keep
    the calendar filled two weeks ahead."""

    def __init__(self, interval=300):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="delight-autopilot", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def tick(self):
        age = catalog.age_hours()
        if age is None or age > 24:
            try:
                catalog.refresh()
            except Exception as exc:
                log.warning("catalogue refresh failed: %s", exc)
        if catalog.products() and store.get_setting("social_autofill", True):
            last = store.get_setting("social_last_fill")
            if last != date.today().isoformat():
                plan(days=14)
                store.set_setting("social_last_fill", date.today().isoformat())
        run_due()

    def _loop(self):
        self._stop.wait(20)  # let the server finish starting
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:
                log.warning("delight autopilot: %s", exc)
            self._stop.wait(self.interval)
