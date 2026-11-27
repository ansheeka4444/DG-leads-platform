def score_lead(lead, crawl_result=None):
    score = 0
    if lead.business_name: score += 15
    if lead.address: score += 20
    if lead.website: score += 15
    if lead.phone: score += 25
    if lead.email: score += 25
    if crawl_result and crawl_result.get("pages_crawled", 0) > 0: score += 5
    score = min(score, 100)
    if score >= 75: confidence = "HIGH"
    elif score >= 45: confidence = "MEDIUM"
    else: confidence = "LOW"
    return score, confidence

import re

# ---------------------------------------------------------------------------
# Buyer-fit model v2 ("hot lead" scoring) for Dhampur Green
# (sugar, jaggery, brown sugar and related sweetener products).
#
# score = category weight              (what the business is, from OSM tags)
#       + bulk / manufacturing signal  (strongest purchase-volume indicator)
#       + product-use signal           (uses or resells sweeteners)
#       + food-service signal
#       + reachability bonus           (phone / email / website)
# HIGH >= 70 ("hot"), MEDIUM >= 35, LOW otherwise.
# ---------------------------------------------------------------------------

HOT_THRESHOLD = 70
MEDIUM_THRESHOLD = 35

CATEGORY_WEIGHTS = {
    # Manufacturers / processors: highest sugar consumption.
    "food_industry": 50, "sugar_industry": 50, "beverages_industry": 50,
    "food_manufacturer": 50, "food_factory": 50, "sugar_mill": 50,
    # Bulk resale.
    "wholesale": 40, "distributor": 40,
    # Heavy sweetener users.
    "confectionery": 35, "pastry": 35, "chocolate": 35, "supermarket": 35,
    "bakery": 30, "caterer": 30, "ice_cream": 30, "dairy": 30,
    "beverages": 30, "deli": 25,
    "food": 25, "spices": 25, "organic": 25, "health_food": 25,
    "department_store": 30, "tea": 20, "coffee": 20, "convenience": 15,
    "general": 15, "variety_store": 10, "greengrocer": 10,
    # HoReCa.
    "hotel": 15, "cafe": 15, "restaurant": 10, "fast_food": 10,
    "food_court": 10, "guest_house": 5, "motel": 5,
}

BULK_KEYWORDS = [
    "wholesale", "wholesaler", "wholesalers", "distributor", "distributors",
    "distribution", "stockist", "stockists", "bulk", "traders", "trader",
    "trading", "suppliers", "supplier", "cash and carry", "hypermarket",
    "food manufacturer", "manufacturer", "manufacturers", "manufacturing",
    "food processing", "food products", "foods", "agro", "industries",
    "sugar", "jaggery", "khandsari", "ingredients", "ingredient",
    "baking supplies", "bakery supplier", "caterers", "catering",
    "confectionery manufacturer", "sweet manufacturer",
]

PRODUCT_KEYWORDS = [
    "bakery", "bakers", "baker", "confectionery", "confectioners",
    "confectioner", "mithai", "mishthan", "misthan", "mishtan", "halwai",
    "sweets", "sweet shop", "sweet house", "namkeen", "biscuit", "biscuits",
    "rusk", "chocolate", "chocolates", "cake", "cakes", "pastry", "pastries",
    "dessert", "desserts", "ice cream", "kulfi", "dairy", "beverages",
    "juice", "tea", "chai", "coffee", "organic", "health food", "gift hamper",
    "hampers", "snack", "snacks", "banquet", "honey",
]

# Retail outlets stock packaged sugar but buy smaller volumes than
# manufacturers / sweet makers, so they get a lighter signal.
RETAIL_KEYWORDS = [
    "supermarket", "super market", "mart", "departmental", "department store",
    "kirana", "provision", "provisions", "grocery", "general store",
]

SERVICE_KEYWORDS = [
    "restaurant", "hotel", "cafe", "café", "dhaba", "canteen", "mess",
    "resort", "food court", "eatery", "kitchen",
]

UNRELATED_KEYWORDS = [
    "automobile", "automobiles", "auto", "autos", "motors", "car dealer",
    "motorcycle", "tyres", "tyre", "spare parts", "electronics", "electricals",
    "electrical", "mobile", "mobiles", "mobile phone", "computer", "computers",
    "hardware", "sanitary", "cement", "steel", "iron", "paints", "plywood",
    "timber", "furniture", "textile", "textiles", "garments", "cloth",
    "clothing", "fashion", "footwear", "jewellers", "jewellery", "jewelry",
    "real estate", "property dealer", "hospital", "clinic", "pharmacy",
    "medical", "medicals", "pharma", "surgical", "dentist", "insurance", "bank",
    "software company", "school", "salon", "stationery", "books", "fertilizer",
    "fertilizers", "pesticides", "seeds",
]


def _pattern(keywords):
    alternatives = sorted((re.escape(k) for k in keywords), key=len, reverse=True)
    return re.compile(r"(?<![a-z])(" + "|".join(alternatives) + r")(?![a-z])")


_BULK_RE = _pattern(BULK_KEYWORDS)
_PRODUCT_RE = _pattern(PRODUCT_KEYWORDS)
_RETAIL_RE = _pattern(RETAIL_KEYWORDS)
_SERVICE_RE = _pattern(SERVICE_KEYWORDS)
_UNRELATED_RE = _pattern(UNRELATED_KEYWORDS)


def _matches(regex, text):
    return list(dict.fromkeys(m.group(1) for m in regex.finditer(text)))


def _signal(matches, first, extra, cap):
    if not matches:
        return 0
    return min(first + extra * (len(matches) - 1), cap)


def qualify_buyer(lead):
    """Estimate buyer relevance ("hotness") for Dhampur Green products."""
    name = (getattr(lead, "business_name", "") or "").lower()
    category = (getattr(lead, "category", "") or "").lower().strip()
    category_key = category.replace(" ", "_")
    notes = (getattr(lead, "notes", "") or "").lower()
    # Category is scored via CATEGORY_WEIGHTS; keywords come from name/notes
    # only, so a tag like "supermarket" is not counted twice.
    text = f"{name} {notes}"
    if category_key not in CATEGORY_WEIGHTS:
        text = f"{text} {category.replace('_', ' ')}"

    bulk = _matches(_BULK_RE, text)
    product = [k for k in _matches(_PRODUCT_RE, text) if k not in bulk]
    retail = _matches(_RETAIL_RE, text)
    service = _matches(_SERVICE_RE, text)
    unrelated = _matches(_UNRELATED_RE, text)

    category_score = CATEGORY_WEIGHTS.get(category_key, 0)
    bulk_score = _signal(bulk, 55, 15, 75)
    product_score = _signal(product, 35, 10, 45)
    # A retail word in the name mostly restates a known retail category.
    retail_score = _signal(retail, 35 if not category_score else 20, 5, 40)
    service_score = 15 if service else 0

    score = category_score + bulk_score + product_score + retail_score + service_score
    reasons = []

    # A non-food word wins over generic trade words ("Bharat Auto Traders");
    # only an explicit food/product word keeps the lead relevant.
    if unrelated and not product:
        score = 0
        reasons.append("Business appears unrelated to target products")
    else:
        if category_score >= 30:
            reasons.append(f"'{category}' is a high-consumption buyer category")
        elif category_score:
            reasons.append(f"'{category}' is a relevant buyer category")
        if bulk:
            reasons.append("Direct B2B/bulk/food-supply relevance")
        if product:
            reasons.append("Uses or sells sweetener-based products")
        if retail:
            reasons.append("Retail outlet stocking packaged products")
        elif service and not bulk:
            reasons.append("Food-service (HoReCa) business")

        reachable = [
            label for label, field_name in (
                ("phone", "phone"), ("email", "email"), ("website", "website"),
            )
            if (getattr(lead, field_name, "") or "").strip()
        ]
        if score > 0 and reachable:
            score += 5 * len(reachable)
            reasons.append("Reachable via " + ", ".join(reachable))

    score = max(0, min(score, 100))

    if not reasons:
        reasons.append("Insufficient business-category information")

    if score >= HOT_THRESHOLD:
        tier = "HIGH"
    elif score >= MEDIUM_THRESHOLD:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    return {
        "buyer_fit_score": score,
        "buyer_fit_tier": tier,
        "matched_keywords": bulk + product + retail + service,
        "reasons": reasons,
    }
