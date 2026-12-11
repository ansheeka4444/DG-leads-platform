"""
Public Delight Foods pages (no login): they pull traffic and turn it into leads.

    /delight/                  hub: "what are you shopping for?" persona picker, bestsellers, business strip
    /delight/p/<persona>       persona landing page: pitch, real products, enquiry form
    /delight/links             link-in-bio page for Instagram / YouTube
    /delight/go/<handle>       tracked "Buy" link -> delightfoods.com product page with UTM tags
    /delight/wa/<persona>      tracked WhatsApp click-to-chat
    /delight/enquiry  (POST)   form -> lead filed under the persona
    /delight/sitemap.xml       for Google
"""

import html
import re
import secrets
import time
from collections import defaultdict, deque
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from . import catalog, config, personas, store

router = APIRouter(prefix="/delight", include_in_schema=False)

BOTS = re.compile(r"bot|crawl|spider|preview|facebookexternalhit|whatsapp|slurp|curl|python|headless", re.I)
SOCIAL_SOURCES = {"ig": "instagram", "fb": "facebook", "yt": "youtube", "pin": "pinterest", "li": "linkedin",
                  "wa": "whatsapp", "google": "google"}
esc = html.escape


# ------------------------------------------------------------------ helpers

def _source(request):
    q = request.query_params
    src = (q.get("utm_source") or q.get("s") or "").lower()[:40]
    if src:
        return SOCIAL_SOURCES.get(src, src)
    ref = request.headers.get("referer", "").lower()
    for host, name in (("instagram", "instagram"), ("facebook", "facebook"), ("fb.", "facebook"),
                       ("youtube", "youtube"), ("pinterest", "pinterest"), ("linkedin", "linkedin"),
                       ("google", "google"), ("whatsapp", "whatsapp"), ("t.co", "x")):
        if host in ref and "/delight" not in ref:
            return name
    return "direct"


def _visitor(request):
    return request.cookies.get("df_v") or secrets.token_hex(8)


def _track(request, kind, persona=None, product=None, source=None):
    if BOTS.search(request.headers.get("user-agent", "")):
        return
    store.track(kind, persona=persona, product=product, source=source or _source(request),
                campaign=request.query_params.get("utm_campaign"), referrer=request.headers.get("referer"),
                visitor=_visitor(request))


def _with_cookie(response, request):
    if not request.cookies.get("df_v"):
        response.set_cookie("df_v", _visitor(request), max_age=365 * 86400, samesite="lax")
    return response


def _rupees(value):
    return f"₹{value:,.0f}"


def _wa_link(text):
    return f"https://wa.me/{config.whatsapp_number()}?text={quote(text)}"


def _base(request):
    return config.public_url() or str(request.base_url).rstrip("/")


def _page(request, title, description, body, image="", canonical="", jsonld=""):
    image = image or config.LOGO_URL
    canonical = canonical or (_base(request) + request.url.path)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="website"><meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}"><meta property="og:image" content="{esc(image)}">
<meta property="og:url" content="{esc(canonical)}"><meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#B0125B">
<link rel="icon" href="{esc(config.LOGO_URL)}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/delight/static/site.css?v=3">{jsonld}</head><body>
<header class="top"><div class="wrap top-in">
  <a class="logo" href="/delight/"><img src="{esc(config.LOGO_URL)}" alt="Delight Foods" width="132" height="40"></a>
  <nav><a href="/delight/#shop">Shop by taste</a><a href="/delight/#business">For business</a>
  <a class="btn btn-sm" href="{esc(config.STORE_URL)}?utm_source=landing&utm_medium=nav">Visit store</a></nav>
</div></header>
<div class="ribbon">{' <span>•</span> '.join(esc(t) for t in config.TRUST)}</div>
{body}
<footer class="foot"><div class="wrap foot-in">
  <div><img src="{esc(config.LOGO_URL)}" alt="Delight Foods" width="120" height="36">
  <p>Traditions on your plate. Regional Indian sweets, snacks, pickles and more, delivered across India.</p></div>
  <div><h4>Talk to us</h4><p><a href="tel:{esc(config.phone_primary().replace(' ', ''))}">{esc(config.phone())}</a><br>
  <a href="mailto:{esc(config.email())}">{esc(config.email())}</a></p></div>
  <div><h4>Follow</h4><p>{' · '.join(f'<a href="{esc(u)}" rel="noopener" target="_blank">{n.title()}</a>' for n, u in config.SOCIAL.items())}</p></div>
</div><p class="wrap small">© Delight Foods · Prices and stock as on delightfoods.com, updated daily.</p></footer>
<a class="wa-float" href="/delight/wa/{esc(request.path_params.get('slug', 'general'))}" aria-label="Chat on WhatsApp">
<svg viewBox="0 0 32 32" width="28" height="28" fill="#fff" aria-hidden="true"><path d="M16 3a13 13 0 0 0-11.2 19.6L3 29l6.6-1.7A13 13 0 1 0 16 3zm0 23.6c-2 0-4-.5-5.7-1.6l-.4-.2-3.9 1 1-3.8-.3-.4A10.6 10.6 0 1 1 16 26.6zm5.8-7.9c-.3-.2-1.9-.9-2.2-1-.3-.1-.5-.2-.7.2l-1 1.2c-.2.2-.4.2-.7.1a8.7 8.7 0 0 1-4.3-3.8c-.3-.6.3-.5.9-1.7.1-.2 0-.4 0-.5l-1-2.4c-.3-.6-.5-.5-.7-.5h-.6c-.2 0-.6.1-.9.4-.3.3-1.2 1.1-1.2 2.8s1.2 3.2 1.4 3.4c.2.2 2.4 3.7 5.8 5.2 2.2.9 3 1 4.1.8.7-.1 1.9-.8 2.2-1.5.3-.7.3-1.4.2-1.5-.1-.2-.3-.2-.6-.4z"/></svg></a>
<script src="/delight/static/site.js?v=3" defer></script></body></html>"""


def _card(product, slug, source):
    mrp = f'<s>{_rupees(product["mrp"])}</s>' if product.get("mrp") else ""
    off = (f'<span class="off">{round(100 - product["price"] * 100 / product["mrp"])}% off</span>'
           if product.get("mrp") and product["mrp"] > product["price"] * 1.04 else "")
    best = '<span class="tag">Bestseller</span>' if product.get("bestseller") else ""
    points = "".join(f"<li>{esc(b)}</li>" for b in product.get("bullets", [])[:2])
    href = f"/delight/go/{esc(product['handle'])}?p={esc(slug)}&s={esc(source)}"
    return f"""<article class="card"><a href="{href}" class="card-img" rel="nofollow">{best}
<img loading="lazy" src="{esc(catalog.image_url(product['image'], 500))}" alt="{esc(product['title'])}" width="500" height="500"></a>
<div class="card-body"><h3>{esc(product['title'])}</h3><ul class="pts">{points}</ul>
<div class="price"><b>{_rupees(product['price'])}</b>{mrp}{off}</div>
<a class="btn btn-block" href="{href}" rel="nofollow">Buy on Delight Foods</a></div></article>"""


def _enquiry_form(slug, source, campaign, b2b):
    p = personas.get(slug) if slug in personas.PERSONAS else None
    extra = """
  <label>Business / company name<input name="business_name" required maxlength="120" autocomplete="organization"></label>
  <div class="two"><label>How many boxes / kg?<input name="quantity" maxlength="60" placeholder="e.g. 100 boxes"></label>
  <label>Occasion and date<input name="occasion" maxlength="80" placeholder="e.g. Diwali, 20 Oct"></label></div>
  <label>Anything else?<textarea name="message" rows="3" maxlength="800"></textarea></label>""" if b2b else """
  <label>Favourite thing to snack on? <span class="muted">(optional)</span><input name="message" maxlength="200"></label>"""
    heading = "Get a quote in a few hours" if b2b else "Get offers and new launches on WhatsApp"
    sub = ("Tell us what you need. Our team replies with prices, a tasting box and delivery dates."
           if b2b else "Festival menus, combos and restock alerts for what you like. No spam, leave any time.")
    button = "Send enquiry" if b2b else "Send me offers"
    return f"""<form class="form" method="post" action="/delight/enquiry" id="enquiry">
<h2>{heading}</h2><p class="muted">{sub}</p>
<input type="hidden" name="persona" value="{esc(slug)}"><input type="hidden" name="utm_source" value="{esc(source)}">
<input type="hidden" name="utm_campaign" value="{esc(campaign)}"><input type="hidden" name="kind" value="{'b2b' if b2b else 'b2c'}">
<input type="text" name="website_url" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
<div class="two"><label>Your name<input name="contact_name" required maxlength="80" autocomplete="name"></label>
<label>Mobile (WhatsApp)<input name="phone" required inputmode="tel" pattern="[0-9 +\\-]{{10,16}}" autocomplete="tel"></label></div>
<div class="two"><label>Email <span class="muted">(optional)</span><input name="email" type="email" maxlength="120" autocomplete="email"></label>
<label>City<input name="city" required maxlength="60" autocomplete="address-level2"></label></div>{extra}
<label class="check"><input type="checkbox" name="consent" value="1" required> Delight Foods may contact me on WhatsApp, call or email{' about this enquiry' if b2b else ' with offers'}.</label>
<button class="btn btn-block" type="submit">{button}</button>
<p class="muted small">Or WhatsApp us directly: <a href="/delight/wa/{esc(slug)}">{esc(config.phone())}</a></p></form>"""


# ------------------------------------------------------------------ pages

@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def hub(request: Request):
    _track(request, "view", persona="hub")
    source = _source(request)
    tiles = []
    for slug in personas.B2C:
        p = personas.get(slug)
        picks = personas.products_for(slug, 3)
        imgs = "".join(f'<img loading="lazy" src="{esc(catalog.image_url(x["image"], 300))}" alt="" width="300" height="300">'
                       for x in picks)
        tiles.append(f"""<a class="tile" href="/delight/p/{slug}?s={esc(source)}" style="--c:{p['color']}">
<div class="tile-imgs">{imgs}</div><div class="tile-txt"><span class="eyebrow">{esc(p['label'])}</span>
<h3>{esc(p['headline'])}</h3><span class="go">See the picks →</span></div></a>""")
    biz = "".join(f"""<a class="biz" href="/delight/p/{slug}?s={esc(source)}" style="--c:{personas.get(slug)['color']}">
<h3>{esc(personas.get(slug)['label'])}</h3><p>{esc(personas.get(slug)['headline'])}</p><span class="go">Get a quote →</span></a>"""
                  for slug in personas.B2B)
    best = [p for p in catalog.products() if p["bestseller"] and p["image"]][:8]
    best_cards = "".join(_card(p, (personas.personas_for_product(p) or ["hub"])[0], source) for p in best)
    body = f"""<main>
<section class="hero hub-hero"><div class="wrap">
<p class="eyebrow">Delight Foods · Traditions on your plate</p>
<h1>Regional India's favourite sweets and snacks, in one box.</h1>
<p class="lead">Agra petha, Bikaneri bhujia, Mylapore thokkus, Calcutta paan, Kerala chips and {len(catalog.products())}+ more, packed fresh after you order and delivered across India.</p>
<div class="cta"><a class="btn" href="#shop">What are you shopping for?</a><a class="btn btn-ghost" href="#business">Buying for a business?</a></div>
</div></section>
<section class="wrap sec" id="shop"><h2>Shop by what you love</h2><div class="tiles">{''.join(tiles)}</div></section>
<section class="wrap sec"><h2>Bestsellers this week</h2><div class="grid">{best_cards}</div></section>
<section class="band" id="business"><div class="wrap sec"><h2>For businesses</h2>
<p class="lead">Corporate gifting, weddings, hotels, restaurants and retail: trade pricing, bulk packs and a free tasting box.</p>
<div class="bizs">{biz}</div></div></section></main>"""
    jsonld = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization",'
              f'"name":"Delight Foods","url":"{config.STORE_URL}","logo":"{config.LOGO_URL}",'
              f'"sameAs":[{",".join(chr(34) + u + chr(34) for u in config.SOCIAL.values())}],'
              f'"contactPoint":{{"@type":"ContactPoint","telephone":"{config.phone_primary()}","contactType":"customer service"}}}}</script>')
    page = _page(request, "Delight Foods | Regional Indian sweets, snacks & pickles delivered across India",
                 "Shop Agra petha, Bikaneri bhujia, Mylapore thokkus, mukhwas, mithai and heritage rice from Delight Foods. "
                 "Free delivery above ₹499, cash on delivery.", body, jsonld=jsonld)
    return _with_cookie(HTMLResponse(page), request)


@router.get("/p/{slug}", response_class=HTMLResponse)
def persona_page(request: Request, slug: str):
    p = personas.get(slug)
    if not p:
        return RedirectResponse("/delight/", status_code=302)
    _track(request, "view", persona=slug)
    source = _source(request)
    campaign = request.query_params.get("utm_campaign", slug)
    b2b = p["type"] == "b2b"
    picks = personas.products_for(slug, 12)
    cards = "".join(_card(x, slug, source) for x in picks)
    why = "".join(f"<li>{esc(w)}</li>" for w in p["why"])
    others = "".join(f'<a href="/delight/p/{s}?s={esc(source)}">{esc(personas.get(s)["label"])}</a>'
                     for s in (personas.B2B if b2b else personas.B2C) if s != slug)
    form = _enquiry_form(slug, source, campaign, b2b)
    hero_img = picks[0]["image"] if picks else ""
    if b2b:
        main = f"""<section class="wrap sec split"><div><h2>Why businesses order from us</h2><ul class="why">{why}</ul>
<h3 class="mt">Popular for {esc(p['label'].lower())}</h3><div class="grid grid-sm">{''.join(_card(x, slug, source) for x in picks[:6])}</div></div>
<div class="sticky">{form}</div></section>"""
    else:
        main = f"""<section class="wrap sec" id="picks"><h2>Our picks for you</h2><div class="grid">{cards}</div>
<p class="center"><a class="btn btn-ghost" href="/delight/go/_store?p={esc(slug)}&s={esc(source)}">See all products on delightfoods.com</a></p></section>
<section class="band"><div class="wrap sec split"><div><h2>Why people order from Delight Foods</h2><ul class="why">{why}</ul></div>
<div>{form}</div></div></section>"""
    body = f"""<main><section class="hero" style="--c:{p['color']}"><div class="wrap hero-in"><div>
<p class="eyebrow">{esc(p['label'])}</p><h1>{esc(p['headline'])}</h1><p class="lead">{esc(p['sub'])}</p>
<div class="cta"><a class="btn" href="{'#enquiry' if b2b else '#picks'}">{'Get a quote' if b2b else 'Shop the picks'}</a>
<a class="btn btn-ghost" href="/delight/wa/{esc(slug)}?s={esc(source)}">WhatsApp us</a></div></div>
{f'<img class="hero-img" src="{esc(catalog.image_url(hero_img, 700))}" alt="" width="700" height="700">' if hero_img else ''}
</div></section>{main}
<section class="wrap sec more"><h2>Also explore</h2><div class="chips">{others}</div></section></main>"""
    items = ",".join(
        '{"@type":"ListItem","position":%d,"url":"%s","name":"%s"}' % (i + 1, x["url"], x["title"].replace('"', ""))
        for i, x in enumerate(picks))
    jsonld = f'<script type="application/ld+json">{{"@context":"https://schema.org","@type":"ItemList","itemListElement":[{items}]}}</script>'
    page = _page(request, p["seo_title"], p["sub"], body, image=catalog.image_url(hero_img, 1200), jsonld=jsonld,
                 canonical=f"{_base(request)}/delight/p/{slug}")
    return _with_cookie(HTMLResponse(page), request)


@router.get("/links", response_class=HTMLResponse)
def link_in_bio(request: Request):
    _track(request, "view", persona="links")
    source = _source(request) if _source(request) != "direct" else "instagram"
    rows = "".join(f'<a class="lb" href="/delight/p/{s}?s={esc(source)}" style="--c:{personas.get(s)["color"]}">'
                   f'{esc(personas.get(s)["headline"])}<small>{esc(personas.get(s)["label"])}</small></a>'
                   for s in personas.B2C + personas.B2B)
    body = f"""<main class="wrap links"><img src="{esc(config.LOGO_URL)}" alt="Delight Foods" width="160" height="48">
<p class="lead center">Traditions on your plate. Tap what you're craving.</p>
<a class="lb lb-main" href="/delight/go/_store?p=links&s={esc(source)}">Shop everything on delightfoods.com</a>{rows}
<a class="lb" href="/delight/wa/links?s={esc(source)}">Chat with us on WhatsApp</a></main>"""
    return _with_cookie(HTMLResponse(_page(request, "Delight Foods | Links", "Shop Delight Foods by craving.", body)), request)


@router.get("/go/{handle}")
def go(request: Request, handle: str, p: str = "", s: str = ""):
    slug = p if p in personas.PERSONAS else (p or "none")
    source = SOCIAL_SOURCES.get(s, s) or _source(request)
    if handle == "_store":
        target = config.STORE_URL
    else:
        product = catalog.by_handle(handle)
        target = product["url"] if product else config.STORE_URL
    _track(request, "click", persona=slug, product=None if handle == "_store" else handle, source=source)
    sep = "&" if "?" in target else "?"
    return RedirectResponse(target + sep + urlencode({"utm_source": source or "landing", "utm_medium": "landing_page",
                                                      "utm_campaign": slug}), status_code=302)


@router.get("/wa/{slug}")
def whatsapp(request: Request, slug: str, s: str = ""):
    p = personas.get(slug)
    _track(request, "whatsapp", persona=slug, source=SOCIAL_SOURCES.get(s, s) or None)
    if p and p["type"] == "b2b":
        text = f"Hi Delight Foods, I'd like a quote for {p['label'].lower()}. "
    elif p:
        text = f"Hi Delight Foods, I saw your {p['label']} picks and want to order. "
    else:
        text = "Hi Delight Foods, I'd like to order. "
    return RedirectResponse(_wa_link(text), status_code=302)


# Simple guard against form spam: 5 enquiries per address per hour.
_RECENT = defaultdict(deque)


def _too_many(ip):
    q, now = _RECENT[ip], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    q.append(now)
    return len(q) > 5


@router.post("/enquiry", response_class=HTMLResponse)
def enquiry(request: Request, persona: str = Form(""), kind: str = Form("b2c"), contact_name: str = Form(""),
            phone: str = Form(""), email: str = Form(""), city: str = Form(""), business_name: str = Form(""),
            quantity: str = Form(""), occasion: str = Form(""), message: str = Form(""), consent: str = Form(""),
            utm_source: str = Form(""), utm_campaign: str = Form(""), website_url: str = Form("")):
    ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
    digits = re.sub(r"\D", "", phone)[-10:]
    slug = persona if persona in personas.PERSONAS else None
    if website_url or _too_many(ip):  # honeypot filled = bot
        return HTMLResponse(_page(request, "Thank you", "", '<main class="wrap sec"><h1>Thank you!</h1></main>'))
    if len(digits) != 10 or not contact_name.strip():
        body = ('<main class="wrap sec"><h1>Please check your mobile number</h1><p>We need a 10-digit mobile number to reply.'
                f'</p><p><a class="btn" href="/delight/p/{esc(slug or "")}#enquiry">Go back</a></p></main>')
        return HTMLResponse(_page(request, "Check your details", "", body), status_code=400)
    kind = "b2b" if kind == "b2b" or (slug and personas.get(slug)["type"] == "b2b") else "b2c"
    if kind == "b2b" and not slug:
        slug = personas.b2b_persona_for("", business_name) or "corporate-gifting"
    lead_id = store.add_lead(
        kind=kind, persona=slug, business_name=business_name.strip()[:120] or None,
        contact_name=contact_name.strip()[:80], phone="+91" + digits, email=email.strip()[:120] or None,
        city=city.strip()[:60], quantity=quantity.strip()[:60], occasion=occasion.strip()[:80],
        message=message.strip()[:800], source="landing_page", utm_source=(utm_source or "direct")[:40],
        utm_campaign=utm_campaign[:80], page=f"/delight/p/{slug}", consent=1 if consent else 0)
    if lead_id:
        store.log_activity(lead_id, "web", "enquiry", f"{kind} enquiry from the {slug} page")
    _track(request, "enquiry", persona=slug, source=utm_source or None)
    p = personas.get(slug) if slug else None
    wa = _wa_link(f"Hi Delight Foods, I'm {contact_name.strip()} from {city.strip()}. I just sent an enquiry"
                  f"{' for ' + business_name.strip() if business_name.strip() else ''}.")
    body = f"""<main class="wrap sec thanks"><h1>Thank you, {esc(contact_name.strip().split()[0])}!</h1>
<p class="lead">{'Our team will WhatsApp you with prices and a tasting box, usually within a few hours.' if kind == 'b2b'
    else 'You are on the list. Watch WhatsApp for offers on what you love.'}</p>
<div class="cta"><a class="btn" href="{esc(wa)}">Chat now on WhatsApp</a>
<a class="btn btn-ghost" href="/delight/go/_store?p={esc(slug or '')}&s={esc(utm_source)}">Browse the store</a></div>
{'' if not p else f'<p class="muted">You came for: {esc(p["label"])}</p>'}</main>"""
    return HTMLResponse(_page(request, "Thank you | Delight Foods", "", body))


@router.get("/sitemap.xml")
def sitemap(request: Request):
    base = _base(request)
    urls = [f"{base}/delight/"] + [f"{base}/delight/p/{s}" for s in personas.PERSONAS]
    xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + \
          "".join(f"<url><loc>{esc(u)}</loc><changefreq>daily</changefreq></url>" for u in urls) + "</urlset>"
    return Response(xml, media_type="application/xml")


@router.get("/static/{name}")
def static(name: str):
    path = (config.STATIC_DIR / name).resolve()
    if path.parent != config.STATIC_DIR.resolve() or not path.is_file():
        return Response(status_code=404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=3600"})
