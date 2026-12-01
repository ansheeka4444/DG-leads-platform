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

import json
import re
from urllib.parse import urlparse

# ---------------------------------------------------------------------------
# Buyer-fit model v3 ("hot lead" scoring) for Dhampur Green
# (sugar, jaggery, brown sugar and related sweetener products).
#
# score = category weight              (what the business is, from OSM tags)
#       + bulk / manufacturing signal  (strongest purchase-volume indicator)
#       + product-use signal           (uses or resells sweeteners)
#       + ingredient-user signal       (puts sugar / jaggery INTO its products)
#       + website-content signal       (products named on its own website)
#       + food-service signal
#       + reachability bonus           (phone / email / website)
# Words are read from the business name, notes, and also the website domain,
# email address and social-media handles ("aabsweets.com" -> sweets).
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
    # Drinks makers (sugar / jaggery for brewing, liqueurs, soft drinks).
    "brewery_industry": 45, "distillery_industry": 45,
    "brewery": 40, "distillery": 40, "winery": 30, "frozen_food": 20,
    # Retail chains / cooperatives that OSM tags as markets.
    "mall": 15, "marketplace": 10, "milk_collection": 20,
}

FOOD_SERVICE_CATEGORIES = {
    "restaurant", "cafe", "fast_food", "food_court", "hotel", "motel", "guest_house", "resort", "caterer",
    "bakery", "pastry", "confectionery", "chocolate", "ice_cream", "dairy", "food_industry",
    "beverages_industry", "food_manufacturer", "food_factory", "brewery", "distillery",
}

# Businesses that put sugar / jaggery / brown sugar INTO what they make -
# the buyers who use Dhampur Green products as an ingredient.
INGREDIENT_CATEGORIES = {
    "food_industry", "beverages_industry", "food_manufacturer", "food_factory",
    "brewery_industry", "distillery_industry", "brewery", "distillery", "winery",
    "bakery", "pastry", "confectionery", "chocolate", "ice_cream", "caterer",
    "dairy", "beverages",
}

# Products made with sugar / jaggery (beyond the core PRODUCT_KEYWORDS).
INGREDIENT_KEYWORDS = [
    "jam", "jams", "jelly", "jellies", "marmalade", "preserves", "sauce", "sauces",
    "ketchup", "pickle", "pickles", "achar", "achaar", "squash", "sharbat",
    "sherbet", "syrup", "syrups", "chikki", "gajak", "rewari", "revdi", "laddu",
    "laddoo", "ladoo", "petha", "murabba", "chyawanprash", "granola", "muesli",
    "energy bar", "protein bar", "cookies", "cookie", "toffee", "toffees",
    "candy", "candies", "lollipop", "gummies", "brewery", "brewing", "brewers",
    "distillery", "kombucha", "soft drinks", "cold drinks", "aerated", "lassi",
    "falooda", "premix", "health drink", "frozen dessert", "yogurt", "yoghurt",
    "milkshake", "milkshakes", "gelato", "waffle", "waffles", "donut", "donuts",
    "doughnut", "brownie", "brownies", "patisserie", "bakehouse", "macarons",
    "cupcake", "cupcakes", "rasgulla", "gulab jamun", "jalebi", "halwa", "barfi",
    "burfi", "peda", "kaju katli", "soan papdi", "mukhwas", "jaggery",
    "khandsari", "brown sugar", "demerara", "icing sugar", "caster sugar",
    "sweet mart", "mithaiwala", "chai",
]

# Core product words that also mean "makes food with sugar" (not just resells).
MAKER_KEYWORDS = {
    "bakery", "bakers", "baker", "confectionery", "confectioners", "confectioner",
    "mithai", "mishthan", "misthan", "mishtan", "halwai", "sweets", "sweet shop",
    "sweet house", "biscuit", "biscuits", "rusk", "chocolate", "chocolates",
    "cake", "cakes", "pastry", "pastries", "dessert", "desserts", "ice cream",
    "kulfi", "beverages", "juice", "caterers", "catering", "food processing",
    "food products", "food manufacturer", "sweet manufacturer",
    "confectionery manufacturer",
}

# Strong words found inside domains / emails / social handles, which have no
# spaces ("aabsweets", "theambrosiabakehouse"); mapped to a scoring keyword.
HANDLE_STEMS = {
    "sweets": "sweets", "mithai": "mithai", "misthan": "misthan",
    "mishthan": "mishthan", "mishtan": "mishtan", "halwai": "halwai",
    "bakery": "bakery", "bakers": "bakers", "bakehouse": "bakehouse",
    "cakes": "cakes", "patisserie": "patisserie", "pastry": "pastry",
    "confection": "confectionery", "chocolat": "chocolate", "icecream": "ice cream",
    "kulfi": "kulfi", "gelato": "gelato", "dairy": "dairy", "juice": "juice",
    "beverage": "beverages", "foods": "foods", "agro": "agro", "jaggery": "jaggery",
    "caterer": "caterers", "catering": "catering", "biscuit": "biscuit",
    "cookies": "cookies", "snacks": "snacks", "namkeen": "namkeen",
    "organic": "organic", "dessert": "dessert", "brewery": "brewery",
    "brewing": "brewing", "distill": "distillery", "chikki": "chikki",
    "pickle": "pickle", "wholesale": "wholesale", "distributor": "distributor",
    # Non-food giveaways ("bansalglass.com") so unrelated shops drop out.
    "plywood": "plywood", "glass": "glass", "hardware": "hardware",
    "motors": "motors", "electronic": "electronics", "electrical": "electricals",
    "mobiles": "mobiles", "pharma": "pharma", "medical": "medical",
    "hospital": "hospital", "clinic": "clinic", "jewel": "jewellers",
    "textile": "textiles", "fashion": "fashion", "realty": "real estate",
    "builders": "builders", "cement": "cement", "furniture": "furniture",
    "tyres": "tyres", "cosmetic": "cosmetics", "salon": "salon",
}

FREE_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "hotmail.com",
    "outlook.com", "live.com", "rediffmail.com", "rediff.com", "icloud.com",
    "aol.com", "protonmail.com", "zoho.com", "ymail.com", "msn.com",
}

# Path segments in social URLs that are not the business handle.
_GENERIC_SEGMENTS = {
    "company", "pages", "page", "people", "in", "profile.php", "channel", "user",
    "c", "groups", "p", "reel", "watch", "share", "sharer", "intent", "home",
    "pg", "showcase", "school", "events", "posts", "photos", "about",
}

# A website that names Dhampur's products may already buy them.
DHAMPUR_RE = re.compile(r"dhampur\s*(?:green|sugar|mills?|gold)", re.I)


BULK_KEYWORDS = [
    "mt", "metric ton", "metric tons", "metric tonnes", "tonnes", "tons", "quintal", "quintals",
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
    "fertilizers", "pesticides", "seeds", "glass", "builders", "construction",
    "linen", "apparel", "apparels", "menswear", "womenswear", "ethnic wear", "sarees", "saree", "shirts",
    "fabrics", "fabric", "handloom", "tailors", "lingerie", "watches", "eyewear", "perfumes", "toys", "gifts and toys",
    "cosmetics", "beauty parlour", "boutique", "travels", "tours and travels",
    "academy", "coaching", "opticals", "optical", "gym", "fitness", "petrol pump",
    "pharmacy", "chemist", "chemists", "printers", "printing press", "courier",
]


# Always excluded, even with a food word in the name: liquor retail outlets
# (OSM tags them shop=beverages) sell sealed bottles and buy no sugar.
NON_BUYER_KEYWORDS = [
    "beverages corporation", "bevco", "liquor", "liquors", "wine shop", "wine shops",
    "wines", "english wine", "beer shop", "beer parlour", "toddy shop", "consumerfed",
    "cyber cafe", "cyber", "cybercafe", "internet cafe", "xerox", "ration shop", "fair price shop",
    "foreign liquor", "imfl", "country liquor", "theka",
]


def _pattern(keywords):
    alternatives = sorted((re.escape(k) for k in keywords), key=len, reverse=True)
    return re.compile(r"(?<![a-z])(" + "|".join(alternatives) + r")(?![a-z])")


_BULK_RE = _pattern(BULK_KEYWORDS)
_PRODUCT_RE = _pattern(PRODUCT_KEYWORDS)
_RETAIL_RE = _pattern(RETAIL_KEYWORDS)
_SERVICE_RE = _pattern(SERVICE_KEYWORDS)
_UNRELATED_RE = _pattern(UNRELATED_KEYWORDS)
_NON_BUYER_RE = _pattern(NON_BUYER_KEYWORDS)


def _matches(regex, text):
    return list(dict.fromkeys(m.group(1) for m in regex.finditer(text)))


def _signal(matches, first, extra, cap):
    if not matches:
        return 0
    return min(first + extra * (len(matches) - 1), cap)


_INGREDIENT_RE = _pattern(INGREDIENT_KEYWORDS)
_WEB_TERMS_RE = _pattern(sorted((set(INGREDIENT_KEYWORDS) | MAKER_KEYWORDS | {"sugar"}) - {"cookie", "cookies"}))


def as_list(value):
    """A JSON-array column, a list, or nothing -> list of strings."""
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value]
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
        except ValueError:
            return []
        return [str(v) for v in parsed] if isinstance(parsed, list) else []
    return []


def _handle_text(lead):
    """Domain, email and social-handle text, lower-cased, without spaces."""
    parts = []
    website = (getattr(lead, "website", "") or "").strip().lower()
    if website:
        host = urlparse(website if "//" in website else f"//{website}").netloc
        host = host.split(":")[0].removeprefix("www.")
        if host:
            parts.append(host)
    email = (getattr(lead, "email", "") or "").strip().lower()
    if "@" in email:
        local, domain = email.rsplit("@", 1)
        parts.append(local)
        if domain not in FREE_MAIL_DOMAINS:
            parts.append(domain)
    for link in as_list(getattr(lead, "social_links", None)):
        parsed = urlparse(link.lower())
        if "wa.me" in parsed.netloc or "whatsapp" in parsed.netloc:
            continue
        segments = [s for s in parsed.path.split("/") if s and s not in _GENERIC_SEGMENTS]
        if segments:
            parts.append(segments[0].lstrip("@"))
    return " ".join(parts)


def _handle_keywords(lead):
    text = _handle_text(lead)
    if not text:
        return []
    return list(dict.fromkeys(word for stem, word in HANDLE_STEMS.items() if stem in text))


def find_web_signals(text, limit=15):
    """Sugar-based products (and Dhampur mentions) named in website text."""
    lowered = (text or "").lower()
    found = []
    if DHAMPUR_RE.search(lowered):
        found.append("dhampur")
    found.extend(_matches(_WEB_TERMS_RE, lowered))
    return list(dict.fromkeys(found))[:limit]


def qualify_buyer(lead):
    """Estimate buyer relevance ("hotness") for Dhampur Green products."""
    name = (getattr(lead, "business_name", "") or "").lower()
    category = (getattr(lead, "category", "") or "").lower().strip()
    category_key = category.replace(" ", "_")
    notes = (getattr(lead, "notes", "") or "").lower()
    handle_words = _handle_keywords(lead)
    # Category is scored via CATEGORY_WEIGHTS; keywords come from name/notes
    # and brand handles only, so a tag like "supermarket" is not counted twice.
    notes = re.sub(r"\b(mobile|cell|phone)\s*(number|no\.?|num)\b", " ", notes)
    text = f"{name} {notes} {' '.join(handle_words)}"
    if category_key not in CATEGORY_WEIGHTS:
        text = f"{text} {category.replace('_', ' ')}"

    bulk = _matches(_BULK_RE, text)
    product = [k for k in _matches(_PRODUCT_RE, text) if k not in bulk]
    ingredient = [k for k in _matches(_INGREDIENT_RE, text) if k not in bulk and k not in product]
    retail = _matches(_RETAIL_RE, text)
    service = _matches(_SERVICE_RE, text)
    unrelated = _matches(_UNRELATED_RE, text)
    non_buyer = _matches(_NON_BUYER_RE, text)

    web = as_list(getattr(lead, "web_signals", None))
    mentions_dhampur = "dhampur" in web
    web_terms = [w for w in web if w != "dhampur"]

    ingredient_user = bool(
        mentions_dhampur
        or category_key in INGREDIENT_CATEGORIES
        or ingredient
        or any(k in MAKER_KEYWORDS for k in bulk + product)
        or len(web_terms) >= 3
    )

    category_score = CATEGORY_WEIGHTS.get(category_key, 0)
    bulk_score = _signal(bulk, 55, 15, 75)
    product_score = _signal(product, 35, 10, 45)
    ingredient_score = _signal(ingredient, 35 if not product else 10, 5, 45)
    # A retail word in the name mostly restates a known retail category.
    retail_score = _signal(retail, 35 if not category_score else 20, 5, 40)
    service_score = 15 if service else 0
    web_score = _signal(web_terms, 15, 5, 25) + (30 if mentions_dhampur else 0)
    # Only when it tells us more than the category already does (a "restaurant"
    # that is really a sweet shop, a cafe that is a bakehouse, ...).
    ingredient_bonus = 10 if ingredient_user and category_key not in INGREDIENT_CATEGORIES else 0

    score = (
        category_score + bulk_score + product_score + ingredient_score
        + retail_score + service_score + web_score + ingredient_bonus
    )
    reasons = []

    # A non-food word wins over generic trade words ("Bharat Auto Traders");
    # only an explicit food/product word keeps the lead relevant.
    sweetener_demand = any(k in ("sugar", "jaggery", "khandsari") for k in bulk)
    # "The Eden Park Boutique Hotel", "Iron Hill" (restaurant): the category already
    # says food business, so a stray word in the name does not make it non-food.
    food_category = category_key in FOOD_SERVICE_CATEGORIES
    if non_buyer or (unrelated and not product and not ingredient and not mentions_dhampur
                     and not sweetener_demand and not food_category):
        score = 0
        ingredient_user = False
        reasons.append("Business appears unrelated to target products")
    else:
        if mentions_dhampur:
            reasons.append("Website mentions Dhampur products - may already use them")
        if category_score >= 30:
            reasons.append(f"'{category}' is a high-consumption buyer category")
        elif category_score:
            reasons.append(f"'{category}' is a relevant buyer category")
        if bulk:
            reasons.append("Direct B2B/bulk/food-supply relevance")
        if product:
            reasons.append("Uses or sells sweetener-based products")
        if ingredient_user:
            reasons.append("Uses sugar / jaggery as an ingredient in its products")
        if handle_words:
            reasons.append("Brand website / social handle mentions: " + ", ".join(handle_words[:4]))
        if web_terms:
            reasons.append("Own website mentions: " + ", ".join(web_terms[:5]))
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

    keywords = bulk + product + ingredient + retail + service
    if mentions_dhampur:
        keywords = ["dhampur"] + keywords
    return {
        "buyer_fit_score": score,
        "buyer_fit_tier": tier,
        "matched_keywords": list(dict.fromkeys(keywords)),
        "reasons": reasons,
        "ingredient_user": ingredient_user,
    }
