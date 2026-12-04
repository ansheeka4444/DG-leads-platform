"""
Business-type audiences used to tailor outreach (one message template each).

A lead's audience comes from its OSM category; generic categories (retail
stores, plain "food" shops, inbound enquiries, unknown) are refined from
words in the business name, e.g. "Raju Traders" -> wholesale,
"Agarwal Sweets" -> confectioners.
"""

import re
from functools import lru_cache


AUDIENCES = {
    "chefs_horeca": {
        "label": "Chefs, Restaurants & Hotels",
        "short": "Chefs & HoReCa",
        "categories": {
            "restaurant", "cafe", "fast_food", "food_court", "hotel", "motel",
            "guest_house", "bar", "pub", "hostel", "resort", "biergarten",
        },
        "keywords": ["restaurant", "restaurants", "hotel", "hotels", "cafe", "café", "dhaba", "kitchen", "resort", "eatery", "bistro"],
    },
    "bakery": {
        "label": "Bakeries & Pastry Shops",
        "short": "Bakery",
        "categories": {"bakery", "pastry"},
        "keywords": ["bakery", "bakers", "baker", "bakes", "cake", "cakes", "patisserie", "pastry", "pastries"],
    },
    "confectioners": {
        "label": "Sweet Shops & Confectioners",
        "short": "Sweets & Confectionery",
        "categories": {"confectionery", "chocolate"},
        "keywords": [
            "sweets", "sweet", "mithai", "mishthan", "misthan", "mishtan", "halwai",
            "confectionery", "confectioners", "confectioner", "chocolate", "chocolates",
            "chikki", "gajak", "petha", "rewari", "revdi", "laddu", "laddoo", "toffee",
            "toffees", "candy", "candies",
        ],
    },
    "caterers": {
        "label": "Caterers & Banquets",
        "short": "Caterers",
        "categories": {"caterer"},
        "keywords": ["caterers", "caterer", "catering", "banquet", "banquets"],
    },
    "dairy_beverages": {
        "label": "Dairy, Ice-cream & Beverages",
        "short": "Dairy & Beverages",
        "categories": {"dairy", "ice_cream", "beverages", "tea", "coffee"},
        "keywords": [
            "dairy", "ice cream", "icecream", "kulfi", "juice", "juices", "beverages", "milk", "shakes",
            "lassi", "milkshake", "milkshakes", "gelato", "sharbat", "soft drinks", "cold drinks",
        ],
    },
    "manufacturers": {
        "label": "Food Manufacturers & Processors",
        "short": "Manufacturers",
        "categories": {
            "food_industry", "sugar_industry", "beverages_industry",
            "food_manufacturer", "food_factory", "sugar_mill",
            "brewery", "distillery", "winery",
        },
        "keywords": [
            "industries", "manufacturer", "manufacturers", "manufacturing", "processing", "food products",
            "foods", "agro", "jam", "jams", "jelly", "pickle", "pickles", "achar", "sauce", "sauces",
            "ketchup", "squash", "syrup", "syrups", "brewery", "brewing", "distillery", "chyawanprash",
            "granola", "muesli",
        ],
    },
    "wholesale": {
        "label": "Wholesalers & Distributors",
        "short": "Wholesale",
        "categories": {"wholesale", "distributor"},
        "keywords": [
            "wholesale", "wholesaler", "wholesalers", "distributor", "distributors",
            "traders", "trader", "trading", "stockist", "stockists", "suppliers", "supplier",
        ],
    },
    "retail": {
        "label": "Supermarkets & Retail Stores",
        "short": "Retail",
        "categories": {
            "supermarket", "convenience", "general", "department_store", "variety_store",
            "food", "deli", "spices", "organic", "health_food", "greengrocer", "kiosk", "mall",
            "frozen_food",
        },
        "keywords": [],
    },
    "other": {
        "label": "Other businesses",
        "short": "Other",
        "categories": set(),
        "keywords": [],
    },
}

DEFAULT_AUDIENCE = "other"

# Name keywords may refine these generic audiences, checked in this order.
_REFINABLE = {"retail", "other"}
_KEYWORD_ORDER = ("confectioners", "bakery", "caterers", "dairy_beverages", "manufacturers", "wholesale", "chefs_horeca")

_CATEGORY_TO_AUDIENCE = {
    category: key for key, meta in AUDIENCES.items() for category in meta["categories"]
}


def _pattern(words):
    alternatives = sorted((re.escape(w) for w in words), key=len, reverse=True)
    return re.compile(r"(?<![a-z])(" + "|".join(alternatives) + r")(?![a-z])")


_KEYWORD_RE = {key: _pattern(AUDIENCES[key]["keywords"]) for key in _KEYWORD_ORDER}


@lru_cache(maxsize=131072)
def classify_audience(category, business_name=""):
    """Return the audience key for a lead."""
    cat = str(category or "").strip().lower().replace(" ", "_")
    audience = _CATEGORY_TO_AUDIENCE.get(cat)
    if audience is None and cat.endswith("_industry"):
        audience = "manufacturers"
    audience = audience or DEFAULT_AUDIENCE

    if audience in _REFINABLE:
        name = str(business_name or "").lower()
        for key in _KEYWORD_ORDER:
            if _KEYWORD_RE[key].search(name):
                return key
    return audience


def audience_label(key, short=False):
    if key not in AUDIENCES:  # a persona template key (lead_engine/personas.py)
        from .personas import PERSONAS

        if key in PERSONAS:
            return PERSONAS[key]["label"]
    meta = AUDIENCES.get(key) or AUDIENCES[DEFAULT_AUDIENCE]
    return meta["short" if short else "label"]


def audience_list():
    return [
        {"key": key, "label": meta["label"], "short": meta["short"]}
        for key, meta in AUDIENCES.items()
    ]
