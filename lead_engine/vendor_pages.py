"""
Purchase-team contacts from big buyers' own websites.

Big companies answer customer-care mail with a ticket; the people who buy
sugar and jaggery are reached through the procurement side of their website:
"Vendor registration", "Become a supplier", "Procurement", "Sourcing",
"Business enquiry" pages. For every big buyer with a website this:

  1. reads the home page (and /contact) and follows links whose text or URL
     mentions vendor / supplier / procurement / purchase / sourcing / business
     enquiry / partner / trade / distributor (at most MAX_PAGES per site)
  2. collects e-mail addresses on those pages and keeps the purchase-side
     ones (purchase@, procurement@, vendor@, sourcing@, scm@, buyer@ ...)
  3. records supplier-portal / vendor-registration links

The best purchase e-mail replaces a customer-care address on the lead (the
care address stays in the notes); the portal link goes to the notes so the
team can register Dhampur Green as a supplier. robots.txt is respected, one
request per site at a time, with a real delay.

    python -m lead_engine.vendor_pages               # big buyers
    python -m lead_engine.vendor_pages --dry-run
"""

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import requests

from .lead_quality import email_desk
from .size import BIG_MIN_FIT, BIG_THRESHOLD
from .storage import get_connection, init_storage

UA = "Mozilla/5.0 (compatible; DhampurGreenLeadBot/1.0; +https://dhampurgreen.com)"
TIMEOUT = 20
MAX_PAGES = 6
DELAY = 1.0
LINK_WORDS = re.compile(r"vendor|supplier|procure|purchas|sourcing|business[\s_-]*enquir|business[\s_-]*inquir|"
                        r"partner|trade|distribut|b2b|institutional|bulk|contact", re.I)
PORTAL_WORDS = re.compile(r"vendor[\s_-]*(registration|portal|onboard|enrol)|supplier[\s_-]*(registration|portal|"
                          r"onboard|enrol)|become[\s_-]*a[\s_-]*(supplier|vendor)|procurement[\s_-]*portal",
                          re.I)
PURCHASE_EMAIL = re.compile(r"^(purchase|purchases|purchasing|procurement|proc|vendor|vendors|supplier|suppliers|"
                            r"sourcing|scm|supplychain|supply|buyer|buying|materials|commercial|rm\.?purchase|"
                            r"business|b2b|institutional|sales\.?b2b|trade|partnership|partners|bd|"
                            r"businessdevelopment)[\w.+-]*@", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
HREF_RE = re.compile(r"""<a\b[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.I | re.S)


def _get(session, url, robots):
    if robots is not None and not robots.can_fetch(UA, url):
        return None
    try:
        r = session.get(url, timeout=TIMEOUT, headers={"User-Agent": UA})
    except requests.RequestException:
        return None
    if r.status_code != 200 or "html" not in r.headers.get("content-type", "html"):
        return None
    return r.text[:600_000]


def _robots(base):
    rp = robotparser.RobotFileParser()
    try:
        r = requests.get(urljoin(base, "/robots.txt"), timeout=10, headers={"User-Agent": UA})
        rp.parse(r.text.splitlines() if r.status_code == 200 else [])
    except requests.RequestException:
        rp.parse([])
    return rp


def _same_site(url, base_host):
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return host == base_host or host.endswith("." + base_host)


def scan_site(website):
    """-> {'emails': [...purchase-side first], 'portals': [...], 'pages': n}."""
    if not website:
        return {"emails": [], "portals": [], "pages": 0}
    base = website if website.startswith("http") else f"https://{website}"
    host = urlparse(base).netloc.lower().removeprefix("www.")
    robots = _robots(base)
    session = requests.Session()
    queue, seen, emails, portals, pages = [base, urljoin(base, "/contact"), urljoin(base, "/contact-us")], set(), {}, set(), 0
    while queue and pages < MAX_PAGES:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        html_text = _get(session, url, robots)
        time.sleep(DELAY)
        if not html_text:
            continue
        pages += 1
        for address in EMAIL_RE.findall(html_text):
            address = address.strip(".").lower()
            if address.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")):
                continue
            emails.setdefault(address, url)
        for href, text in HREF_RE.findall(html_text):
            label = re.sub(r"<[^>]+>", " ", text)
            target = urljoin(url, href.strip())
            if target.startswith("mailto:"):
                emails.setdefault(target[7:].split("?")[0].lower(), url)
                continue
            host_t = urlparse(target).netloc.lower()
            social = re.search(r"instagram|facebook|twitter|x\.com|linkedin|youtube|press|news|media", target, re.I)
            if not social and (PORTAL_WORDS.search(label) or PORTAL_WORDS.search(urlparse(target).path)
                               or host_t.endswith(("ariba.com", "coupahost.com"))):
                portals.add(target)
            if _same_site(target, host) and (LINK_WORDS.search(label) or LINK_WORDS.search(target)) and target not in seen:
                queue.append(target)
    purchase = [a for a in emails if PURCHASE_EMAIL.match(a)]
    other = [a for a in emails if a not in purchase]
    return {"emails": purchase + other, "purchase_emails": purchase, "portals": sorted(portals)[:5], "pages": pages}


def targets(con):
    return con.execute(
        f"SELECT id, business_name, website, email, notes FROM contact_recovery "
        f"WHERE COALESCE(archived, 0) = 0 AND COALESCE(website, '') <> '' "
        f"AND COALESCE(size_score, 0) >= {BIG_THRESHOLD} AND COALESCE(buyer_fit_score, 0) >= {BIG_MIN_FIT} "
        f"AND COALESCE(notes, '') NOT LIKE '%[vendor-pages checked]%' "
        f"ORDER BY (source_name = 'Big buyers list') DESC, size_score DESC").fetchall()


def _site_key(website):
    return urlparse(website if "://" in website else f"https://{website}").netloc.lower().removeprefix("www.")


def run(dry_run=False, workers=6, limit=None):
    init_storage()
    with get_connection() as con:
        rows = [dict(r) for r in targets(con)]
    stats = {"sites": len(rows), "purchase_emails": 0, "portals": 0, "replaced_care_desk": 0, "found": []}

    sites = {}
    for row in rows:  # one visit per website; branches of a chain share it
        sites.setdefault(_site_key(row["website"]), row["website"])
    if limit:
        sites = dict(list(sites.items())[:limit])
        rows = [r for r in rows if _site_key(r["website"]) in sites]
    stats["sites"] = len(sites)
    with ThreadPoolExecutor(workers) as pool:
        scanned = dict(zip(sites, pool.map(scan_site, sites.values())))
    results = [(row, scanned[_site_key(row["website"])]) for row in rows]
    with get_connection() as con:
        for row, found in results:
            purchase = found["purchase_emails"]
            note_bits = []
            if purchase:
                stats["purchase_emails"] += 1
                note_bits.append("Purchase / vendor e-mail(s) on website: " + ", ".join(purchase[:3]))
            if found["portals"]:
                stats["portals"] += 1
                note_bits.append("Supplier / vendor registration: " + " ; ".join(found["portals"][:2]))
            current = (row["email"] or "").lower()
            replace = bool(purchase) and (not current or email_desk(current) == "wrong_desk")
            if replace:
                stats["replaced_care_desk"] += 1
                note_bits.append(f"Customer-care address kept for reference: {current}" if current else "")
            if purchase or found["portals"]:
                stats["found"].append({"lead": row["business_name"], "purchase": purchase[:3], "portals": found["portals"][:2],
                                       "pages": found["pages"], "email_now": purchase[0] if replace else current})
            if dry_run:
                continue
            notes = (row["notes"] or "").strip()
            addition = " | ".join(b for b in note_bits if b)
            notes = f"{notes}\n{addition}".strip() if addition else notes
            con.execute("UPDATE contact_recovery SET notes = ?, email = ? WHERE id = ?",
                        (f"{notes}\n[vendor-pages checked]".strip()[:4000], purchase[0] if replace else row["email"],
                         row["id"]))
        if not dry_run:
            con.commit()
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Purchase-team e-mails and supplier portals on big buyers' websites")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    print(json.dumps(run(dry_run=args.dry_run, limit=args.limit), indent=1, ensure_ascii=False))
