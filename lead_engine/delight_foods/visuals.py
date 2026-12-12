"""
Persona cards for Delight Foods emails and WhatsApp, in the style of the Dhampur Green persona cards:
logo and tagline, numbered persona tag, a short serif headline, a lifestyle photo of the persona's
products (from delightfoods.com) and the featured pack with its name.

    banner(slug, "email")    1200 x 630 JPEG (email header, Facebook / LinkedIn link image)
    banner(slug, "square")   1080 x 1080 JPEG (WhatsApp, Instagram)

Files are cached in data/delight/banners/ and rebuilt when the catalogue changes.
python -m lead_engine.delight_foods.visuals      build every banner now
"""

import hashlib
import io
import textwrap
import time
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import catalog, config, personas

BANNER_DIR = config.DATA_DIR / "banners"
IMG_CACHE = config.DATA_DIR / "img"
FONTS = Path("C:/Windows/Fonts")
SIZES = {"email": (1200, 630), "square": (1080, 1080)}


def _font(name, size):
    for candidate in (FONTS / name, Path(name)):
        try:
            return ImageFont.truetype(str(candidate), size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _photo(url, size):
    """Product photo, cached on disk, cropped to fill `size`."""
    IMG_CACHE.mkdir(parents=True, exist_ok=True)
    key = IMG_CACHE / (hashlib.md5(url.split("?")[0].encode()).hexdigest()[:16] + ".jpg")
    if not key.exists():
        for attempt in range(4):
            try:
                r = requests.get(catalog.image_url(url, 900), timeout=30, headers={"User-Agent": "DelightFoodsBanner/1.0"})
                r.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(2 + attempt * 3)
        Image.open(io.BytesIO(r.content)).convert("RGB").save(key, "JPEG", quality=90)
    return ImageOps.fit(Image.open(key).convert("RGB"), size, Image.LANCZOS)


def _logo(width):
    try:
        cached = IMG_CACHE / "logo.png"
        if not cached.exists():
            IMG_CACHE.mkdir(parents=True, exist_ok=True)
            r = requests.get(config.LOGO_URL, timeout=20)
            r.raise_for_status()
            cached.write_bytes(r.content)
        logo = Image.open(cached).convert("RGBA")
        return logo.resize((width, int(logo.height * width / logo.width)), Image.LANCZOS)
    except Exception:
        return None


_CLEAN = ("lifestyle", "photoshoot")


def clean_photo(product):
    """A plain styled photo of the product. The store's first image is often an infographic
    with printed claims ("Rich in fibre", "Wholesome"), which must not go into our messages."""
    return next((u for u in product.get("images", []) if any(k in u.lower() for k in _CLEAN)), None)


S = "https://cdn.shopify.com/s/files/1/0866/7250/7175/files/"
# Hand-picked photos per persona: real Delight Foods product shots with no printed claims,
# no other brands and no repeats. Index 0 is the hero.
CURATED = {
    "corporate-gifting": ["Mawa-burfi-350g-lifestyle-Images-4.webp", "Dry-Fruit-Sohan-Halwa-400g-lifestyle1..webp", "Kesar-Angoori-Petha-350g-Lifestyle-Images-4.webp"],
    "weddings-events": ["pomelli_photoshoot_image_1_1_0519.webp", "Kesar-Angoori-Petha-350g-Lifestyle-Images-4.webp", "Dry-Fruit-Sohan-Halwa-400g-lifestyle1..webp"],
    "hotels-restaurants": ["pomelli_photoshoot_image_1_1_0625_12.webp", "pomelli_photoshoot_image_1_1_0813.webp", "Manathakkali-keerai-Thokku-300gm-Lifestyle-5.webp"],
    "retail-partners": ["Bhakarwadi-300g-lifestyle-images-4.webp", "pomelli_photoshoot_image_1_1_0625_10.webp", "pomelli_photoshoot_image_1_1_1113_1.webp"],
    "ghar-ka-swaad": ["Bikaneri-Bhujia-800gm-Lifestyle-4.webp", "Kesar-Angoori-Petha-350g-Lifestyle-Images-4.webp", "pomelli_photoshoot_image_1_1_1130.webp"],
    "chai-time": ["pomelli_photoshoot_image_1_1_1130.webp", "Achari-Mathri-300g-lifestyle-4.webp", "Bikaneri-Bhujia-800gm-Lifestyle-4.webp"],
    "mindful-snacker": ["pomelli_photoshoot_image_1_1_1113_1.webp", "pomelli_photoshoot_image_1_1_0727_2.webp", "Sugar-Free-Anjeer-Bite-200gm-Lifestyle-Images-4.webp"],
    "after-meal": ["pomelli_photoshoot_image_1_1_0613_3.webp", "pomelli_photoshoot_image_1_1_0519.webp", "pomelli_photoshoot_image_1_1_0515.webp"],
    "heritage-pantry": ["pomelli_photoshoot_image_1_1_0509_6.webp", "palm_candy_lifestyle_6.jpg", "Gobindobhog-Rice-1kg-Lifestyle-Images-4.webp"],
    "south-indian-kitchen": ["pomelli_photoshoot_image_1_1_0625_12.webp", "pomelli_photoshoot_image_1_1_0616.webp", "Manathakkali-keerai-Thokku-300gm-Lifestyle-5.webp"],
    "festive-gifting": ["Kesar-Angoori-Petha-350g-Lifestyle-Images-4.webp", "Dry-Fruit-Sohan-Halwa-400g-lifestyle1..webp", "Sugar-Free-Anjeer-Bite-200gm-Lifestyle-Images-4.webp"],
}

# What each persona gets, in three short claim-safe lines, plus the action we want.
POINTS = {
    "corporate-gifting": ["Hampers from \u20b9500 to \u20b92,500 per person", "Your logo card \u00b7 GST invoice", "Delivered to every office or home"],
    "weddings-events": ["Mithai boxes for shagun & return gifts", "Meetha paan & gur saunf counters", "Bulk pricing \u00b7 Pan-India delivery"],
    "hotels-restaurants": ["Billing-counter mukhwas & gur saunf", "Buffet pickles, thokku & podis", "Bulk jars \u00b7 Trade pricing"],
    "retail-partners": ["Regional bestsellers for your shelves", "Trade pricing \u00b7 Bulk packs", "Free tasting box before you stock"],
    "ghar-ka-swaad": ["Bikaneri bhujia \u00b7 Pune bhakarwadi", "Agra petha \u00b7 Rajasthani ambiya pickle", "Delivered across India"],
    "chai-time": ["Bhakarwadi \u00b7 Achari mathri", "Bikaneri bhujia \u00b7 Banana chips", "Your evening chai, sorted"],
    "mindful-snacker": ["Beetroot chips \u00b7 Gulkand", "Anjeer bites \u00b7 Soya sticks", "Small packs, big flavour"],
    "after-meal": ["Calcutta, Banarasi & Jaipuri meetha paan", "Shahi gulkand paan \u00b7 Gur saunf", "The sweet end to every meal"],
    "heritage-pantry": ["Vangi bath powder \u00b7 Palm mishri", "Gobindobhog & regional rices", "India's pantry in one store"],
    "south-indian-kitchen": ["Puli kachal \u00b7 Paruppu podi", "Mylapore Iyer's thokku", "Delivered across India"],
    "festive-gifting": ["Agra petha \u00b7 Old Delhi sohan halwa", "Mawa burfi \u00b7 Anjeer bites", "Gift boxes for every occasion"],
}
CTA = {"b2b": "Reply SAMPLE \u2192 free tasting box", "b2c": "Shop now at delightfoods.com"}


def banner_photos(slug):
    """Curated photo URLs (hero first); falls back to clean catalogue photos."""
    if slug in CURATED:
        return [S + name for name in CURATED[slug]]
    picks = [x for x in personas.products_for(slug, 40) if x.get("vendor") != "Dhampur Green" and clean_photo(x)]
    return [clean_photo(x) for x in picks[:3]]


def banner_picks(slug, n=3):
    return [{"images": [u]} for u in banner_photos(slug)[:n]]


def _hex(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def path_for(slug, kind="email"):
    return BANNER_DIR / f"{slug}_{kind}.jpg"


def _fit(draw, text, font_name, size, max_w, max_lines):
    """Largest font size (<= size) at which `text` wraps into max_lines within max_w."""
    while size > 24:
        font = _font(font_name, size)
        words, lines, line = text.split(), [], ""
        for w in words:
            trial = (line + " " + w).strip()
            if draw.textlength(trial, font=font) <= max_w:
                line = trial
            else:
                lines.append(line)
                line = w
        lines.append(line)
        if len(lines) <= max_lines:
            return font, lines
        size -= 2
    return _font(font_name, size), textwrap.wrap(text, 18)[:max_lines]


def _paste_photos(canvas, photos, box):
    """Hero on the left (62%), two stacked on the right, with thin cream gutters."""
    x0, y0, x1, y1 = box
    w, h, gap = x1 - x0, y1 - y0, 8
    if not photos:
        return
    if len(photos) == 1:
        canvas.paste(_photo(photos[0], (w, h)), (x0, y0))
        return
    hero_w = int(w * 0.62)
    canvas.paste(_photo(photos[0], (hero_w, h)), (x0, y0))
    side_w, side_h = w - hero_w - gap, (h - gap) // 2
    for i, url in enumerate(photos[1:3]):
        canvas.paste(_photo(url, (side_w, side_h)), (x0 + hero_w + gap, y0 + i * (side_h + gap)))


def _cta(draw, x, y, text, color, size):
    font = _font("segoeuib.ttf", size)
    tw = draw.textlength(text, font=font)
    pad_x, pad_y = int(size * 0.9), int(size * 0.55)
    draw.rounded_rectangle([x, y, x + tw + 2 * pad_x, y + size + 2 * pad_y], radius=size + pad_y, fill=(255, 255, 255))
    draw.text((x + pad_x, y + pad_y - 2), text, font=font, fill=color)
    return y + size + 2 * pad_y


# Card style (same family as the Dhampur Green persona cards): logo + tagline top-left, numbered persona tag
# top-right, a short serif headline, a full-height lifestyle photo, and the featured pack with its name.
HEADLINES = {
    "ghar-ka-swaad": "Home tastes like this.",
    "south-indian-kitchen": "Mylapore, now in a jar.",
    "festive-gifting": "Every festival starts with a mithai box.",
    "chai-time": "Chai ready? So is the bhakarwadi.",
    "mindful-snacker": "Small packs. Big desi flavour.",
    "after-meal": "Khaane ke baad, kuch meetha?",
    "heritage-pantry": "Nani's pantry, restocked.",
    "corporate-gifting": "Gifts your team will actually open.",
    "weddings-events": "Shagun boxes, sorted.",
    "hotels-restaurants": "The last bite your guests remember.",
    "retail-partners": "Bestsellers from every corner of India.",
}
# Pack names for the photos above (matched on part of the file name).
CAPTIONS = [
    ("Achari-Mathri", "Achari Mathri (300 g)"), ("Bhakarwadi-300g", "Bhakarwadi (300 g)"),
    ("Bikaneri-Bhujia", "Bikaneri Bhujia"), ("Dry-Fruit-Sohan-Halwa", "Dry-Fruit Sohan Halwa (400 g)"),
    ("Gobindobhog", "Gobindobhog Rice (1 kg)"), ("Kesar-Angoori-Petha", "Kesar Angoori Petha (350 g)"),
    ("Manathakkali", "Manathakkali Keerai Thokku (300 g)"), ("Mawa-burfi", "Mawa Burfi (350 g)"),
    ("Anjeer-Bite", "Anjeer Bite (200 g)"), ("palm_candy", "Palm Candy Tal Mishri (350 g)"),
    ("0509_6", "Vangi Bhath Powder (250 g)"), ("0515", "Gulkand Meetha Paan"), ("0519", "Calcutta & Banarasi Paan"),
    ("0613_3", "Calcutta, Banarasi & Jaipuri Paan"), ("0616", "Adyar Paruppu Podi (200 g)"),
    ("0625_", "Pulikachal Rice Mix (500 g)"), ("0727_2", "Jaggery Gulkand (300 g)"), ("0813", "Gur Saunf (250 g)"),
    ("1113_1", "Beetroot Chips (200 g)"), ("1130", "Bhakarwadi (300 g)"),
]
TAGLINE = "Traditions on your plate"
INK = (52, 22, 34)
CREAM = (255, 249, 242)


def caption(url):
    return next((name for key, name in CAPTIONS if key in url), "")


def _fade(canvas, x0, width):
    """Blend the photo's left edge into the cream text side."""
    band = Image.new("RGB", (width, canvas.height), CREAM)
    mask = Image.linear_gradient("L").rotate(-90).resize((width, canvas.height))  # 255 at left -> 0 at right
    canvas.paste(band, (x0, 0), mask)


def _thumb(canvas, url, x, y, size, radius=18):
    img = _photo(url, (size, size))
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    border = Image.new("RGB", (size + 12, size + 12), (255, 255, 255))
    bm = Image.new("L", border.size, 0)
    ImageDraw.Draw(bm).rounded_rectangle([0, 0, border.width - 1, border.height - 1], radius=radius + 6, fill=255)
    shadow = Image.new("RGBA", (border.width + 16, border.height + 16), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([8, 12, border.width + 8, border.height + 12], radius=radius + 6, fill=(60, 30, 20, 60))
    canvas.paste(shadow, (x - 8, y - 6), shadow)
    canvas.paste(border, (x - 6, y - 6), bm)
    canvas.paste(img, (x, y), m)


def build(slug, kind="email"):
    p = personas.get(slug)
    if not p:
        raise KeyError(slug)
    w, h = SIZES[kind]
    color = _hex(p["color"])
    canvas = Image.new("RGB", (w, h), CREAM)
    draw = ImageDraw.Draw(canvas)
    photos = banner_photos(slug)
    number = list(personas.PERSONAS).index(slug) + 1
    square = kind == "square"

    # photo: right side, full height, faded into the cream on its left edge
    photo_x = int(w * (0.44 if square else 0.42))
    if photos:
        canvas.paste(_photo(photos[0], (w - photo_x, h)), (photo_x, 0))
        _fade(canvas, photo_x, int(w * 0.16))
    draw = ImageDraw.Draw(canvas)

    m = 44 if not square else 52
    # logo + tagline
    logo = _logo(190 if not square else 210)
    y = m
    if logo:
        canvas.paste(logo, (m, y), logo)
        y += logo.height + 6
    draw.text((m + 2, y), TAGLINE, font=_font("segoeui.ttf", 19 if not square else 22), fill=(120, 90, 96))

    # persona tag, top right
    tag = f"{number}. {p['label']}"
    tf = _font("segoeuib.ttf", 21 if not square else 25)
    tw = draw.textlength(tag, font=tf)
    pad = 16
    tx1, ty0 = w - m + 10, m - 6
    tx0 = tx1 - tw - 2 * pad
    draw.rounded_rectangle([tx0, ty0, tx1, ty0 + tf.size + 18], radius=8, fill=color)
    draw.text((tx0 + pad, ty0 + 6), tag, font=tf, fill=(255, 255, 255))

    # headline: as large as fits between the tagline and the featured pack
    size = 150 if not square else 210
    ty = h - size - (40 if not square else 56)
    text_w = photo_x - m - 24
    head = HEADLINES.get(slug) or p["headline"]
    hy = y + (40 if not square else 70)
    fs = 62 if not square else 80
    while True:
        font, lines = _fit(draw, head, "georgiab.ttf", fs, text_w, 4 if square else 3)
        if len(lines) * font.size * 1.14 <= ty - hy - 24 or fs <= 30:
            break
        fs -= 2
    for line in lines:
        draw.text((m, hy), line, font=font, fill=INK)
        hy += int(font.size * 1.14)

    # featured pack + its name, bottom left
    pick = photos[1] if len(photos) > 1 else (photos[0] if photos else None)
    if pick:
        _thumb(canvas, pick, m + 4, ty, size)
        name = caption(pick).replace(" g)", " g)").replace(" kg)", " kg)")
        cf = _font("segoeuib.ttf", 21 if not square else 26)
        cx = m + size + 26
        cy = ty + size - (78 if not square else 96)
        if name:
            nfont, nlines = _fit(draw, name, "segoeuib.ttf", cf.size, photo_x - cx - 10, 2)
            for line in nlines:
                draw.text((cx, cy), line, font=nfont, fill=INK)
                cy += int(nfont.size * 1.25)
        draw.text((cx, cy + 6), "delightfoods.com", font=_font("segoeui.ttf", cf.size - 2), fill=color)

    BANNER_DIR.mkdir(parents=True, exist_ok=True)
    out = path_for(slug, kind)
    canvas.save(out, "JPEG", quality=88, optimize=True, progressive=True)
    return out


def banner(slug, kind="email"):
    """Path of the banner, built if missing or older than the catalogue."""
    out = path_for(slug, kind)
    stale = not out.exists() or (config.CATALOG_FILE.exists() and
                                 out.stat().st_mtime < config.CATALOG_FILE.stat().st_mtime - 7 * 86400)
    return build(slug, kind) if stale else out


def build_all():
    done = []
    for slug in personas.PERSONAS:
        for kind in SIZES:
            done.append(build(slug, kind))
    return done


if __name__ == "__main__":
    for path in build_all():
        print(path)
