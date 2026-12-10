"""
The Delight Foods catalogue, read from the store's public Shopify feed
(https://www.delightfoods.com/products.json) and kept in data/delight/catalog.json.

Refreshed once a day by the background job, or on demand from the team page.
Product copy shown on our pages goes through `claim_safe` first: the store's
own titles and tags use words like "healthy" and "probiotic", which are health
claims under the FSSAI advertising rules, so we never repeat them.

python -m lead_engine.delight_foods.catalog      refresh now
"""

import html
import json
import re
import time
from datetime import datetime, timezone

import requests

from . import config

UA = "DelightFoodsLeadEngine/1.0 (catalogue sync)"
BESTSELLER_COLLECTIONS = ("best-selling-products", "frontpage")

# Words that make a health / nutrition claim. Sentences containing them are dropped
# from descriptions, and they are cut from titles.
_CLAIM_WORDS = re.compile(
    r"\b(health(y|ier|iest)?|probiotic\w*|immun\w*|digest\w*|gut|superfood|guilt[- ]?free|detox\w*|"
    r"boost\w*|weight|diabet\w*|cholesterol|nutritious|nourish\w*|wellness|medicin\w*|cure\w*|remed\w*|"
    r"chemical[- ]free|low[- ]gi|glycemic|metabolism|vitamin\w*|protein\w*|fib(?:re|er)\w*|ayurved\w*|cooling|"
    r"wholesome|less oily|refined sugar|clean label|calorie\w*|low[- ]fat|fat[- ]free|diet)\b",
    re.I)
_TITLE_TAIL = re.compile(r"\s*[–—-]\s*(healthy|nutritious)[^()]*$", re.I)


def claim_safe(text):
    """Drop every sentence that makes a health claim."""
    sentences = re.split(r"(?<=[.!?])\s+", text or "")
    return " ".join(s for s in sentences if s and not _CLAIM_WORDS.search(s)).strip()


def clean_title(title):
    title = _TITLE_TAIL.sub("", (title or "").replace(" ", " ")).strip()
    title = re.sub(r"\s+", " ", title)
    return _CLAIM_WORDS.sub("", title).replace("  ", " ").strip(" -–")


def bullets(text, limit=4):
    """The store's "✓ Made from Nendran Banana ✓ Fried in Coconut Oil" points, claim-safe."""
    if "✓" not in text:
        return []
    out = []
    for part in text.split("✓")[1:]:
        item = re.split(r"\s+(Why|Ingredients|Description|How|Perfect for|Best)", part.strip())[0].strip(" .:-")
        if item and len(item) <= 40 and not _CLAIM_WORDS.search(item) and item not in out:
            out.append(item)
        if len(out) == limit:
            break
    return out


def _text(body_html):
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body_html or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def image_url(src, width=600):
    if not src:
        return ""
    sep = "&" if "?" in src else "?"
    return f"{src}{sep}width={width}"


def normalise(product, bestsellers=()):
    variants = product.get("variants") or []
    available = [v for v in variants if v.get("available")]
    pool = available or variants
    cheapest = min(pool, key=lambda v: float(v.get("price") or 0)) if pool else {}
    price = float(cheapest.get("price") or 0)
    mrp = float(cheapest.get("compare_at_price") or 0) or None
    text = _text(product.get("body_html"))
    description = claim_safe(re.sub(r"✓[^✓]*?(?=✓|Why |$)", " ", text))
    images = [i.get("src") for i in product.get("images") or [] if i.get("src")]
    return {
        "id": product.get("id"),
        "handle": product["handle"],
        "title": clean_title(product.get("title")),
        "raw_title": product.get("title", ""),
        "vendor": product.get("vendor", ""),
        "type": product.get("product_type", ""),
        "tags": [t.strip().lower() for t in product.get("tags") or []],
        "price": price,
        "mrp": mrp if mrp and mrp > price else None,
        "sizes": [v.get("title") for v in variants if v.get("title") and v.get("title") != "Default Title"],
        "available": bool(available),
        "image": images[0] if images else "",
        "images": images[:4],
        "bullets": bullets(text),
        "description": re.sub(r"\s+", " ", description).strip()[:400],
        "bestseller": product["handle"] in bestsellers,
        "url": f"{config.STORE_URL}/products/{product['handle']}",
        "updated_at": product.get("updated_at"),
    }


def _get_json(session, url):
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r.json()


def fetch():
    """Download the full catalogue from delightfoods.com. Returns the normalised list."""
    session = requests.Session()
    session.headers["User-Agent"] = UA
    raw, page = [], 1
    while page <= 20:
        batch = _get_json(session, f"{config.STORE_URL}/products.json?limit=250&page={page}").get("products", [])
        raw += batch
        if len(batch) < 250:
            break
        page += 1
        time.sleep(1)
    bestsellers = set()
    for handle in BESTSELLER_COLLECTIONS:
        try:
            items = _get_json(session, f"{config.STORE_URL}/collections/{handle}/products.json?limit=250")
            bestsellers |= {p["handle"] for p in items.get("products", [])}
        except requests.RequestException:
            pass
    return [normalise(p, bestsellers) for p in raw if p.get("handle")]


def refresh():
    products = fetch()
    if not products:
        raise RuntimeError("delightfoods.com returned no products")
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "products": products}
    tmp = config.CATALOG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(config.CATALOG_FILE)
    _cache.clear()
    return payload


_cache = {}


def load():
    """The saved catalogue ({fetched_at, products}); empty when never synced."""
    try:
        mtime = config.CATALOG_FILE.stat().st_mtime
    except FileNotFoundError:
        return {"fetched_at": None, "products": []}
    if _cache.get("mtime") != mtime:
        _cache["data"] = json.loads(config.CATALOG_FILE.read_text(encoding="utf-8"))
        _cache["mtime"] = mtime
    return _cache["data"]


def products(only_available=True):
    items = load()["products"]
    return [p for p in items if p["available"]] if only_available else list(items)


def by_handle(handle):
    return next((p for p in load()["products"] if p["handle"] == handle), None)


def age_hours():
    fetched = load().get("fetched_at")
    if not fetched:
        return None
    return (datetime.now(timezone.utc) - datetime.fromisoformat(fetched)).total_seconds() / 3600


if __name__ == "__main__":
    data = refresh()
    live = sum(p["available"] for p in data["products"])
    print(f"{len(data['products'])} products ({live} in stock) saved to {config.CATALOG_FILE}")
