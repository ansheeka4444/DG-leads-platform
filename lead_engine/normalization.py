import re
from urllib.parse import urlparse


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip()


def normalize_email(value: str) -> str:
    value = (value or "").strip().lower()
    value = value.removeprefix("mailto:").split("?")[0]
    return value if re.fullmatch(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", value, re.I) else ""


def normalize_phone(value: str, default_region: str = "IN") -> str:
    value = (value or "").strip()
    if not value:
        return ""
    try:
        import phonenumbers
        parsed = phonenumbers.parse(value, default_region)
        if phonenumbers.is_possible_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        pass
    digits = re.sub(r"\D", "", value)
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        return "+91" + digits[1:]
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return ""


def normalize_website(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    elif not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ""
        return parsed.scheme + "://" + parsed.netloc.lower()
    except Exception:
        return ""
