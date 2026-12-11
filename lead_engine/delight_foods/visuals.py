"""
Persona banners for Delight Foods emails and WhatsApp: the persona's colour, label and
headline next to a collage of its real products (photos from delightfoods.com).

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
    "corporate-gifting": ["Dry-Fruit-Sohan-Halwa-400g-lifestyle1..webp", "Kesar-Angoori-Petha-350g-Lifestyle-Images-4.webp", "Mawa-burfi-350g-lifestyle-Images-4.webp"],
    "weddings-events": ["Kesar-Angoori-Petha-350g-Lifestyle-Images-4.webp", "Dry-Fruit-Sohan-Halwa-400g-lifestyle1..webp", "pomelli_photoshoot_image_1_1_0813.webp"],
    "hotels-restaurants": ["pomelli_photoshoot_image_1_1_0625_12.webp", "pomelli_photoshoot_image_1_1_0813.webp", "Manathakkali-keerai-Thokku-300gm-Lifestyle-5.webp"],
    "retail-partners": ["pomelli_photoshoot_image_1_1_0625_10.webp", "pomelli_photoshoot_image_1_1_1113_1.webp", "pomelli_photoshoot_image_1_1_0616.webp"],
    "ghar-ka-swaad": ["pomelli_photoshoot_image_1_1_1130.webp", "Bikaneri-Bhujia-800gm-Lifestyle-4.webp", "Bhakarwadi-300g-lifestyle-images-4.webp"],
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


def build(slug, kind="email"):
    p = personas.get(slug)
    if not p:
        raise KeyError(slug)
    w, h = SIZES[kind]
    color = _hex(p["color"])
    deep = tuple(int(c * 0.78) for c in color)
    cream = (255, 248, 241)
    canvas = Image.new("RGB", (w, h), cream)
    draw = ImageDraw.Draw(canvas)
    photos = banner_photos(slug)
    points = POINTS.get(slug) or []
    cta = CTA["b2b" if p["type"] == "b2b" else "b2c"]

    if kind == "email":
        panel_w = int(w * 0.47)
        draw.rectangle([0, 0, panel_w, h], fill=color)
        draw.rectangle([0, h - 6, panel_w, h], fill=deep)
        _paste_photos(canvas, photos, (panel_w + 8, 8, w - 8, h - 8))
        x, y, text_w = 52, 44, panel_w - 92
        label_size, head_size, head_lines, point_size, cta_size, logo_w = 22, 48, 3, 22, 21, 104
    else:
        photo_h = int(h * 0.50)
        _paste_photos(canvas, photos, (8, 8, w - 8, photo_h))
        draw.rectangle([0, photo_h + 8, w, h], fill=color)
        x, y, text_w = 60, photo_h + 48, w - 120
        label_size, head_size, head_lines, point_size, cta_size, logo_w = 24, 56, 2, 26, 26, 120

    white = (255, 255, 255)
    draw.text((x, y), p["label"].upper(), font=_font("segoeuib.ttf", label_size), fill=(255, 232, 214))
    y += int(label_size * 1.9)
    font, lines = _fit(draw, p["headline"], "georgiab.ttf", head_size, text_w, head_lines)
    for line in lines:
        draw.text((x, y), line, font=font, fill=white)
        y += int(font.size * 1.16)
    y += int(point_size * 0.8)
    pf = _font("segoeui.ttf", point_size)
    for line in points:
        r = point_size // 4
        cy = y + point_size // 2 + 3
        draw.ellipse([x, cy - r, x + 2 * r, cy + r], fill=(255, 214, 150))
        draw.text((x + 2 * r + 12, y), line, font=pf, fill=white)
        y += int(point_size * 1.55)
    y += int(point_size * 0.6)
    _cta(draw, x, y, cta, deep, cta_size)

    # footer: logo chip + website
    logo = _logo(logo_w)
    if logo:
        chip = Image.new("RGBA", (logo.width + 20, logo.height + 14), (255, 255, 255, 255))
        chip.paste(logo, (10, 7), logo)
        fx = w - chip.width - 28 if kind == "square" else x
        fy = h - chip.height - 26
        canvas.paste(chip, (fx, fy), chip)
        if kind == "email":
            draw.text((fx + chip.width + 16, fy + chip.height // 2 - 14), "delightfoods.com",
                      font=_font("segoeuib.ttf", 22), fill=white)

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
