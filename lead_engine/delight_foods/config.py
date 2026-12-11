"""Delight Foods settings. Everything can be overridden with DELIGHT_* keys in .env."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = Path(os.getenv("DELIGHT_DATA_DIR", PROJECT_ROOT / "data" / "delight"))
CATALOG_FILE = DATA_DIR / "catalog.json"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def db_path():
    return Path(os.getenv("DELIGHT_DB_PATH", PROJECT_ROOT / "delight.db"))


STORE_URL = "https://www.delightfoods.com"
BRAND = "Delight Foods"
LOGO_URL = "https://www.delightfoods.com/cdn/shop/files/delightfoods_logo.webp?v=1778316092&width=320"


def phone():
    """Both sales numbers, as shown in emails, WhatsApp texts and posts."""
    return os.getenv("DELIGHT_PHONE", "+91 96508 94449 / +91 98183 62962").strip()


def phone_primary():
    """One number, for tel: links and structured data."""
    return phone().split("/")[0].strip()


def whatsapp_number():
    """Digits only, for wa.me links (first sales number)."""
    return "".join(ch for ch in os.getenv("DELIGHT_WHATSAPP", "919650894449") if ch.isdigit())


def email():
    return os.getenv("DELIGHT_EMAIL", "support@delightfoods.com").strip()


def public_url():
    """Fixed public address of the landing pages, e.g. https://go.delightfoods.com.
    Empty = links are made relative to whoever is serving the page."""
    return os.getenv("DELIGHT_PUBLIC_URL", "").strip().rstrip("/")


SOCIAL = {
    "instagram": "https://www.instagram.com/delightfoodsin/",
    "facebook": "https://www.facebook.com/DelightFoodsIndia",
    "youtube": "https://www.youtube.com/@delightfoods3735",
}

# Facts from delightfoods.com (home page, shipping policy), used on every page.
TRUST = ["Pan-India delivery", "Cash on delivery", "Free delivery above ₹499", "Packed fresh to order"]
