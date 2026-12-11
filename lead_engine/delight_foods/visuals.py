"""
Persona banners for Delight Foods emails and WhatsApp: the persona's colour, label and
headline next to a collage of its real products (photos from delightfoods.com).

    banner(slug, "email")    1200 x 630 JPEG (email header, Facebook / LinkedIn link image)
    banner(slug, "square")   1080 x 1080 JPEG (WhatsApp, Instagram)

Files are cached in data/delight/banners/ and rebuilt when the catalogue changes.
python -m lead_engine.delight_foods.visuals      build every banner now
"""

import io
import textwrap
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
    key = IMG_CACHE / (str(abs(hash(url.split("?")[0])))[:16] + ".jpg")
    if not key.exists():
        r = requests.get(catalog.image_url(url, 900), timeout=30, headers={"User-Agent": "DelightFoodsBanner/1.0"})
        r.raise_for_status()
        Image.open(io.BytesIO(r.content)).convert("RGB").save(key, "JPEG", quality=90)
    return ImageOps.fit(Image.open(key).convert("RGB"), size, Image.LANCZOS)


def _logo(width):
    try:
        r = requests.get(config.LOGO_URL, timeout=20)
        logo = Image.open(io.BytesIO(r.content)).convert("RGBA")
        return logo.resize((width, int(logo.height * width / logo.width)), Image.LANCZOS)
    except Exception:
        return None


_CLEAN = ("lifestyle", "photoshoot")


def clean_photo(product):
    """A plain styled photo of the product. The store's first image is often an infographic
    with printed claims ("Rich in fibre", "Wholesome"), which must not go into our messages."""
    return next((u for u in product.get("images", []) if any(k in u.lower() for k in _CLEAN)), None)


def banner_picks(slug, n=3):
    picks = [x for x in personas.products_for(slug, 40)
             if x.get("vendor") != "Dhampur Green" and clean_photo(x)]
    return picks[:n]


def _hex(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def path_for(slug, kind="email"):
    return BANNER_DIR / f"{slug}_{kind}.jpg"


def build(slug, kind="email"):
    p = personas.get(slug)
    if not p:
        raise KeyError(slug)
    w, h = SIZES[kind]
    color = _hex(p["color"])
    canvas = Image.new("RGB", (w, h), (255, 248, 241))
    draw = ImageDraw.Draw(canvas)
    picks = banner_picks(slug, 3)

    if kind == "email":
        panel_w = int(w * 0.46)
        draw.rectangle([0, 0, panel_w, h], fill=color)
        # collage: one big photo + two stacked
        x0 = panel_w
        if picks:
            big_w = int((w - x0) * 0.62) if len(picks) > 1 else w - x0
            canvas.paste(_photo(clean_photo(picks[0]), (big_w, h)), (x0, 0))
            for i, item in enumerate(picks[1:3]):
                canvas.paste(_photo(clean_photo(item), (w - x0 - big_w, h // 2)), (x0 + big_w, i * (h // 2)))
        text_x, text_y, text_w = 56, 70, panel_w - 100
        head_size, wrap = 54, 16
    else:
        band_h = int(h * 0.42)
        if picks:
            cell = w // max(1, len(picks))
            for i, item in enumerate(picks):
                canvas.paste(_photo(clean_photo(item), (cell, h - band_h)), (i * cell, 0))
        draw.rectangle([0, h - band_h, w, h], fill=color)
        text_x, text_y, text_w = 64, h - band_h + 54, w - 128
        head_size, wrap = 64, 22

    white = (255, 255, 255)
    draw.text((text_x, text_y), p["label"].upper(), font=_font("segoeuib.ttf", 26), fill=(255, 235, 245))
    y = text_y + 48
    for line in textwrap.wrap(p["headline"], wrap):
        draw.text((text_x, y), line, font=_font("georgiab.ttf", head_size), fill=white)
        y += int(head_size * 1.18)
    y += 14
    sub = "Delivered fresh across India · Free delivery above ₹499" if p["type"] == "b2c" \
        else "Trade pricing · Bulk packs · Free tasting box"
    for line in textwrap.wrap(sub, 38 if kind == "email" else 60):
        draw.text((text_x, y), line, font=_font("segoeui.ttf", 26), fill=(255, 240, 246))
        y += 36
    # footer: logo chip + site
    logo = _logo(120)
    if logo:
        chip = Image.new("RGBA", (logo.width + 24, logo.height + 16), (255, 255, 255, 255))
        chip.paste(logo, (12, 8), logo)
        foot_y = h - chip.height - 36
        canvas.paste(chip, (text_x, foot_y), chip)
        draw.text((text_x + chip.width + 18, foot_y + chip.height // 2 - 17), "delightfoods.com",
                  font=_font("segoeuib.ttf", 26), fill=white)
    else:
        draw.text((text_x, h - 80), "Delight Foods · delightfoods.com", font=_font("segoeuib.ttf", 28), fill=white)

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
