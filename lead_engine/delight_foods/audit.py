"""
Website audit of delightfoods.com: what to change in Shopify to pull more traffic
and turn it into leads. Live checks run on the home page and one product page
(cached for a day); the rest are findings from the December 2026 crawl.
"""

import re
import time

import requests

from . import config, store

PAGES = {"home": config.STORE_URL + "/", "product": config.STORE_URL + "/products/kaju-katli"}

# Findings from the crawl that a script can't re-check. (priority, area, issue, fix)
STATIC = [
    ("high", "Leads", "No page for business buyers: corporate gifting, HoReCa, retail and distributors have nowhere to go.",
     "Add a 'For Business' page in the main menu (copy from /delight/p/corporate-gifting and the other B2B pages) "
     "with trade pricing, MOQ and a quote form."),
    ("high", "Leads", "The Bulk Orders form has no company name, quantity, budget or date fields, so the team can't "
     "qualify an enquiry.", "Add Company, No. of boxes, Budget per box, Delivery date and City to the form "
     "(Shopify > Online Store > Pages > bulk-orders), or link it to /delight/p/corporate-gifting."),
    ("high", "Compliance", "Product badges such as '95% positive reviews', 'Less than 3% return rate' and "
     "'4.8 average rating' look like a template and are not backed by the review counts shown.",
     "Show only the real Judge.me rating and count; remove the fixed badges."),
    ("medium", "Traffic", "Navigation is by product type only. Shoppers think by need: gifting, chai-time, "
     "South Indian pantry, after-meal, regional favourites.",
     "Add 'Shop by craving' collections that mirror the 7 personas and link the landing pages from the home page."),
    ("medium", "Traffic", "Only 4 blog posts. Search demand exists for 'thokku recipe', 'how to eat gulkand', "
     "'gobindobhog rice recipe', 'mukhwas types'.",
     "Publish 2 recipe or guide posts a month per persona, each linking to its products."),
    ("medium", "Leads", "No WhatsApp opt-in or newsletter: first-time visitors leave without a way to bring them back.",
     "Add a WhatsApp / email sign-up with a first-order offer (Shopify Forms is free) and send new subscribers to "
     "the persona offers."),
    ("medium", "Trust", "No legal entity, FSSAI licence holder or manufacturer per brand on the About page; "
     "the same FSSAI number is shown on every product.",
     "Show the company name, address and FSSAI licence of the seller, and the manufacturer on each label photo."),
    ("low", "Reach", "No Amazon, Flipkart, Blinkit or Swiggy Instamart listing is linked.",
     "List the top 20 bestsellers on one marketplace to catch search traffic that never reaches the store."),
    ("low", "Social", "No LinkedIn or Pinterest account; Instagram, Facebook and YouTube exist.",
     "Create a LinkedIn Company Page (corporate gifting) and a Pinterest business account (recipes, gift ideas), "
     "then connect both on the Social tab."),
]

_CLAIMS = re.compile(r"(?i)\b(healthy|probiotic|immunity|guilt[- ]free|superfood|detox)\b")


def _check_live():
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (DelightFoods site audit)"
    out = []
    try:
        home = s.get(PAGES["home"], timeout=30).text
        product = s.get(PAGES["product"], timeout=30).text
    except requests.RequestException as exc:
        return [("medium", "Audit", f"Could not load delightfoods.com ({exc}).", "Try again later.")]
    title = re.search(r"<title>(.*?)</title>", home, re.S)
    title = re.sub(r"\s+", " ", title.group(1)).strip() if title else ""
    if title.lower().count("delight foods") > 1:
        out.append(("medium", "SEO", f"Home page title repeats the brand: \"{title}\".",
                    "Shopify > Online Store > Preferences: title 'Delight Foods | Indian Mithai, Namkeen & Regional "
                    "Snacks Online' (the theme already adds the brand on other pages)."))
    h1s = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<h1[^>]*>(.*?)</h1>", home, re.S)]
    if not h1s or h1s[0].lower() in ("latest products", "home", ""):
        out.append(("high", "SEO", f"The home page's main heading (H1) is \"{h1s[0] if h1s else 'missing'}\"; Google "
                    "reads it as the page topic.",
                    "Make the hero heading an H1 such as 'Regional Indian Sweets, Snacks & Pickles, Delivered Fresh'."))
    if "fbq(" not in home and "connect.facebook.net" not in home:
        out.append(("high", "Social", "No Meta Pixel: Instagram and Facebook can't see who bought, so ads can't "
                    "optimise for sales or retarget visitors.",
                    "Shopify > Settings > Apps > Facebook & Instagram channel: connect and turn on data sharing "
                    "(Pixel + Conversions API)."))
    ga = sorted(set(re.findall(r"G-[A-Z0-9]{8,12}", home)))
    if ga:
        out.append(("info", "Tracking", f"Google Analytics 4 is installed ({', '.join(ga)}).",
                    "Our links add utm_source / utm_campaign, so GA4 > Acquisition shows each platform and persona."))
    claims = len(_CLAIMS.findall(home))
    if claims:
        out.append(("high", "Compliance", f"The home page uses health-claim words {claims} times "
                    "('Healthy', 'Probiotic', for example 'Traditionally Sweet, Naturally Healthy').",
                    "Under the FSSAI Advertising & Claims Regulations 2018 these need approval and proof. Rename to "
                    "'Better-for-you picks', 'Fermented foods', 'Baked & roasted'."))
    desc = re.search(r'<meta name="description" content="(.*?)"', home)
    if desc and _CLAIMS.search(desc.group(1)):
        out.append(("medium", "Compliance", "The Google snippet (meta description) says 'probiotic foods'.",
                    "Use: 'Shop authentic Indian mithai, namkeen, thokkus, mukhwas and heritage rice online. Packed "
                    "fresh, delivered across India, COD available.'"))
    imgs = re.findall(r"<img[^>]*>", home)
    no_alt = [i for i in imgs if 'alt=""' in i or "alt=" not in i]
    if no_alt:
        out.append(("low", "SEO", f"{len(no_alt)} of {len(imgs)} home-page images have no alt text.",
                    "Add a short description to each banner image (Shopify > image > Edit alt text)."))
    if '"@type":"Product"' not in product.replace(" ", "") and '"Product"' not in product:
        out.append(("medium", "SEO", "Product pages have no Product schema.", "Enable it in the theme."))
    return out


def report(force=False):
    cached = store.get_setting("audit_cache")
    if cached and not force and time.time() - cached["at"] < 86400:
        live = cached["live"]
    else:
        live = _check_live()
        store.set_setting("audit_cache", {"at": time.time(), "live": live})
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    items = [{"priority": p, "area": a, "issue": i, "fix": f} for p, a, i, f in list(live) + STATIC]
    items.sort(key=lambda x: order[x["priority"]])
    return {"site": config.STORE_URL, "items": items}
