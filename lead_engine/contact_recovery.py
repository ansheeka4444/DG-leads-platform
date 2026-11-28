
import re
import time
import requests
import phonenumbers

from bs4 import BeautifulSoup
from .contact_extractor import extract_contacts
from .scoring import find_web_signals
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser


USER_AGENT = "DhampurGreenLeadBot/1.0"
REQUEST_TIMEOUT = 15
MAX_PAGES_PER_SITE = 5
REQUEST_DELAY = 1.5
MAX_SCRIPT_SIZE = 2_000_000

EMAIL_REGEX = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)

PHONE_REGEX = re.compile(
    r"(?<!\w)\+?\d[\d\s().-]{6,20}\d(?!\w)"
)

CONTACT_KEYWORDS = (
    "contact", "about", "reach", "support",
    "enquiry", "inquiry", "location"
)

STATUS_PRIORITY = {
    "REJECTED": 0,
    "REVIEW_REQUIRED": 1,
    "FOUND": 2
}


def empty_result(status):
    return {
        "emails": [],
        "phones": [],
        "found_contacts": [],
        "review_required": [],
        "rejected_contacts": [],
        "contacts": [],
        "addresses": [],
        "social_links": [],
        "whatsapp": [],
        "web_signals": [],
        "pages_crawled": [],
        "status": status
    }


def normalize_url(url):
    if not url:
        return ""

    url = url.strip()

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""

    return url


def get_robots_parser(base_url):
    parsed = urlparse(base_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    parser = RobotFileParser()
    parser.set_url(robots_url)

    try:
        response = requests.get(
            robots_url,
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT
        )

        if response.status_code == 200:
            parser.parse(response.text.splitlines())

        elif response.status_code == 404:
            parser.parse([])

        else:
            parser.parse(["User-agent: *", "Disallow: /"])

    except requests.RequestException:
        parser.parse(["User-agent: *", "Disallow: /"])

    return parser


def get_allowed_pages(base_url, soup, robots):
    parsed_base = urlparse(base_url)
    candidates = [base_url]

    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href", "").strip()
        text = anchor.get_text(" ", strip=True).lower()

        combined = (href + " " + text).lower()

        if not any(keyword in combined for keyword in CONTACT_KEYWORDS):
            continue

        absolute_url = urljoin(base_url, href)
        parsed_url = urlparse(absolute_url)

        if parsed_url.scheme not in ("http", "https"):
            continue

        if parsed_url.netloc != parsed_base.netloc:
            continue

        if absolute_url not in candidates:
            candidates.append(absolute_url)

    allowed = []

    for url in candidates:
        if robots.can_fetch(USER_AGENT, url):
            allowed.append(url)

        if len(allowed) >= MAX_PAGES_PER_SITE:
            break

    return allowed


def get_context(text, start, end, radius=70):
    left = max(0, start - radius)
    right = min(len(text), end + radius)

    return re.sub(r"\s+", " ", text[left:right]).strip()


def classify_email(email, context, source_type):
    context_lower = context.lower()

    strong_patterns = [
        "contact_email",
        "support_email",
        "customer_care_email",
        "customer_support_email",
        "mailto:",
        "contact us",
        "email us",
        "customer support",
        "customer care",
        "enquiry email",
        "inquiry email"
    ]

    if any(pattern in context_lower for pattern in strong_patterns):
        return "FOUND"

    return "REVIEW_REQUIRED"


def is_suspicious_phone(phone):
    digits = re.sub(r"\D", "", phone)

    suspicious_numbers = {
        "0000000000",
        "1111111111",
        "9999999999",
        "1234567890"
    }

    if digits[-10:] in suspicious_numbers:
        return True

    if len(digits) >= 10 and len(set(digits[-10:])) == 1:
        return True

    return False


def classify_phone(phone, context):
    if is_suspicious_phone(phone):
        return "REJECTED"

    context_lower = context.lower()

    strong_patterns = [
        "contact_phone",
        "support_phone",
        "customer_care_phone",
        "telephone",
        "tel:",
        "phone number",
        "contact number",
        "mobile number",
        "customer care",
        "call us",
        "contact us"
    ]

    if any(pattern in context_lower for pattern in strong_patterns):
        return "FOUND"

    return "REVIEW_REQUIRED"


def extract_contacts_from_text(text, source_url, source_type):
    results = []

    if not text:
        return results

    # Extract emails
    for match in EMAIL_REGEX.finditer(text):
        email = match.group().strip(".,;:()[]{}<>").lower()

        if email.endswith((".png", ".jpg", ".jpeg", ".gif")):
            continue

        context = get_context(
            text, match.start(), match.end(), radius=180
        )

        status = classify_email(
            email,
            context,
            source_type
        )

        results.append({
            "type": "EMAIL",
            "value": email,
            "status": status,
            "source_url": source_url,
            "source_type": source_type,
            "context": context
        })

    # Extract phone numbers
    for match in PHONE_REGEX.finditer(text):
        raw_phone = match.group().strip()

        try:
            parsed = phonenumbers.parse(raw_phone, "IN")

            if not phonenumbers.is_valid_number(parsed):
                continue

            phone = phonenumbers.format_number(
                parsed,
                phonenumbers.PhoneNumberFormat.E164
            )

            context = get_context(
                text, match.start(), match.end()
            )

            status = classify_phone(phone, context)

            results.append({
                "type": "PHONE",
                "value": phone,
                "status": status,
                "source_url": source_url,
                "source_type": source_type,
                "context": context
            })

        except phonenumbers.NumberParseException:
            continue

    return results


def is_vendor_script(script_url):
    filename = urlparse(script_url).path.rsplit("/", 1)[-1].lower()

    vendor_patterns = (
        r"(^|[._-])jquery(?:[._-]|$)",
        r"(^|[._-])bootstrap(?:[._-]|$)",
        r"(^|[._-])popper(?:[._-]|$)",
        r"(^|[._-])fontawesome(?:[._-]|$)",
        r"(^|[._-])swiper(?:[._-]|$)",
        r"(^|[._-])slick(?:[._-]|$)",
    )

    return any(re.search(pattern, filename) for pattern in vendor_patterns)


def extract_contacts_from_scripts(soup, page_url, robots, script_urls_seen=None):
    results = []

    base_host = urlparse(page_url).netloc
    if script_urls_seen is None:
        script_urls_seen = set()

    max_scripts = 3

    for script in soup.find_all("script", src=True):
        if len(script_urls_seen) >= max_scripts:
            break

        script_url = urljoin(page_url, script["src"])
        parsed = urlparse(script_url)

        if is_vendor_script(script_url):
            continue

        if parsed.netloc != base_host:
            continue

        if parsed.scheme not in ("http", "https"):
            continue

        if script_url in script_urls_seen:
            continue

        if not robots.can_fetch(USER_AGENT, script_url):
            continue

        script_urls_seen.add(script_url)

        try:
            time.sleep(REQUEST_DELAY)

            response = requests.get(
                script_url,
                headers={"User-Agent": USER_AGENT},
                timeout=5,
                stream=True
            )

            response.raise_for_status()

            content = bytearray()

            for chunk in response.iter_content(chunk_size=8192):
                if not chunk:
                    continue

                content.extend(chunk)

                if len(content) > 500_000:
                    break

            if len(content) > 500_000:
                continue

            script_text = content.decode(
                response.encoding or "utf-8",
                errors="replace"
            )

            results.extend(
                extract_contacts_from_text(
                    script_text,
                    script_url,
                    "JAVASCRIPT"
                )
            )

        except requests.RequestException:
            continue

    return results

def extract_contact_links(soup, page_url):
    results = []

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        anchor_text = anchor.get_text(" ", strip=True)

        if href.lower().startswith("mailto:"):
            source_type = "MAILTO"

        elif href.lower().startswith("tel:"):
            source_type = "TEL"

        else:
            continue

        results.extend(
            extract_contacts_from_text(
                anchor_text + " " + href,
                page_url,
                source_type
            )
        )

    return results


def merge_contacts(contact_store, new_records):
    for record in new_records:
        key = (record["type"], record["value"])

        if key not in contact_store:
            contact_store[key] = {
                "type": record["type"],
                "value": record["value"],
                "status": record["status"],
                "sources": []
            }

        else:
            existing_status = contact_store[key]["status"]

            if (
                STATUS_PRIORITY[record["status"]]
                > STATUS_PRIORITY[existing_status]
            ):
                contact_store[key]["status"] = record["status"]

        source = {
            "url": record["source_url"],
            "type": record["source_type"],
            "status": record["status"],
            "context": record["context"]
        }

        if source not in contact_store[key]["sources"]:
            contact_store[key]["sources"].append(source)


def crawl_website(website):
    website = normalize_url(website)

    if not website:
        return empty_result("INVALID_WEBSITE")

    robots = get_robots_parser(website)

    if not robots.can_fetch(USER_AGENT, website):
        return empty_result("BLOCKED_BY_ROBOTS")

    contact_store = {}
    crawled_pages = []
    addresses = set()
    social_links = set()
    whatsapp = set()
    page_texts = []

    try:
        first_response = requests.get(
            website,
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT
        )

        first_response.raise_for_status()

        if "text/html" not in first_response.headers.get(
            "Content-Type", ""
        ).lower():
            return empty_result("NOT_HTML")

        first_soup = BeautifulSoup(
            first_response.text,
            "html.parser"
        )

        pages = get_allowed_pages(
            website,
            first_soup,
            robots
        )

    except requests.RequestException as exc:
        return empty_result(
            f"WEBSITE_ERROR: {type(exc).__name__}"
        )

    script_urls_seen = set()

    for index, page_url in enumerate(pages):

        if index > 0:
            time.sleep(REQUEST_DELAY)

        try:
            if page_url == website:
                response = first_response
            else:
                response = requests.get(
                    page_url,
                    headers={"User-Agent": USER_AGENT},
                    timeout=REQUEST_TIMEOUT
                )
                response.raise_for_status()

            if "text/html" not in response.headers.get(
                "Content-Type", ""
            ).lower():
                continue

            soup = BeautifulSoup(
                response.text,
                "html.parser"
            )

            # Extract business metadata (address and social links)
            metadata = extract_contacts(
                response.text,
                response.url or page_url
            )

            addresses.update(metadata.get("addresses", []))
            social_links.update(metadata.get("social_links", []))
            whatsapp.update(metadata.get("whatsapp", []))

            # 1. Extract visible HTML contacts
            text = soup.get_text(" ", strip=True)
            page_texts.append(text[:20000])

            html_records = extract_contacts_from_text(
                text,
                page_url,
                "HTML"
            )

            merge_contacts(contact_store, html_records)

            # 2. Extract JavaScript contacts
            script_records = extract_contacts_from_scripts(
                soup,
                page_url,
                robots,
                script_urls_seen
            )

            merge_contacts(contact_store, script_records)

            # 3. Extract mailto and tel links
            link_records = extract_contact_links(
                soup,
                page_url
            )

            merge_contacts(contact_store, link_records)

            crawled_pages.append(page_url)

        except requests.RequestException:
            continue

    contacts = list(contact_store.values())

    found_contacts = [
        item for item in contacts
        if item["status"] == "FOUND"
    ]

    review_contacts = [
        item for item in contacts
        if item["status"] == "REVIEW_REQUIRED"
    ]

    rejected_contacts = [
        item for item in contacts
        if item["status"] == "REJECTED"
    ]

    # Only FOUND contacts enter confirmed lists
    emails = sorted(
        item["value"]
        for item in found_contacts
        if item["type"] == "EMAIL"
    )

    phones = sorted(
        item["value"]
        for item in found_contacts
        if item["type"] == "PHONE"
    )

    return {
        "emails": emails,
        "phones": phones,
        "found_contacts": found_contacts,
        "review_required": review_contacts,
        "rejected_contacts": rejected_contacts,
        "contacts": contacts,
        "addresses": sorted(addresses),
        "social_links": sorted(social_links),
        "whatsapp": sorted(whatsapp),
        # Sugar-based products (and Dhampur mentions) named on the website.
        "web_signals": find_web_signals(" ".join(page_texts)),
        "pages_crawled": crawled_pages,
        "status": (
            "SUCCESS" if crawled_pages
            else "NO_PAGES_CRAWLED"
        )
    }


def print_contact_group(title, contacts):
    print(f"\n========== {title} ({len(contacts)}) ==========")

    if not contacts:
        print("No contacts in this category.")
        return

    for contact in contacts:
        print("\nType:", contact["type"])
        print("Value:", contact["value"])
        print("Status:", contact["status"])

        for source in contact["sources"]:
            print("Source URL:", source["url"])
            print("Source Type:", source["type"])
            print("Source Status:", source["status"])
            print("Context:", source["context"])


if __name__ == "__main__":
    test_website = input("Enter business website: ").strip()

    result = crawl_website(test_website)

    print("\n========== CONTACT RECOVERY ==========")
    print("Status:", result["status"])

    print("\nConfirmed Emails:", result["emails"])
    print("Confirmed Phones:", result["phones"])

    print_contact_group(
        "FOUND CONTACTS",
        result["found_contacts"]
    )

    print_contact_group(
        "REVIEW REQUIRED",
        result["review_required"]
    )

    print_contact_group(
        "REJECTED CONTACTS",
        result["rejected_contacts"]
    )

    print("\nPages crawled:", result["pages_crawled"])
