"""
Delight Foods buyer personas.

Seven shopper (B2C) personas pull traffic to delightfoods.com through social
posts and landing pages; four business (B2B) personas are the leads the team
follows up (corporate gifting, weddings and events, hotels and restaurants,
retail partners).

Each persona decides: the landing page (/delight/p/<slug>), the products shown
(`match` against product title / tags / type), the social captions and
hashtags, and for B2B the email / WhatsApp pitch.

Copy rules (FSSAI Advertising and Claims Regulations 2018, same as the Dhampur
kit): no health, immunity, digestion, weight or "probiotic" claims, never
"healthy" / "guilt-free" / "superfood"; "sugar-free" only as a product's own
name; nothing against other brands.
"""

import re

from . import catalog

SIGN_OFF = """Warm regards,
Team Delight Foods
Traditions on your plate · delightfoods.com
Call / WhatsApp {phone} · {email}"""

PERSONAS = {
    # ------------------------------------------------------------------ B2C
    "ghar-ka-swaad": {
        "type": "b2c", "label": "Homesick Foodie", "color": "#C2185B",
        "who": "22-40, living away from their home town (Bengaluru, Pune, Gurugram, Hyderabad, Mumbai)",
        "headline": "Ghar ka swaad, delivered.",
        "sub": "Agra petha, Bikaneri bhujia, Kerala banana chips, Rajasthani achaar: the taste of your home town, sent fresh across India.",
        "why": ["Regional specialities from the towns they are famous in", "Packed fresh after you order",
                "Pan-India delivery with cash on delivery"],
        "match": r"petha|bikaneri|bhujia|nendran|sarkara|gongura|avakaya|aavakaya|ker.?sangri|gunda|mathura|peda|"
                 r"kalakand|cuttack|kodubale|bhakarwadi|bakarwadi|sajappa|karigad|athana|ambiya|kair|lehsun|murabba|sandige|"
                 r"curd chillies|kabuli chana|makai papdi|angoori",
        "seo_title": "Regional Indian sweets & snacks online | Agra petha, Bikaneri bhujia, Kerala chips",
        "keywords": ["agra petha online", "bikaneri bhujia online", "kerala banana chips online", "rajasthani pickle online",
                     "regional sweets delivery india"],
        "hashtags": ["#GharKaSwaad", "#AgraPetha", "#BikaneriBhujia", "#KeralaChips", "#DesiSnacks", "#IndianFood"],
        "angles": [
            "Miss {region_food}? {product} from Delight Foods, delivered anywhere in India.",
            "Moved cities, not tastebuds. {product}, packed fresh after you order.",
            "Tag someone who brings {product} back every time they go home.",
        ],
        "channels": ["instagram", "facebook", "pinterest", "youtube"],
    },
    "south-indian-kitchen": {
        "type": "b2c", "label": "Podi & Thokku Lover", "color": "#B45309",
        "who": "South Indian home cooks and anyone who loves idli-dosa with the right podi",
        "headline": "Mylapore-style podis and thokkus, ready for your dosa.",
        "sub": "Mylapore Iyer's thokkus, idli podi, sambar and rasam podi, pulikachal and puliyogare: the South Indian pantry, done the traditional way.",
        "why": ["Traditional recipes from Mylapore and Adyar kitchens", "Made with gingelly oil, no artificial colours",
                "Serve with idli, dosa, curd rice or hot rice and ghee"],
        "match": r"thokku|podi|sambar|rasam|pulikachal|puliyogare|bisi.?bele|vangi|tomato rice|mylapore|iyengar|gojju|kozhambu",
        "seo_title": "Buy thokku, idli podi & sambar podi online | Mylapore Iyer's | Delight Foods",
        "keywords": ["thokku online", "idli podi online", "mylapore iyer thokku", "sambar powder online",
                     "pulikachal mix online"],
        "hashtags": ["#Thokku", "#IdliPodi", "#SouthIndianFood", "#Mylapore", "#DosaLove", "#CurdRice"],
        "angles": [
            "Hot rice, a spoon of ghee and {product}. Sunday lunch sorted.",
            "Your idli deserves {product}. Mylapore-style, delivered across India.",
            "Which do you reach for first: podi or thokku? {product} is our pick today.",
        ],
        "channels": ["instagram", "facebook", "youtube", "pinterest"],
    },
    "festive-gifting": {
        "type": "b2c", "label": "Festive Gifter", "color": "#9D174D",
        "who": "Families buying mithai and gift boxes for Diwali, Rakhi, weddings, Christmas and New Year",
        "headline": "Mithai worth gifting, delivered fresh.",
        "sub": "Kaju katli, sohan halwa, laddus, Mathura peda and Agra petha combos for every festival and family visit.",
        "why": ["Combos ready to gift", "Sent fresh to order, delivered across India",
                "Bulk and corporate orders handled by our team"],
        "match": r"kaju|katli|sohan|soan|laddu|ladoo|laddoo|peda|barfi|burfi|gujiya|patisa|combo|gift|plum cake|mithai|"
                 r"sev badam|petha|angoori|chikki",
        "exclude": r"cookie|rusk",
        "seo_title": "Order mithai & sweet gift boxes online | Kaju katli, laddus, petha | Delight Foods",
        "keywords": ["kaju katli online", "mithai gift box online", "diwali sweets online", "sweets delivery india",
                     "christmas plum cake online"],
        "hashtags": ["#Mithai", "#FestiveGifting", "#KajuKatli", "#SweetsOnline", "#IndianSweets", "#GiftHamper"],
        "angles": [
            "{occasion} plans? {product}: the box everyone opens first.",
            "Visiting family this {occasion}? Don't go empty-handed. {product}, delivered fresh.",
            "Sweet way to say thank you this {occasion}: {product}.",
        ],
        "channels": ["instagram", "facebook", "pinterest", "youtube"],
    },
    "chai-time": {
        "type": "b2c", "label": "Chai-time Snacker", "color": "#92400E",
        "who": "Everyone whose evening chai needs something crunchy on the side",
        "headline": "Chai's best friends are here.",
        "sub": "Bhujia, mathri, murukku, bhakarwadi, rusks and biscuits: the crunch your 5 pm chai has been waiting for.",
        "why": ["Namkeen and bakes from India's snack towns", "Family packs and combos",
                "Free delivery above ₹499"],
        "match": r"bhujia|mathri|mathhi|matthi|murukku|muruku|chakli|bhakarwadi|bakarwadi|rusk|biscuit|nankhatai|"
                 r"namak para|masala para|nut mix|sev|mixture|chiwda|kodubale|banana chips|chai",
        "seo_title": "Tea-time snacks online | Bhujia, mathri, murukku, rusk | Delight Foods",
        "keywords": ["namkeen online", "tea time snacks online", "mathri online", "butter murukku online", "rusk online"],
        "hashtags": ["#ChaiTime", "#Namkeen", "#ChaiAndSnacks", "#EveningSnacks", "#DesiSnacks", "#TeaTime"],
        "angles": [
            "5 pm. Chai's ready. Where's the {product}?",
            "Chai + {product} = the only meeting you won't skip.",
            "Rate this pairing out of 10: masala chai and {product}.",
        ],
        "channels": ["instagram", "facebook", "youtube", "pinterest"],
    },
    "mindful-snacker": {
        "type": "b2c", "label": "Mindful Snacker", "color": "#15803D",
        "who": "25-45, reads labels, likes baked, roasted and millet snacks and the sugar-free sweets range",
        "headline": "Baked, roasted, millet-made. Still desi.",
        "sub": "Beetroot and broccoli chips, ragi and jowar bakes, roasted chiwda, jaggery cookies, kimchi and the sugar-free sweets range.",
        "why": ["Baked and roasted options", "Made with millets, vegetables and jaggery",
                "Sugar-free sweets range for every occasion"],
        "match": r"beetroot|broccoli|oats|palak|millet|ragi|nachni|nachini|jowar|roasted|baked|makhana|kimchi|sauerkraut|"
                 r"sugar.?free|jaggery|gur |gur$|khajoor|anjeer|soya|chikki|makai",
        "exclude": r"gujiya|ghee|paan|mukhwas|petha|saunf",
        "seo_title": "Baked & millet snacks, sugar-free sweets online | Delight Foods",
        "keywords": ["millet snacks online", "sugar free sweets online", "baked snacks online", "ragi rusk online",
                     "beetroot chips online"],
        "hashtags": ["#MilletSnacks", "#BakedNotFried", "#SugarFreeSweets", "#Ragi", "#Jaggery", "#SnackSmart"],
        "angles": [
            "Read the label, love the taste. {product}.",
            "Desk snack upgrade: {product}. Crunchy, desi, made with real ingredients.",
            "Swap your usual packet for {product} this week. Tell us how it went.",
        ],
        "channels": ["instagram", "facebook", "pinterest", "youtube"],
    },
    "after-meal": {
        "type": "b2c", "label": "Mukhwas Fan", "color": "#7E22CE",
        "who": "Families who end every meal with saunf, paan or mukhwas",
        "headline": "Khaane ke baad, kuch meetha?",
        "sub": "Calcutta and Banarasi meetha paan, gur saunf, gulkand, Kashmiri and Gujarati mukhwas, aam papad and hing tikiya.",
        "why": ["10+ kinds of paan and mukhwas", "Combos to try them all",
                "Pocket packs and family jars"],
        "match": r"paan|mukhwas|saunf|gulkand|aam papad|imli|hing tikiya|anardana|ram laddo|mouth fresh|churan",
        "exclude": r"rusk|cookie",
        "seo_title": "Mukhwas & meetha paan online | Gur saunf, gulkand | Delight Foods",
        "keywords": ["mukhwas online", "meetha paan online", "gur saunf online", "gulkand online", "mouth freshener online"],
        "hashtags": ["#Mukhwas", "#MeethaPaan", "#AfterMeal", "#GurSaunf", "#Gulkand", "#DesiMouthFreshener"],
        "angles": [
            "Khaane ke baad: {product}. Team Calcutta paan or team gur saunf?",
            "Dinner isn't over until the {product} comes out.",
            "Restaurant-style {product}, now on your dining table.",
        ],
        "channels": ["instagram", "facebook", "pinterest", "youtube"],
    },
    "heritage-pantry": {
        "type": "b2c", "label": "Heritage Grain Cook", "color": "#0F766E",
        "who": "Home cooks exploring India's forgotten rice, millets and regional masalas",
        "headline": "Forgotten Indian rice, back in your kitchen.",
        "sub": "Gobindobhog, Joha, Black, Matta and Jeerakasala rice, millet khichdi mixes, panch phoran and modak peeth.",
        "why": ["Heritage rice from Bengal, Assam, Manipur and Kerala", "Aged and aromatic varieties",
                "Regional masalas to cook them the traditional way"],
        "match": r"\brice\b|gobindobhog|joha|matta|jeerakasala|khichdi|pongal|panch phoran|modak|palm candy|pink salt",
        "exclude": r"rice mix|biscuit|kodubale|sweet",
        "seo_title": "Buy Gobindobhog, Joha, Black & Matta rice online | Delight Foods",
        "keywords": ["gobindobhog rice online", "joha rice online", "black rice online", "matta rice online",
                     "jeerakasala rice online"],
        "hashtags": ["#HeritageRice", "#Gobindobhog", "#JohaRice", "#BlackRice", "#IndianKitchen", "#RegionalFood"],
        "angles": [
            "Do you know where {product} comes from? Swipe to find out, then cook it tonight.",
            "One pot of {product} and the whole house smells like a festival.",
            "Biryani, khichdi or payesh: what would you make with {product}?",
        ],
        "channels": ["instagram", "facebook", "pinterest", "youtube"],
    },
    # ------------------------------------------------------------------ B2B
    "corporate-gifting": {
        "type": "b2b", "label": "Corporate Gifting", "color": "#1D4ED8",
        "who": "HR, admin and founders buying Diwali, New Year and client gifts; office pantry managers",
        "headline": "Corporate gifts your team will actually open.",
        "sub": "Mithai boxes, paan and mukhwas hampers and regional snack combos, packed per person and delivered across India.",
        "why": ["Hampers from ₹500 to ₹2,500 per person", "One order, delivered to every office or home address",
                "Invoice for your company, bulk pricing from 25 boxes"],
        "match": r"combo|kaju|katli|paan|sohan|gift|laddu|ladoo|nut mix|peda",
        "exclude": r"cookie|rusk|thokku|podi|masala\b",
        "seo_title": "Corporate Diwali gifts & mithai hampers | Bulk orders | Delight Foods",
        "keywords": ["corporate diwali gifts", "corporate gift hampers india", "bulk mithai order", "employee gifts food",
                     "client gift hamper"],
        "hashtags": ["#CorporateGifting", "#EmployeeGifts", "#DiwaliGifts", "#ClientGifts", "#GiftHampers"],
        "angles": [
            "Planning {occasion} gifts for your team? Mithai and mukhwas hampers, delivered to every desk.",
            "Client gifting that gets a thank-you note: {product} hampers from Delight Foods.",
        ],
        "channels": ["linkedin", "facebook", "instagram"],
        "reach": ["company", "office", "coworking", "it", "corporate"],
        "email_subject": "Gift hampers for {business_name} this season | Delight Foods",
        "email_hook": "Teams across India send our mithai, paan and regional snack hampers to employees and clients. We pack "
                      "per person and deliver to each office or home address, so your admin team does nothing.",
        "offer": ["Hampers from ₹500 to ₹2,500 per person, with your logo card",
                  "Bulk pricing from 25 boxes and a GST invoice",
                  "A free tasting box before you decide"],
        "whatsapp": "Namaste {greeting_name}! Delight Foods here. We make mithai, paan and snack hampers for corporate gifting, "
                    "delivered to every employee or client address across India, from ₹500 per box. May we send our hamper list "
                    "and a tasting box to {business_name}?",
    },
    "weddings-events": {
        "type": "b2b", "label": "Weddings & Events", "color": "#BE123C",
        "who": "Wedding planners, caterers, banquet halls and event managers",
        "headline": "Mithai boxes, mukhwas counters and return gifts for every celebration.",
        "sub": "Mithai and petha boxes, paan and mukhwas counters, regional snack favours: bulk orders for weddings and events.",
        "why": ["Bulk mithai and return-gift boxes", "Paan and mukhwas counter packs",
                "Delivery on the date, across India"],
        "match": r"kaju|katli|laddu|ladoo|petha|peda|paan|mukhwas|saunf|barfi|burfi|combo|soan",
        "exclude": r"cookie|rusk|thokku|podi|masala\b|chips",
        "seo_title": "Wedding mithai boxes & return gifts in bulk | Delight Foods",
        "keywords": ["wedding mithai box bulk", "return gifts for wedding", "mukhwas for wedding", "bulk sweets order",
                     "shagun mithai box"],
        "hashtags": ["#WeddingGifts", "#ShaadiSeason", "#ReturnGifts", "#WeddingPlanner", "#MithaiBox"],
        "angles": [
            "Shaadi season sorted: mithai boxes and mukhwas counters in bulk from Delight Foods.",
            "Planners, caterers: {product} for your next event, delivered on the date.",
        ],
        "channels": ["instagram", "facebook", "linkedin", "pinterest"],
        "reach": ["caterer", "banquet", "event", "wedding", "marriage"],
        "email_subject": "Mithai boxes and mukhwas counters for {business_name}'s weddings | Delight Foods",
        "email_hook": "For weddings and events we supply mithai and petha boxes, paan and mukhwas counter packs and "
                      "regional snack return gifts in bulk, delivered on the event date.",
        "offer": ["Bulk mithai and return-gift boxes with trade pricing",
                  "Paan and mukhwas counter packs (Calcutta, Banarasi, gur saunf)",
                  "A tasting box for your next client meeting"],
        "whatsapp": "Namaste {greeting_name}! Delight Foods here. For weddings and events we supply mithai boxes, paan and "
                    "mukhwas counter packs and return gifts in bulk, delivered on the date. May we send our trade list to "
                    "{business_name}?",
    },
    "hotels-restaurants": {
        "type": "b2b", "label": "Hotels & Restaurants", "color": "#B91C1C",
        "who": "Restaurants, cafes, hotels and guest houses (billing-counter mukhwas, welcome mithai, buffet pickles)",
        "headline": "The last taste your guests remember.",
        "sub": "Mukhwas and meetha paan for the billing counter, welcome mithai for rooms, thokkus and regional pickles for the buffet.",
        "why": ["Counter jars and bulk refill packs", "Regional pickles and thokkus by the kilo",
                "Trade pricing and regular supply"],
        "match": r"mukhwas|paan|saunf|thokku|pickle|achaar|achar|gongura|avakaya|podi|petha|rice",
        "exclude": r"rusk|cookie|combo|\+",
        "seo_title": "Mukhwas, pickles & mithai for hotels and restaurants | Trade supply | Delight Foods",
        "keywords": ["mukhwas for restaurants bulk", "restaurant mouth freshener supplier", "bulk pickle supplier",
                     "hotel welcome sweets"],
        "hashtags": ["#HoReCa", "#RestaurantSupplies", "#Mukhwas", "#HotelAmenities"],
        "angles": [
            "Restaurants: the mukhwas at your billing counter is the last thing guests taste. Make it {product}.",
        ],
        "channels": ["linkedin", "facebook"],
        "reach": ["restaurant", "cafe", "fast_food", "food_court", "hotel", "guest_house", "motel", "resort", "pub",
                  "coffee", "tea"],
        "email_subject": "Billing-counter mukhwas and buffet pickles for {business_name} | Delight Foods",
        "email_hook": "The mukhwas at the billing counter is the last thing a guest tastes. We supply Calcutta and "
                      "Banarasi meetha paan, gur saunf and mukhwas in counter jars and refill packs, plus thokkus and "
                      "regional pickles by the kilo for buffets.",
        "offer": ["Mukhwas and meetha paan in counter jars and 800 g refill packs",
                  "Thokkus, podis and regional pickles in bulk packs",
                  "Trade pricing and a free sample set"],
        "whatsapp": "Namaste {greeting_name}! Delight Foods here. We supply mukhwas and meetha paan for billing counters "
                    "and regional pickles and thokkus for buffets, with trade pricing. May we send a free sample set to "
                    "{business_name}?",
    },
    "retail-partners": {
        "type": "b2b", "label": "Retail Partners", "color": "#4338CA",
        "who": "Supermarkets, gourmet and organic stores, kiranas and sweet shops in cities with migrant shoppers",
        "headline": "Regional favourites your shoppers ask for by name.",
        "sub": "Stock Bikaneri bhujia, Agra petha, Mylapore thokkus, Kerala chips and mukhwas: fast-moving regional SKUs with trade margins.",
        "why": ["Regional bestsellers with steady repeat buying", "Trade margins and mixed-case orders",
                "Shelf strips and tasting support"],
        "match": r"bhujia|petha|thokku|podi|banana chips|mukhwas|paan|murukku|rusk|pickle|chips",
        "exclude": r"combo|\+",
        "seo_title": "Stock Delight Foods | Regional snacks, sweets & pickles for retailers",
        "keywords": ["regional snacks distributor", "namkeen wholesale supplier", "thokku wholesale", "mukhwas wholesale"],
        "hashtags": ["#RetailPartners", "#Distributors", "#FMCG", "#Kirana"],
        "angles": [
            "Retailers: your shoppers from Kerala, Tamil Nadu and Rajasthan are looking for {product}. Stock it with us.",
        ],
        "channels": ["linkedin", "facebook"],
        "reach": ["supermarket", "convenience", "department_store", "variety_store", "wholesale", "health_food",
                  "spices", "confectionery", "general", "food", "dairy", "bakery", "pastry"],
        "email_subject": "Regional bestsellers for {business_name}'s shelves | Delight Foods",
        "email_hook": "Shoppers who have moved cities look for the snacks and pickles from home: Bikaneri bhujia, Agra "
                      "petha, Mylapore thokkus, Kerala banana chips, mukhwas. We supply them in mixed cases with trade margins.",
        "offer": ["Mixed-case orders across 150+ regional SKUs",
                  "Trade margins and a shelf strip for the range",
                  "A free sample set for your buying team"],
        "whatsapp": "Namaste {greeting_name}! Delight Foods here. We supply regional bestsellers (Bikaneri bhujia, Agra petha, "
                    "Mylapore thokkus, Kerala chips, mukhwas) to stores in mixed cases with trade margins. May we send our "
                    "trade list to {business_name}?",
    },
}

for _slug, _p in PERSONAS.items():
    _p["slug"] = _slug
    _p["_rx"] = re.compile(_p["match"], re.I)
    _p["_ex"] = re.compile(_p["exclude"], re.I) if _p.get("exclude") else None

B2C = [k for k, v in PERSONAS.items() if v["type"] == "b2c"]
B2B = [k for k, v in PERSONAS.items() if v["type"] == "b2b"]

REGION_FOOD = {"petha": "Agra", "bhujia": "Bikaner", "nendran": "Kerala", "banana": "Kerala", "thokku": "Chennai",
               "gongura": "Andhra", "avakaya": "Andhra", "peda": "Mathura", "kalakand": "Alwar", "kodubale": "Karnataka",
               "murukku": "Karnataka", "bhakarwadi": "Pune", "cuttack": "Odisha", "gobindobhog": "Bengal", "joha": "Assam"}


def get(slug):
    return PERSONAS.get(slug)


def public(slug):
    """The persona without internals (regex), for the API."""
    p = PERSONAS[slug]
    return {k: v for k, v in p.items() if not k.startswith("_")}


def _haystack(product):
    return " ".join([product["title"], product["raw_title"], product["handle"].replace("-", " "),
                     product["type"], " ".join(product["tags"])])


def _fits(persona, product):
    """Matches the persona's words, and its title has none of the persona's excluded words."""
    if not persona["_rx"].search(_haystack(product)):
        return False
    return not (persona["_ex"] and persona["_ex"].search(product["title"]))


def products_for(slug, limit=12, only_available=True):
    """Products that fit the persona, bestsellers and in-stock first."""
    items = [p for p in catalog.products(only_available) if _fits(PERSONAS[slug], p)]
    items.sort(key=lambda p: (not p["available"], not p["bestseller"], not p["image"], -len(p["images"])))
    return items[:limit]


def personas_for_product(product):
    return [slug for slug, p in PERSONAS.items() if _fits(p, product)]


def b2b_persona_for(category, business_name=""):
    """File a business lead (Dhampur engine category / form) under a B2B persona."""
    cat = (category or "").lower()
    name = (business_name or "").lower()
    if re.search(r"caterer|banquet|wedding|marriage|event", f"{cat} {name}"):
        return "weddings-events"
    for slug in ("hotels-restaurants", "retail-partners", "corporate-gifting"):
        if cat in PERSONAS[slug]["reach"]:
            return slug
    if re.search(r"pvt|private limited|ltd|technolog|solutions|consult|infotech|software", name):
        return "corporate-gifting"
    return None


def email_for(slug, lead, phone, email):
    p = PERSONAS[slug]
    values = {"business_name": lead.get("business_name") or "your business",
              "greeting_name": lead.get("contact_name") or "Sir / Madam", "phone": phone, "email": email}
    body = (f"Dear {values['greeting_name']},\n\nGreetings from Delight Foods.\n\n{p['email_hook']}\n\n"
            f"For {values['business_name']} we can offer:\n" + "\n".join(f"- {line}" for line in p["offer"]) +
            f"\n\nJust reply CATALOGUE for our trade list, or SAMPLE and we will send a tasting box. "
            f"Prefer WhatsApp? {phone}.\n\n" + SIGN_OFF.format(**values))
    return p["email_subject"].format(**values), body


def whatsapp_for(slug, lead, phone):
    p = PERSONAS[slug]
    return p["whatsapp"].format(business_name=lead.get("business_name") or "your business",
                                greeting_name=lead.get("contact_name") or "ji") + f" Call / WhatsApp {phone}"
