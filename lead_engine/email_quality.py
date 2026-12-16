"""
Email quality check before sending: fewer bounces, better sender reputation.

Bounces hurt Gmail's trust in the sending mailboxes (care@, horeca@, ...),
which pushes even good emails into spam. Before an address is emailed:

  1. Typos are fixed       gamil.com -> gmail.com, yahooo -> yahoo, .con -> .com
  2. Junk is skipped       noreply@, example.com, image file names, placeholders
  3. Dead domains skipped  the domain has no mail server (DNS MX record), e.g. a
                           shop whose website and email were shut down
  4. Bounced before        handled by campaigns (never retried)
  5. Website gone          (campaigns only, check_web=True) a company domain whose
                           website no longer exists or answers. Past sends: about half
                           of such addresses bounced, against 1 in 10 overall. An
                           address that was emailed before without bouncing is kept.

DNS and website answers are cached for 30 days (email_domains table).

    python -m lead_engine.email_quality     # check every lead email, fix typos
"""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .storage import get_connection, init_storage

CACHE_DAYS = 30
EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,}$")

DOMAIN_TYPOS = {
    "gamil.com": "gmail.com", "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gmal.com": "gmail.com",
    "gnail.com": "gmail.com", "gmaill.com": "gmail.com", "gmail.co": "gmail.com", "gmail.con": "gmail.com",
    "gmail.in": "gmail.com", "gmail.om": "gmail.com", "gmaii.com": "gmail.com", "g.mail.com": "gmail.com",
    "yahoo.con": "yahoo.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "yhoo.com": "yahoo.com",
    "yahoo.co": "yahoo.com", "yahoo.co.inn": "yahoo.co.in", "ymail.con": "ymail.com",
    "hotmial.com": "hotmail.com", "hotmail.con": "hotmail.com", "hotmai.com": "hotmail.com",
    "outlok.com": "outlook.com", "outlook.con": "outlook.com",
    "rediffmial.com": "rediffmail.com", "redifmail.com": "rediffmail.com", "rediffmail.con": "rediffmail.com",
    "rediff.com": "rediffmail.com",
}
JUNK_LOCAL = re.compile(r"^(no-?reply|do-?not-?reply|donotreply|mailer-daemon|postmaster|bounce|test|example|"
                        r"your(name|email)?|email|name|user|abc|xyz|demo|sample|admin@admin)$")
JUNK_DOMAINS = {
    "example.com", "example.in", "domain.com", "email.com", "yourdomain.com", "test.com", "sentry.io",
    "sentry.wixpress.com", "wixpress.com", "godaddy.com", "mysite.com", "website.com", "company.com",
}
GMAIL_LOCAL = re.compile(r"^[a-z0-9]{6,30}$")
FILE_SUFFIX = re.compile(r"\.(png|jpe?g|gif|webp|svg|css|js)$")


def normalise(address):
    """Lower-case, trim, fix common domain typos. Returns (address, fixed?)."""
    value = (address or "").strip().strip(".,;:<>").lower()
    if "@" not in value:
        return value, False
    local, domain = value.rsplit("@", 1)
    if domain.endswith(".con"):
        domain = domain[:-4] + ".com"
    fixed = DOMAIN_TYPOS.get(domain, domain)
    new = f"{local}@{fixed}"
    return new, new != value


def junk_reason(address):
    if not EMAIL_RE.match(address or ""):
        return "not a valid email address"
    local, domain = address.rsplit("@", 1)
    if FILE_SUFFIX.search(address):
        return "an image / file name picked up from a website"
    if domain in JUNK_DOMAINS or domain.endswith(".wixpress.com"):
        return "a placeholder or website-builder address"
    if JUNK_LOCAL.match(local):
        return "a no-reply / placeholder address"
    if domain == "gmail.com" and not GMAIL_LOCAL.match(local.split("+")[0].replace(".", "")):
        return "not a possible Gmail address (only letters, digits and dots, 6-30 long)"
    return ""


def _lookup_mx(domain):
    """True = has a mail server, False = none, None = could not tell (network)."""
    import dns.exception
    import dns.resolver

    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=6)
        # A single "." record is the domain saying it accepts no mail.
        return any(str(a.exchange) != "." for a in answers)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return False
    except (dns.exception.Timeout, dns.exception.DNSException, OSError):
        return None


def _confirm_dead(domains):
    """Domains that two public DNS services also say have no mail server. One
    resolver's hiccup must never take a working address off a lead."""
    import dns.resolver

    def dead(domain):
        for server in ("8.8.8.8", "1.1.1.1"):
            resolver = dns.resolver.Resolver(configure=False)
            resolver.nameservers = [server]
            try:
                if any(str(a.exchange) != "." for a in resolver.resolve(domain, "MX", lifetime=8)):
                    return False
            except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
                continue
            except Exception:
                return False  # could not tell
        return True

    domains = sorted(set(domains))
    with ThreadPoolExecutor(max_workers=12) as pool:
        return {d for d, is_dead in zip(domains, pool.map(dead, domains)) if is_dead}


def confirm_dead(domains):
    """Re-check "no mail server" domains and correct the cache for the live ones."""
    domains = {d for d in domains if d}
    confirmed = _confirm_dead(domains)
    with get_connection() as con:
        _ensure_table(con)
        con.executemany("UPDATE email_domains SET has_mx = 1 WHERE domain = ?", [(d,) for d in domains - confirmed])
        con.commit()
    return confirmed


def _ensure_table(con):
    con.execute("CREATE TABLE IF NOT EXISTS email_domains (domain TEXT PRIMARY KEY, has_mx INTEGER, checked_at TEXT)")
    columns = {r[1] for r in con.execute("PRAGMA table_info(email_domains)")}
    for column in ("web_ok INTEGER", "web_checked_at TEXT"):
        if column.split()[0] not in columns:
            con.execute(f"ALTER TABLE email_domains ADD COLUMN {column}")


def domains_ok(domains):
    """{domain: True/False/None} using the cache, looking up new ones in parallel."""
    init_storage()
    domains = {d for d in domains if d}
    since = (datetime.now(timezone.utc) - timedelta(days=CACHE_DAYS)).isoformat()
    with get_connection() as con:
        _ensure_table(con)
        cached = {
            r["domain"]: (None if r["has_mx"] is None else bool(r["has_mx"]))
            for r in con.execute(
                f"SELECT domain, has_mx FROM email_domains WHERE checked_at >= ? AND domain IN "
                f"({','.join('?' for _ in domains) or 'NULL'})",
                (since, *domains),
            )
        }
    todo = sorted(domains - set(cached))
    if todo:
        with ThreadPoolExecutor(max_workers=16) as pool:
            found = dict(zip(todo, pool.map(_lookup_mx, todo)))
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as con:
            _ensure_table(con)
            con.executemany(
                "INSERT INTO email_domains (domain, has_mx, checked_at) VALUES (?, ?, ?) "
                "ON CONFLICT(domain) DO UPDATE SET has_mx = excluded.has_mx, checked_at = excluded.checked_at",
                [(d, None if v is None else int(v), now) for d, v in found.items() if v is not None],
            )
            con.commit()
        cached.update(found)
    return cached


def _internet_ok():
    """A website check is only trusted when this computer can reach the internet at all."""
    import requests

    for url in ("https://www.google.com", "https://www.cloudflare.com"):
        try:
            requests.head(url, timeout=6)
            return True
        except Exception:
            continue
    return False


def _lookup_web(domain):
    """True = the company website answers, False = gone (no DNS, refuses, or server error),
    None = could not tell."""
    import socket

    import requests

    hosts = [domain, f"www.{domain}"]
    if any(_resolves(h, socket) for h in hosts):
        for url in (f"https://{domain}", f"https://www.{domain}", f"http://www.{domain}", f"http://{domain}"):
            try:
                r = requests.get(url, timeout=8, allow_redirects=True, stream=True,
                                 headers={"User-Agent": "Mozilla/5.0"})
                r.close()
                if r.status_code < 500:
                    return True
            except (requests.exceptions.SSLError, requests.exceptions.ReadTimeout):
                return True  # a server is there: wrong certificate, or slow / blocks robots
            except Exception:
                continue
    # No working website. A paid, hosted mail service (Microsoft 365, Google Workspace, ...)
    # keeps its MX record only while the company keeps the account: mail is likely alive.
    return _hosted_mail(domain)


HOSTED_MAIL = ("outlook.com", "google.com", "googlemail.com", "zoho.com", "zoho.in", "cloudflare.net",
               "pphosted.com", "mimecast.com", "secureserver.net")


def _hosted_mail(domain):
    import dns.resolver

    try:
        exchanges = [str(a.exchange).rstrip(".").lower() for a in dns.resolver.resolve(domain, "MX", lifetime=6)]
    except Exception:
        return None  # could not tell: never hold back on a DNS hiccup
    return any(e == h or e.endswith("." + h) for e in exchanges for h in HOSTED_MAIL)


def _resolves(host, socket):
    try:
        socket.getaddrinfo(host, 443)
        return True
    except socket.gaierror:
        return False
    except OSError:
        return True  # could not tell: never count it as gone


def websites_ok(domains):
    """{domain: True/False/None} for company websites, cached like the MX answers."""
    from .scoring import FREE_MAIL_DOMAINS

    init_storage()
    domains = {d for d in domains if d and d not in FREE_MAIL_DOMAINS}
    if not domains:
        return {}
    since = (datetime.now(timezone.utc) - timedelta(days=CACHE_DAYS)).isoformat()
    with get_connection() as con:
        _ensure_table(con)
        cached = {
            r["domain"]: bool(r["web_ok"])
            for r in con.execute(
                f"SELECT domain, web_ok FROM email_domains WHERE web_ok IS NOT NULL AND web_checked_at >= ? "
                f"AND domain IN ({','.join('?' for _ in domains)})",
                (since, *domains),
            )
        }
    todo = sorted(domains - set(cached))
    if todo:
        if not _internet_ok():
            return cached  # offline: unknown domains are not held back
        with ThreadPoolExecutor(max_workers=24) as pool:
            found = dict(zip(todo, pool.map(_lookup_web, todo)))
        now = datetime.now(timezone.utc).isoformat()
        with get_connection() as con:
            _ensure_table(con)
            con.executemany(
                "INSERT INTO email_domains (domain, web_ok, web_checked_at) VALUES (?, ?, ?) "
                "ON CONFLICT(domain) DO UPDATE SET web_ok = excluded.web_ok, web_checked_at = excluded.web_checked_at",
                [(d, int(v), now) for d, v in found.items() if v is not None],
            )
            con.commit()
        cached.update(found)
    return cached


def _delivered_before(addresses):
    """Addresses that were emailed before and never bounced: proven to work."""
    if not addresses:
        return set()
    try:
        with get_connection() as con:
            sent = {r[0] for r in con.execute(
                "SELECT DISTINCT LOWER(TRIM(recipient)) FROM outreach_messages WHERE channel='EMAIL' AND status='SENT'")}
    except Exception:
        return set()
    return {a for a in addresses if a in sent}


def check_many(addresses, check_web=False):
    """address -> (send_to or '', reason_if_skipped). One DNS lookup per domain.
    check_web=True also holds back a company address whose website is gone (bulk campaigns)."""
    normalised = {a: normalise(a)[0] for a in addresses}
    domains = {n.rsplit("@", 1)[1] for n in normalised.values() if "@" in n and not junk_reason(n)}
    mx = domains_ok(domains)
    from .email_cleanup import blocked_addresses

    blocked = blocked_addresses()
    result = {}
    for original, address in normalised.items():
        reason = junk_reason(address)
        if not reason and (address in blocked or original.lower() in blocked):
            reason = "removed earlier: it bounced or does not work"
        if not reason and mx.get(address.rsplit("@", 1)[1]) is False:
            reason = "the email domain has no mail server (dead or mistyped domain)"
        result[original] = ("" if reason else address, reason)
    if check_web:
        pending = {a for a, (ok, _) in result.items() if ok}
        proven = _delivered_before({result[a][0] for a in pending})
        web = websites_ok({result[a][0].rsplit("@", 1)[1] for a in pending if result[a][0] not in proven})
        for original in pending:
            address = result[original][0]
            if address not in proven and web.get(address.rsplit("@", 1)[1]) is False:
                result[original] = ("", "the company's website is gone, so its email most likely bounces")
    return result


def clean_all():
    """Fix typos in stored lead emails and report how many addresses are unusable."""
    init_storage()
    with get_connection() as con:
        rows = con.execute("SELECT id, email FROM contact_recovery WHERE email LIKE '%@%'").fetchall()
    fixed = 0
    with get_connection() as con:
        for row in rows:
            new, changed = normalise(row["email"])
            if changed and EMAIL_RE.match(new):
                con.execute("UPDATE contact_recovery SET email = ? WHERE id = ?", (new, row["id"]))
                fixed += 1
        con.commit()
    checks = check_many([normalise(r["email"])[0] for r in rows])
    bad = {a: r for a, (ok, r) in checks.items() if not ok}
    return {"emails": len(rows), "typos_fixed": fixed, "unusable": len(bad),
            "dead_domains": sum(1 for r in bad.values() if "mail server" in r),
            "junk": sum(1 for r in bad.values() if "mail server" not in r)}


def main():
    print(clean_all())


if __name__ == "__main__":
    main()
