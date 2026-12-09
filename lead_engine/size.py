"""
Buyer size ("big leads"): how much a business is likely to buy.

size_score (0-100) =
    chain / branches      same brand at several locations (A2B, Milma, Spencer's)
  + registered company    Pvt Ltd / Limited / LLP in the name
  + factory / plant       manufacturer category or factory / plant / unit words
  + popularity            Google Maps review count (when the lead came from Google)
  + organised business    own website + email on its own domain

A "big buyer" is a relevant lead (buyer-fit >= 35) with size_score >= 40.

    python -m lead_engine.size        # recompute for every lead
"""

import json
import re
from collections import Counter

from .scoring import FREE_MAIL_DOMAINS

BIG_THRESHOLD = 40
BIG_BUYERS_SOURCE = "Big buyers list"  # curated national food / FMCG / dairy / chain companies
BIG_MIN_FIT = 35

# Words that say nothing about the brand: a name made only of these
# ("Sri Bakery", "New Sweet Shop") is not counted as a chain.
GENERIC_WORDS = {
    "sri", "shri", "shree", "new", "the", "and", "of", "a", "bakery", "bakers", "baker",
    "sweets", "sweet", "shop", "stores", "store", "dairy", "milk", "booth", "supermarket",
    "super", "market", "mart", "cafe", "tea", "coffee", "juice", "ice", "cream", "general",
    "kirana", "provision", "provisions", "centre", "center", "corner", "house", "point",
    "food", "foods", "hotel", "restaurant", "cake", "cakes", "family", "fresh", "daily",
    "needs", "parlour", "parlor", "stall", "traders", "agency", "agencies", "enterprises",
    "fancy", "variety", "departmental", "department", "mini", "big", "india", "indian",
    "chai", "snacks", "hut", "world", "palace", "plaza", "outlet", "branch", "unit",
    "best", "royal", "famous", "golden", "grand", "modern", "city", "star", "crown",
    "national", "deluxe", "quality", "special", "ration", "grocery", "groceries",
    "vegetable", "vegetables", "fish", "meat", "chicken", "flour", "mill", "mills",
    "chakki", "atta", "society", "booth", "toddy", "parlour", "iyengar", "bazaar",
    "bazar", "s", "co", "op", "shoppe", "corner", "cool", "drinks", "bar", "store",
    "medical", "fruits", "fruit", "bakes", "mithai", "bhandar", "kitchen", "express",
    "bangalore", "bombay", "delhi", "madras", "kerala", "punjabi", "hyderabad", "kolkata",
    "small", "stationary", "stationery", "xerox", "medicals",
}

# A brand made of one of these alone is shared by many unrelated shops
# ("Krishna Bakery", "Gupta Sweets") and is not treated as a chain.
COMMON_NAMES = {
    "krishna", "sri krishna", "ganesh", "ganesha", "lakshmi", "laxmi", "mahalakshmi", "sai",
    "balaji", "durga", "shiva", "siva", "ram", "rama", "hanuman", "venkateswara", "murugan",
    "ayyappa", "jai", "jay", "maa", "om", "gupta", "sharma", "agarwal", "agrawal", "bansal",
    "jain", "raj", "jaya", "surya", "ganga", "kumar", "anand", "hari", "annapurna", "bharat",
    "kr", "rk", "sk", "sri sai", "shiv", "radha", "radhe", "shyam", "vinayaka", "amma",
}

_COMPANY_RE = re.compile(r"\b(pvt\.?|private|limited|ltd\.?|llp|corporation|co-?operative|federation)\b", re.I)
_FACTORY_RE = re.compile(r"\b(factory|plant|industries|industry|manufactur\w*|processing|mills?|unit\s*\d*)\b", re.I)
_MANUFACTURER_CATEGORIES = {"food_industry", "beverages_industry", "brewery_industry", "distillery_industry",
                            "food_manufacturer", "food_factory", "brewery", "distillery", "winery"}


def brand_key(name):
    """'Adyar Ananda Bhavan - T Nagar' -> 'adyar ananda bhavan'; '' when generic."""
    text = (name or "").lower()
    text = re.split(r"\s[-|–(]\s?|,|\(", text)[0]
    text = _COMPANY_RE.sub(" ", text)
    words = re.findall(r"[a-z0-9]+", text)
    distinctive = " ".join(w for w in words if w not in GENERIC_WORDS and not w.isdigit())
    if len(distinctive) < 3 or distinctive in COMMON_NAMES:
        return ""
    return " ".join(words)


_QUANTITY_RE = re.compile(r"\b(\d[\d,.]*)\s*(mt|metric\s*tons?|metric\s*tonnes?|tonnes?|tons?|quintals?)\b", re.I)


def size_for(row, branches):
    """(score, reasons) for one lead; ``branches`` = leads sharing its brand."""
    score, reasons = 0, []
    quantity = _QUANTITY_RE.search(row["notes"] or "") if "notes" in row.keys() else None
    if quantity:
        score += 60
        reasons.append(f"Asked for {quantity.group(0)}: bulk order")
    if ("source_name" in row.keys()) and row["source_name"] == BIG_BUYERS_SOURCE:
        score += 60
        reasons.append("National brand / large company (big-buyers list)")
    if branches >= 10:
        score += 60
    elif branches >= 5:
        score += 45
    elif branches >= 3:
        score += 30
    elif branches == 2:
        score += 15
    if branches >= 2:
        reasons.append(f"Chain: {branches} branches found")

    name = row["business_name"] or ""
    if _COMPANY_RE.search(name):
        score += 15
        reasons.append("Registered company (Pvt Ltd / Limited)")
    if (row["category"] or "") in _MANUFACTURER_CATEGORIES or _FACTORY_RE.search(name):
        score += 15
        reasons.append("Factory / manufacturing unit")

    reviews = row["review_count"] or 0
    if reviews >= 1000:
        score += 30
    elif reviews >= 300:
        score += 20
    elif reviews >= 100:
        score += 10
    if reviews >= 100:
        reasons.append(f"Popular: {reviews:,} Google reviews")

    email = (row["email"] or "").lower()
    domain = email.rsplit("@", 1)[1] if "@" in email else ""
    if row["website"] and domain and domain not in FREE_MAIL_DOMAINS:
        score += 10
        reasons.append("Organised business (own website and email domain)")

    return min(score, 100), reasons


def update_size_scores(con):
    """Recompute branch_count / size_score / size_reasons for every lead."""
    rows = con.execute(
        "SELECT id, business_name, category, email, website, review_count, notes, source_name FROM contact_recovery"
    ).fetchall()
    keys = {row["id"]: brand_key(row["business_name"]) for row in rows}
    counts = Counter(k for k in keys.values() if k)
    updates = []
    for row in rows:
        key = keys[row["id"]]
        branches = counts[key] if key else 1
        score, reasons = size_for(row, branches)
        updates.append((branches, score, json.dumps(reasons, ensure_ascii=False), row["id"]))
    con.executemany(
        "UPDATE contact_recovery SET branch_count = ?, size_score = ?, size_reasons = ? WHERE id = ?",
        updates,
    )
    con.commit()
    return sum(1 for u in updates if u[1] >= BIG_THRESHOLD)


def main():
    from .storage import get_connection, init_storage

    init_storage()
    with get_connection() as con:
        big = update_size_scores(con)
        relevant = con.execute(
            "SELECT COUNT(*) FROM contact_recovery WHERE size_score >= ? AND buyer_fit_score >= ?",
            (BIG_THRESHOLD, BIG_MIN_FIT),
        ).fetchone()[0]
    print(f"Leads with size score >= {BIG_THRESHOLD}: {big}; relevant big buyers: {relevant}")


if __name__ == "__main__":
    main()
