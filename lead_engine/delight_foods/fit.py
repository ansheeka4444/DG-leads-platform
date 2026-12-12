"""
Delight fit: how likely a lead is to buy what Delight Foods sells (regional namkeen, mithai gift
boxes, pickles / podis / thokku, meetha paan & mukhwas, heritage rice). 0-100, with the reason.

Leads copied from the Dhampur Green engine were found for sugar / jaggery, so many of them
(bakeries, ice-cream parlours, sweet shops that make their own mithai) are poor Delight buyers.
Only leads at or above FIT_MIN are shown by default in the Studio and get the email sequence.
"""

import re

from . import store

FIT_MIN = 50

# Delight's own channels and persona-targeted RocketReach searches are fit by definition.
SOURCE_FIT = {"landing_page": 100, "shopify_orders": 100, "social": 95, "whatsapp": 95, "manual": 90,
              "rocketreach": 90}

# category (as stored, lower case) -> (score, why)
CATEGORY_FIT = {
    "supermarket": (85, "Supermarket: stocks regional snacks, pickles and gift boxes"),
    "department_store": (80, "Department store: gift boxes and regional foods"),
    "health_food": (80, "Health-food store: millet snacks, gulkand, heritage rice"),
    "spices": (75, "Spice / provision store: podis, pickles, regional foods"),
    "wholesale": (75, "Wholesaler / distributor: bulk regional snacks"),
    "food": (70, "Food store"),
    "general": (60, "General store: namkeen and pickles"),
    "variety_store": (60, "Variety store: namkeen and gift boxes"),
    "convenience": (55, "Convenience store: impulse namkeen packs"),
    "caterer": (90, "Caterer: mithai boxes, mukhwas counters, return gifts"),
    "hotel": (75, "Hotel: billing-counter mukhwas, buffet pickles, guest gifting"),
    "resort": (75, "Resort: mukhwas, buffet pickles, guest gifting"),
    "restaurant": (60, "Restaurant: billing-counter mukhwas and pickles"),
    "food_court": (40, "Food court"),
    "tea": (55, "Tea shop: chai-time namkeen"),
    "coffee": (40, "Coffee shop"),
    "cafe": (40, "Cafe"),
    "motel": (40, "Motel"),
    "guest_house": (35, "Guest house: small buyer"),
    "fast_food": (25, "Fast food: little use for Delight products"),
    "dairy": (30, "Dairy: makes its own sweets"),
    "bakery": (25, "Bakery: bakes its own products"),
    "pastry": (15, "Pastry shop: bakes its own products"),
    "confectionery": (20, "Sweet shop: makes its own mithai"),
    "ice_cream": (10, "Ice-cream parlour"),
    "pub": (15, "Pub / bar"),
    "distillery": (40, "Company: possible corporate gifting"),
    "beverages": (50, "Company: possible corporate gifting"),
    "food_industry": (50, "Food company"),
    # found by discover.py (Google Maps / OpenStreetMap searches made for Delight personas)
    "corporate_gifting": (90, "Corporate gifting company: hampers and gift boxes"),
    "event_planner": (85, "Wedding / event planner: mithai boxes, mukhwas counters, return gifts"),
    "banquet": (80, "Banquet / event venue: mithai, mukhwas and return gifts"),
    "gift_shop": (75, "Gift shop: gift boxes and hampers"),
}
PERSONA_FALLBACK = {"corporate-gifting": 80, "weddings-events": 80, "retail-partners": 55, "hotels-restaurants": 50}

PLUS = re.compile(r"gourmet|organic|hyper|super ?market|mart\b|bazaa?r|provision|kirana|departmental|dry ?fruits?|"
                  r"namkeen|gift|hamper|wedding|banquet|caterer|catering|events?\b|corporate|resort|palace|"
                  r"grand|premium|regional|heritage|store\b|stores\b|foods\b", re.I)
MINUS = re.compile(r"ice ?cream|gelato|bakery|bakers|cake|patisserie|pastry|donut|pizza|burger|"
                   r"sweets?\b|mithai|halwai|dhaba|\bbar\b|pub\b|brew|liquor|wine|chicken|biryani|momo",
                   re.I)
HR_TITLE = re.compile(r"\bhr\b|human resource|people|admin|engagement|procurement|purchase|facility|office", re.I)


def init():
    store.init()
    with store.connect() as con:
        have = {r[1] for r in con.execute("PRAGMA table_info(leads)")}
        if "delight_fit" not in have:
            con.execute("ALTER TABLE leads ADD COLUMN delight_fit INTEGER")
        if "fit_reason" not in have:
            con.execute("ALTER TABLE leads ADD COLUMN fit_reason TEXT")
        con.execute("CREATE INDEX IF NOT EXISTS ix_leads_fit ON leads(delight_fit)")


def score(lead):
    """(0-100, reason) for one lead."""
    source = lead.get("source") or ""
    if source in SOURCE_FIT:
        return SOURCE_FIT[source], "Delight Foods enquiry / buyer" if SOURCE_FIT[source] >= 95 else \
            "Found for this persona on RocketReach" if source == "rocketreach" else "Added by the team"
    category = (lead.get("category") or "").strip().lower()
    name = lead.get("business_name") or ""
    if category in CATEGORY_FIT:
        value, why = CATEGORY_FIT[category]
    elif HR_TITLE.search(category):
        value, why = 85, "HR / admin / purchase head: corporate gifting buyer"
    else:
        value, why = PERSONA_FALLBACK.get(lead.get("persona") or "", 40), "Business lead"
    plus, minus = PLUS.search(name), MINUS.search(name)
    if minus:
        value -= 25
        why += f" (name suggests '{minus.group(0).lower()}')"
    elif plus:
        value += 15
        why += f" (name mentions '{plus.group(0).lower()}')"
    return max(0, min(100, value)), why


def refresh(missing_only=False):
    """Score every lead (or only unscored ones). Returns how many are Delight-fit."""
    init()
    sql = "SELECT id, source, category, business_name, persona FROM leads"
    if missing_only:
        sql += " WHERE delight_fit IS NULL"
    leads = store.rows(sql)
    if leads:
        with store.connect() as con:
            con.executemany("UPDATE leads SET delight_fit=?, fit_reason=? WHERE id=?",
                            [(*score(lead), lead["id"]) for lead in leads])
    return {"scored": len(leads),
            "fit": store.one("SELECT COUNT(*) n FROM leads WHERE delight_fit >= ?", (FIT_MIN,))["n"],
            "total": store.one("SELECT COUNT(*) n FROM leads")["n"]}
