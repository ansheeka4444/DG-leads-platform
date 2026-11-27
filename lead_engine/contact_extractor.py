import re
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from .normalization import normalize_email, normalize_phone, normalize_text

EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)
PHONE_RE = re.compile(r"(?:\+?\d[\d\s()./-]{7,}\d)")
CONTACT_HINTS = ("contact", "about", "location", "reach", "support", "enquiry", "inquiry", "connect", "store", "branch")


def extract_contacts(html: str, page_url: str = "") -> dict:
    soup = BeautifulSoup(html or "", "html.parser")
    emails, phones, social, contact_links, addresses = set(), set(), set(), set(), set()

    for node in soup.select("a[href]"):
        href = (node.get("href") or "").strip()
        text = normalize_text(node.get_text(" ", strip=True))
        if href.lower().startswith("mailto:"):
            email = normalize_email(href)
            if email:
                emails.add(email)
        elif href.lower().startswith("tel:"):
            phone = normalize_phone(href[4:])
            if phone:
                phones.add(phone)
        elif href:
            absolute = urljoin(page_url, href)
            lower = (href + " " + text).lower()
            if any(domain in lower for domain in ("linkedin.com", "facebook.com", "instagram.com", "youtube.com", "twitter.com", "x.com")):
                social.add(absolute)
            elif any(hint in lower for hint in CONTACT_HINTS):
                contact_links.add(absolute)

    text = soup.get_text(" ", strip=True)
    for match in EMAIL_RE.findall(text):
        email = normalize_email(match)
        if email and not email.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            emails.add(email)
    for match in PHONE_RE.findall(text):
        phone = normalize_phone(match)
        if phone:
            phones.add(phone)

    # Extract postal address from Schema.org JSON-LD.
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            import json
            data = json.loads(script.string or script.get_text())
            stack = data if isinstance(data, list) else [data]
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    if "address" in item:
                        addr = item["address"]
                        if isinstance(addr, dict):
                            meaningful_fields = (
                                "streetAddress",
                                "addressLocality",
                                "addressRegion",
                                "postalCode",
                            )
                            parts = [
                                str(addr.get(k, "")).strip()
                                for k in meaningful_fields
                                if addr.get(k)
                            ]

                            country = str(addr.get("addressCountry", "")).strip()
                            if parts:
                                if country:
                                    parts.append(country)
                                value = normalize_text(", ".join(parts))
                                if value:
                                    addresses.add(value)

                        elif isinstance(addr, str) and addr.strip():
                            value = normalize_text(addr)
                            if len(value) >= 10 and any(ch.isdigit() for ch in value):
                                addresses.add(value)
                    stack.extend(v for v in item.values() if isinstance(v, (dict, list)))
                elif isinstance(item, list):
                    stack.extend(item)
        except Exception:
            continue

    return {
        "emails": sorted(emails),
        "phones": sorted(phones),
        "social_links": sorted(social),
        "contact_links": sorted(contact_links),
        "addresses": sorted(addresses),
    }
