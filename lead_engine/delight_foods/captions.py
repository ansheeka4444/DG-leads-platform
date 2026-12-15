"""
Instagram / Facebook / WhatsApp captions in the Delight Foods voice.

Built from what Delight Foods itself says: its store copy ("Why you will love ...",
the feature lines of every product page), its taglines ("Discover India's Best",
"Traditions on your plate", "Handcrafted with care · Delight in every bite") and the
tone of its own Instagram grid: warm, festive, food-first, a little Hinglish.

Shape of an Instagram caption
    hook line (persona + occasion, one emoji)
    one sensory line taken from the product's own page
    three ✔ feature lines
    where it comes from (region / tradition)
    price + order CTA + a save / comment nudge
    sign-off and hashtags
Claim words that FSSAI rules out (healthy, probiotic, immunity ...) never get in:
every borrowed sentence is checked first.
"""

import random
import re

HOOKS = {
    "ghar-ka-swaad": [
        "Miss the taste of home? 🏠 {product} brings it right to your doorstep.",
        "Some flavours take you straight back home. {product} is one of them. 🏡",
        "Ghar ka swaad, ab har sheher mein. 🧡 Say hello to {product}.",
        "That one taste you grew up with? It's here. ✨ {product}.",
        "Nostalgia, packed with love: {product} from the kitchens of {region}. 🧡",
    ],
    "south-indian-kitchen": [
        "Dosa ready? 🥞 {product} is the spoonful it was waiting for.",
        "Hot idli, a little ghee and {product}. Sunday sorted. ☀️",
        "Straight from a South Indian kitchen to yours: {product}. 🌿",
        "Rice, ghee and {product}. Some combinations never get old. 🍚",
    ],
    "festive-gifting": [
        "This {occasion}, gift something they'll actually remember. 🎁 {product}.",
        "Visiting family this {occasion}? Don't go empty-handed. 🎁 {product}, delivered fresh.",
        "Meetha bina celebration adhoora hai. 🪔 {product} makes every {occasion} sweeter.",
        "Celebrate the little moments with {product}. Mithai worth gifting. ✨",
        "The box everyone opens first this {occasion}: {product}. 🎀",
    ],
    "chai-time": [
        "Chai's best friend has arrived. ☕ {product}.",
        "4 PM, a hot cup of chai and {product}. Perfect evening, sorted. ☕",
        "Chai + {product} = the break you deserve. 🫖",
        "Rate this pairing out of 10: masala chai and {product}. ☕",
        "Barish, chai aur {product}. Bas aur kya chahiye? 🌧️",
    ],
    "mindful-snacker": [
        "Snacking, the desi way. 🌾 {product}.",
        "Crunch without compromise: {product}. 🌿",
        "Your desk-drawer snack just got an upgrade. ✨ {product}.",
        "Small swap, big flavour: {product}. 🌾",
    ],
    "after-meal": [
        "Khaane ke baad, kuch meetha? 🌿 {product}.",
        "The perfect ending to every meal: {product}. ✨",
        "Dinner's done. Now the best part: {product}. 🍃",
        "No Indian meal is complete without it. {product}. 🌿",
    ],
    "heritage-pantry": [
        "A grain with a story. 🌾 {product}.",
        "Forgotten Indian flavours, back in your kitchen: {product}. 🍚",
        "From the fields of {region} to your plate: {product}. 🌾",
        "Slow food, old recipes, real taste. {product}. 🍲",
    ],
}
B2B_HOOKS = {
    "corporate-gifting": "Corporate gifts your team will actually open. 🎁 {product}, in branded hampers.",
    "weddings-events": "Shaadi season sorted. 💐 {product} for return gifts, mithai boxes and mukhwas counters.",
    "hotels-restaurants": "The last taste your guests remember. 🍽️ {product} for your counter and rooms.",
    "retail-partners": "Regional favourites your shoppers ask for by name. 🛍️ Stock {product}.",
}
NUDGES = [
    "📌 Save this for your next order.",
    "💬 Tag someone who needs this in their life.",
    "💬 Comment \"WANT\" and we'll send you the link.",
    "📌 Save this and share it with your foodie gang.",
    "💬 Who are you sharing this with? Tag them below.",
]
SIGN_OFF = "Delight Foods · Discover India's Best ✨"
TICKS = ["✔️", "✨", "🌿"]

_LABELED = re.compile(r"([A-Z][A-Za-z&' ]{2,40}?)\s+[–-]\s+([^–]+?[.!])(?=\s+[A-Z]|\s*$)")


def _clean(text):
    return re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip()



_SIZE = re.compile(r"\s*[\(\[]?\s*\d+(\.\d+)?\s*(g|gm|gms|grams?|kg|ml|l)\b\.?\s*(x\s*\d+|\*\s*\d+)?\s*(each)?\s*[\)\]]?", re.I)


def nice_title(title):
    """'Sugar Free Angoori Petha 350g' -> 'Sugar Free Angoori Petha'; '(300g)' and ', 200 gms' go too."""
    t = re.sub(r"\(\s*\d+\s*(g|gm|ml)?\s*[x*]\s*\d+\s*\)", "", title or "", flags=re.I)
    t = _SIZE.sub("", t)
    t = re.sub(r"\s*,\s*(?=,|$)|\s{2,}", " ", t).strip(" ,-|")
    t = re.sub(r"\s*\+\s*", " + ", t)
    t = t[:1].upper() + t[1:]
    return t or title


FOOD_WORDS = ["petha", "bhujia", "kajukatli", "kaju", "thokku", "podi", "mylapore", "gobindobhog", "joha", "blackrice",
              "meethapaan", "paan", "gursaunf", "saunf", "ragi", "jaggery", "keralachips", "chips", "mukhwas", "laddu",
              "peda", "kalakand", "millet", "rice", "sugarfree", "baked", "mithai", "namkeen"]


def relevant_tags(tags, product):
    hay = re.sub(r"[^a-z]", "", (product["title"] + " " + " ".join(product.get("tags") or [])).lower())
    out = []
    for tag in tags:
        low = tag.lower().lstrip("#")
        food = next((w for w in FOOD_WORDS if w in low), None)
        if food and food not in hay:
            continue
        out.append(tag)
    return out


SKIP_LABELS = re.compile(r"ingredient|description|storage|shelf|how to|usage|serving|net (wt|weight)|allergen|faq|why you", re.I)


def _tidy(sentence):
    s = re.sub(r"\s+([.,!])", r"\1", sentence)
    s = re.sub(r"\s*—\s*", " — ", s)
    return s.strip()


def story_line(product, claims_in):
    """One sensory sentence from the product's own page, free of claim words."""
    desc = _clean(product.get("description"))
    desc = re.sub(r"^Why (You Will|Customers) Love[^A-Z]*(This|These|It)?\s*[^–-]*?(?=[A-Z][a-z]+ [A-Za-z&' ]*[–-])", "", desc)
    candidates = [s for _, s in _LABELED.findall(desc)]
    m = re.search(r"Description\s*[-–:]\s*(.+?[.!])", desc)
    if m:
        candidates.insert(0, m.group(1))
    for sentence in candidates:
        s = sentence.strip()
        if 40 <= len(s) <= 190 and not claims_in(s) and "?" not in s:
            s = _tidy(s)
            return s[0].upper() + s[1:]
    return ""


def features(product, claims_in, n=3):
    out = [b.strip() for b in product.get("bullets") or [] if b.strip() and not claims_in(b)]
    if len(out) < n:
        desc = _clean(product.get("description"))
        out += [lab.strip() for lab, _ in _LABELED.findall(desc)
                if not claims_in(lab) and lab.strip() not in out and not SKIP_LABELS.search(lab)]
    seen, uniq = [], []
    for f in out:
        key = re.sub(r"[^a-z]", "", f.lower())
        if any(key.startswith(k) or k.startswith(key) for k in seen):
            continue
        seen.append(key)
        uniq.append(f)
    return uniq[:n]


def product_tags(product):
    title = nice_title(product["title"])
    if "+" in title or "combo" in title.lower():
        return []
    words = [w for w in re.findall(r"[A-Za-z]+", title) if w.lower() not in {"and", "with", "the", "of", "x", "pack"}]
    if len(words) > 4:
        return []
    tag = "#" + "".join(w.capitalize() for w in words)
    return [tag] if len(tag) > 3 else []


def instagram(p, slug, product, occasion, region, price, rng=random, claims_in=lambda s: [], tags=None, phone=""):
    is_b2b = p["type"] == "b2b"
    hook = (B2B_HOOKS.get(slug) if is_b2b else rng.choice(HOOKS.get(slug) or HOOKS["ghar-ka-swaad"]))
    hook = hook.format(product=nice_title(product["title"]), occasion=occasion, region=region.split()[0] if region != "home food" else "India")
    lines = [hook]
    story = story_line(product, claims_in)
    if story:
        lines += ["", story]
    feats = features(product, claims_in)
    if feats:
        tick = rng.choice(TICKS)
        lines += [""] + [f"{tick} {f}" for f in feats]
    if region != "home food":
        lines += ["", f"📍 Inspired by the flavours of {region.split()[0]}."]
    if is_b2b:
        lines += ["", f"📦 Bulk and corporate orders: DM us or WhatsApp {phone}."]
    else:
        lines += ["", f"🛒 {price} · Free delivery above ₹499", "👉 Tap the link in bio to order.", rng.choice(NUDGES)]
    lines += ["", SIGN_OFF]
    hashtags = list(dict.fromkeys(product_tags(product) + relevant_tags(tags or [], product)))
    if hashtags:
        lines += ["", " ".join(hashtags)]
    return "\n".join(lines)


def facebook(p, slug, product, occasion, region, price, link, rng=random, claims_in=lambda s: [], tags=None, phone=""):
    is_b2b = p["type"] == "b2b"
    hook = (B2B_HOOKS.get(slug) if is_b2b else rng.choice(HOOKS.get(slug) or HOOKS["ghar-ka-swaad"]))
    hook = hook.format(product=nice_title(product["title"]), occasion=occasion, region=region.split()[0] if region != "home food" else "India")
    lines = [hook]
    story = story_line(product, claims_in)
    if story:
        lines += ["", story]
    feats = features(product, claims_in)
    if feats:
        lines += [""] + [f"✔️ {f}" for f in feats]
    if is_b2b:
        lines += ["", f"📦 Bulk / corporate enquiries: {link}", f"📞 WhatsApp {phone}"]
    else:
        lines += ["", f"🛒 Order here: {link}", f"{price} · Cash on delivery across India · Free delivery above ₹499"]
    lines += ["", SIGN_OFF]
    if tags:
        lines += ["", " ".join(list(dict.fromkeys(product_tags(product) + relevant_tags(tags, product)))[:4])]
    return "\n".join(lines)


def whatsapp(p, slug, product, occasion, region, price, link, rng=random, claims_in=lambda s: []):
    hook = rng.choice(HOOKS.get(slug) or [p["headline"]]).format(
        product=nice_title(product["title"]), occasion=occasion, region=region.split()[0] if region != "home food" else "India")
    feats = features(product, claims_in, 2)
    body = [f"*{p['headline']}*", hook]
    if feats:
        body.append(" · ".join(feats))
    body += [f"🛒 {price} · Free delivery above ₹499", f"Order: {link}"]
    return "\n".join(body)
