"""
Reply chance: which leads are likely to answer a message (grade A / B / C / D).

Buyer-fit says whether a business needs sugar. It does not say whether our
message reaches somebody who buys: customer-care desks answer with a ticket,
directories answer for hundreds of businesses and a shopper's complaint is not
a trade enquiry. Reply chance adds that:

  who reads the message   verified decision maker > owner's own mailbox or
                          mobile > named person > info@ > reservations@;
                          customer care / HR / investors = nobody who buys
  what they asked for     website enquiries: trade need vs shopper question,
                          complaint, or somebody selling to us
  fit                     buyer-fit, ingredient user, size

A >= 65, B >= 45, C >= 25, D below (or a hard stop).

    python -m lead_engine.lead_quality            # update every lead
    python -m lead_engine.lead_quality --dry-run
"""

import argparse
import json
import re
from collections import Counter, defaultdict

from .email_quality import junk_reason, normalise
from .scoring import FREE_MAIL_DOMAINS, as_list
from .segments import whatsapp_number

GRADES = (("A", 65), ("B", 45), ("C", 25))
BEST_GRADES = ("A", "B")
SHARED_MIN_NAMES = 8  # one address used by this many differently named businesses
INBOUND_FORM = "Website"

# ------------------------------------------------------------ email desks

_CARE = re.compile(
    r"^(customer|cust\W?care|cares?$|\w+cares$|care[._-]|support|help|service|cs$|cr$|crs$|feedback|complain|grievance|"
    r"guest[._-]?(support|relation|service|care)|ticket|escalation|starhelp|consumer|wecare|"
    r"hr$|hr[._-]|hrd|human|career|job|recruit|resume|talent|"
    r"media$|press$|pr$|legal|privacy|investor|compliance|nodal|"
    r"webmaster|hostmaster|abuse|security$|billing|accounts?$|finance|emandate|it$|domain|tech$)", re.I)
_RESERVE = re.compile(
    r"^(reserv|booking|book$|frontoffice|front[._-]?desk|frontdesk|fo$|stay|rooms?$|holidays)", re.I)
_PURCHASE = re.compile(r"^(purchas|procure|buyer|buying|sourcing|vendor|supply|material)", re.I)
_GENERIC = re.compile(
    r"^(info|contact|hello|hi$|hey$|enquir|inquir|mail$|email$|office|admin|sales|orders?$|chat|connect|marketing|"
    r"business|general|query|reach|team|shop|store|reception|banquet|events?|corporate)", re.I)

# Platforms / other companies whose address ends up on a lead's page.
WRONG_DOMAINS = {
    "oyorooms.com", "magicpin.in", "brandbucket.com", "zomato.com", "swiggy.in", "justdial.com", "indiamart.com",
    "treebohotels.com", "makemytrip.com", "booking.com", "airbnb.com", "dineout.co.in", "eazydiner.com",
    "linenclub.com", "godaddy.com", "shopify.com", "duck.com", "quesscorp.com",
}

DESK_LABEL = {
    "decision_maker": "Decision maker at this company",
    "purchase": "Purchase / procurement mailbox",
    "enquirer": "The person who wrote to us",
    "owner": "Owner-style mailbox (Gmail / Yahoo)",
    "named": "Named or business mailbox",
    "generic": "General mailbox (info@, sales@)",
    "reservations": "Reservations mailbox: rarely reaches purchase",
    "wrong_desk": "Customer care / HR / other desk: answers with a ticket, does not buy",
    "foreign": "Address of a business in another country",
    "shared": "Same address listed for many different businesses (directory or agent)",
}
DESK_POINTS = {"decision_maker": 35, "purchase": 35, "enquirer": 30, "owner": 25, "named": 22, "generic": 15,
               "reservations": 5, "wrong_desk": 0, "shared": 0, "foreign": 0, "none": 0}
BLOCKED_DESKS = ("wrong_desk", "shared", "foreign")
# Country endings that Indian businesses use as ordinary domains.
OPEN_CCTLDS = {"in", "co", "io", "me", "ai", "tv", "cc", "us", "eu"}


def email_desk(address):
    """Which desk reads this address (without lead context)."""
    address = (address or "").strip().lower()
    if "@" not in address:
        return "none"
    local, domain = address.rsplit("@", 1)
    if any(domain == d or domain.endswith("." + d) for d in WRONG_DOMAINS):
        return "wrong_desk"
    free = domain in FREE_MAIL_DOMAINS
    ending = domain.rsplit(".", 1)[-1]
    if not free and not domain.startswith(("yahoo.", "hotmail.", "live.", "outlook.")) and len(ending) == 2 and ending not in OPEN_CCTLDS:
        return "foreign"
    if _CARE.match(local) and not free:
        return "wrong_desk"
    if _RESERVE.match(local):
        return "reservations"
    if _PURCHASE.match(local):
        return "purchase"
    if free:
        return "owner"
    if _GENERIC.match(local):
        return "generic"
    return "named"


# --------------------------------------------------------- company matching

_FILLER = {
    "the", "and", "of", "pvt", "ltd", "private", "limited", "llp", "india", "co", "company", "group", "foods", "food",
    "restaurant", "restaurants", "bakery", "store", "stores", "shop", "supermarket", "super", "market", "mart",
    "hotel", "hotels", "cafe", "sweets", "dairy", "retail", "enterprises", "industries", "products", "ice", "cream",
    "sundaes", "parlour",
}


def _tokens(text):
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’]s?\b", "", (text or "").lower()))
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if w not in _FILLER}


def same_company(business_name, employer):
    """'Theobroma' = 'Theobroma Foods Pvt Ltd', but 'Spencer's' is not 'Marks & Spencers'."""
    ours = _tokens(business_name)
    return bool(ours) and ours == _tokens(employer)


def _domain_of(value):
    value = (value or "").strip().lower()
    value = value.rsplit("@", 1)[1] if "@" in value else re.sub(r"^https?://", "", value).split("/")[0]
    return value.split(":")[0].removeprefix("www.")


def trusted_contact(lead, employer):
    """Is a looked-up person's email really at this lead's company? A personal
    Gmail or another company's domain is not proof."""
    domain = _domain_of(lead.get("contact_email"))
    brand = re.sub(r"[^a-z0-9]", "", (lead.get("business_name") or "").lower())
    local = re.sub(r"[^a-z0-9]", "", (lead.get("contact_email") or "").lower().split("@")[0])
    if len(brand) >= 8 and brand in local and same_company(lead.get("business_name"), employer):
        return True  # karachibakery@gmail.com
    if not domain or domain in FREE_MAIL_DOMAINS or domain in WRONG_DOMAINS:
        return False
    own = {_domain_of(lead.get("website")), _domain_of(lead.get("email"))} - {""} - FREE_MAIL_DOMAINS
    if domain in own:
        return True
    # A foreign branch of the same brand (mcd.com.gt) is not the Indian buyer.
    if re.search(r"\.[a-z]{2}$", domain) and not domain.endswith(".in"):
        return False
    stem = re.sub(r"[^a-z0-9]", "", domain.split(".")[0])
    return same_company(lead.get("business_name"), employer) and all(
        token in stem for token in _tokens(lead.get("business_name")))


# -------------------------------------------------------- website enquiries

def _re(*words):
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(words) + r")(?![a-z0-9])", re.I)


_COMPLAINT = _re(
    r"order (id|no\.?|number|#)", r"my order", r"order dated", r"unable to track", r"track(ing)?",
    r"not (yet )?received", r"i (had |have )?(ordered|placed an? order|bought)", r"had placed", r"placing a order",
    r"already paid", r"scam", r"cheat", r"oozing", r"melted", r"damaged", r"refund", r"solve the issue",
    r"shipment details", r"recently (purchased?|ordered|bought)", r"have ordered", r"purchased? (jaggery|your)",
    r"out of \d+ kilos", r"delivery is bad", r"difference between", r"confused", r"for my children",
    r"composition of", r"nahi lenge", r"nahin lenge")
_SELLER = _re(
    r"largest [\w ]{0,30}manufacturer", r"potential cooperation", r"packaging (factory|do you)", r"one-stop",
    r"guest posts?", r"promot(e|ion)( of)? your products?", r"product reviews", r"if you have any requirement",
    r"factory est", r"sterilizer", r"machine(ry)?", r"we are also [\w ]*manufacturers", r"products requirements for",
    r"would happy to pro\w*")
_TRADE = _re(
    r"bulk", r"whole ?sale(r|rs)?", r"whole seller", r"distributors?(hip)?", r"dealer ?ships?", r"stockist",
    r"distributor/ss", r"b2b", r"export(s|er|ers)?", r"import(s|er|ers)?", r"moq", r"quot(e|ation)", r"price list",
    r"per month", r"every month", r"monthly", r"recurring", r"factory", r"manufactur\w*", r"resale", r"retail(er)?",
    r"(my|our|own|a|kirana) (own )?(shop|store|cafe|restaurant|hotel|bakery)", r"kirana", r"bakery", r"bake house",
    r"bakehouse", r"pastry shop", r"for restaurant", r"hotel", r"cafe", r"ice cream shop", r"sachets?", r"scahets?",
    r"twings?", r"horeca", r"supermarkets?", r"outlets?", r"purchase manager", r"procurement",
    r"sales (person|officer|manager)", r"large(st)? quantit\w+", r"high volume", r"business purposes?",
    r"dessert brand", r"invert sugar", r"trial order", r"requirement", r"we (have )?require(d)?",
    r"\d[\d,]* ?(mt|mtns?|tons?|tonnes?|quintals?)", r"(?:[5-9]\d|\d{3,}) ?kgs?", r"vendor", r"gift packs",
    r"corporate", r"chocolate business")
_STRONG_TRADE = _re(
    r"\d[\d,]* ?(mt|mtns?|tons?|tonnes?|quintals?)", r"distributors?(hip)?", r"dealer ?ships?", r"stockist",
    r"whole ?sale(r|rs)?", r"whole seller", r"factory", r"manufacturing", r"per month", r"every month",
    r"purchase manager", r"procurement head", r"supermarkets?", r"high volume", r"recurring", r"b2b", r"horeca",
    r"moq", r"export(er|ers)?", r"\d{4,} packets", r"(our|my) (retail )?(shop|store|cafe|bakery|hotel|restaurant)")


def enquiry_text(notes):
    """What the person wrote in the website contact form."""
    return re.sub(r"^.*?contact form \([^)]*\):", "", notes or "", flags=re.S | re.I).strip()


def classify_enquiry(notes):
    """'trade_strong' | 'trade' | 'general' | 'shopper' | 'seller'."""
    body = enquiry_text(notes)
    if _SELLER.search(body):
        return "seller"
    if _COMPLAINT.search(body):  # "where is my bulk order" is still a shopper
        return "shopper"
    if _STRONG_TRADE.search(body):
        return "trade_strong"
    return "trade" if _TRADE.search(body) else "general"


ENQUIRY_LABEL = {
    "trade_strong": "Wrote to us with a clear trade need (volume, distribution, own business)",
    "trade": "Wrote to us about buying for business",
    "general": "Wrote to us, business need not clear: ask quantity",
    "shopper": "Shopper question or complaint, not a trade buyer",
    "seller": "Wants to sell to Dhampur Green, not buy",
}
ENQUIRY_POINTS = {"trade_strong": 35, "trade": 25}


# ------------------------------------------------------------------ context

class Context:
    """Facts about all leads, loaded once per run."""

    def __init__(self, con):
        names = defaultdict(set)
        for row in con.execute("SELECT LOWER(TRIM(email)) AS e, business_name FROM contact_recovery "
                               "WHERE email LIKE '%@%' AND COALESCE(archived, 0) = 0"):
            names[row["e"]].add((row["business_name"] or "").strip().lower())
        self.shared = set()
        for address, group in names.items():
            if len(group) < SHARED_MIN_NAMES:
                continue
            # Branches of one brand ("MK Retail Koramangala", ...) are not a directory.
            stem = address.rsplit("@", 1)[1].split(".")[0]
            words = Counter(w for n in group for w in _tokens(n))
            brand = any(len(w) > 3 and w in stem and c >= 0.7 * len(group) for w, c in words.items())
            if not brand:
                self.shared.add(address)
        self.looked_up = {}
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'decision_makers'").fetchone():
            for row in con.execute(
                    "SELECT lead_id, LOWER(email) AS e, employer FROM decision_makers WHERE email LIKE '%@%'"):
                self.looked_up[(row["lead_id"], row["e"])] = row["employer"] or ""


def load_context():
    from .storage import get_connection, init_storage

    init_storage()
    with get_connection() as con:
        return Context(con)


_VALID = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def best_email(lead, ctx):
    """(address, desk): the address most likely to reach somebody who buys.

    A looked-up contact from another company never replaces the lead's own
    address, and a person who wrote to us is answered at their own address."""
    own, contact = (lead.get("email") or "").strip(), (lead.get("contact_email") or "").strip()
    if lead.get("source_name") == INBOUND_FORM and _VALID.match(own):
        return own, "enquirer"
    options = []
    if _VALID.match(contact):
        key = (lead.get("id"), contact.lower())
        if key not in ctx.looked_up:
            desk = email_desk(contact)  # typed in by the team: a known person
            options.append((contact, "decision_maker" if desk in ("named", "owner", "purchase") else desk))
        elif trusted_contact(lead, ctx.looked_up[key]) and email_desk(contact) not in BLOCKED_DESKS:
            options.append((contact, "decision_maker"))
    if _VALID.match(own):
        shared = own.lower() in ctx.shared or normalise(own)[0] in ctx.shared
        options.append((own, "shared" if shared else email_desk(normalise(own)[0])))
    return max(options, key=lambda o: DESK_POINTS[o[1]]) if options else ("", "none")


def unverified(lead, address, desk):
    """A company address whose domain is not the business's own website: these
    bounced twice as often (18% against 9%)."""
    domain, site = _domain_of(address), _domain_of(lead.get("website"))
    if desk in ("enquirer", "decision_maker") or not site or not domain or domain in FREE_MAIL_DOMAINS:
        return False
    return not (domain == site or domain.endswith("." + site) or site.endswith("." + domain))


def assess(lead, ctx, email_only=False):
    """Score, grade and reasons for one lead dict. ``stop`` = never worth a message."""
    address, desk = best_email(lead, ctx)
    if address and junk_reason(normalise(address)[0]):
        address, desk = "", "none"
    points = DESK_POINTS[desk]
    reasons = [DESK_LABEL[desk]] if desk in DESK_LABEL else []

    phone_points = 0
    if not email_only:
        if any(whatsapp_number(lead.get(k)) for k in ("contact_phone", "whatsapp", "phone")):
            phone_points = 25
        elif (lead.get("phone") or "").strip():
            phone_points = 12
        if phone_points > points:
            reasons.insert(0, "Direct mobile / WhatsApp number" if phone_points == 25 else "Phone number")
    contact_points = max(points, phone_points)

    fit = lead.get("buyer_fit_score") or 0
    score = contact_points + round(fit * 0.3)
    if lead.get("ingredient_user"):
        score += 10
        reasons.append("Uses sugar / jaggery in its products")
    if (lead.get("size_score") or 0) >= 40 and fit >= 35:
        score += 3
    if "dhampur" in as_list(lead.get("web_signals")):
        score += 10
        reasons.append("Its website mentions Dhampur")

    enquiry = None
    if lead.get("source_name") == INBOUND_FORM and "contact form" in (lead.get("notes") or "").lower():
        enquiry = classify_enquiry(lead.get("notes"))
        reasons.insert(0, ENQUIRY_LABEL[enquiry])
        score += ENQUIRY_POINTS.get(enquiry, 0)
        if enquiry == "general":
            score = min(score, 60)
    elif lead.get("category") in ("guest_house", "motel", "hostel"):
        score -= 10

    stop = None
    if enquiry in ("shopper", "seller"):
        stop = enquiry
    elif not contact_points:
        stop = desk if desk in BLOCKED_DESKS else "no_contact"
        if stop == "no_contact":
            reasons.append("No email or phone yet")
    elif fit <= 0 and not enquiry:
        stop = "not_relevant"
        reasons.append("Not a sweetener buyer")
    score = max(0, min(20 if stop else 100, score))
    grade = next((g for g, minimum in GRADES if score >= minimum), "D")
    return {"score": score, "grade": grade, "reasons": reasons, "email": address, "desk": desk,
            "enquiry": enquiry, "stop": stop}


# ------------------------------------------------------------------ storing

def update_all(dry_run=False):
    """Grade every lead; writes only what changed."""
    from .storage import get_connection, init_storage

    init_storage()
    with get_connection() as con:
        ctx = Context(con)
        rows = con.execute(
            "SELECT l.id, l.business_name, l.category, l.email, l.phone, l.whatsapp, l.website, l.source_name, l.notes, "
            "l.buyer_fit_score, l.size_score, l.ingredient_user, l.web_signals, l.quality_score, l.quality_grade, "
            "l.quality_reasons, COALESCE(l.archived, 0) AS archived, o.contact_email, o.contact_phone "
            "FROM contact_recovery l LEFT JOIN lead_outreach o ON o.lead_id = l.id").fetchall()
        grades, stops, changes = Counter(), Counter(), []
        for row in rows:
            result = assess(dict(row), ctx)
            if not row["archived"]:
                grades[result["grade"]] += 1
                if result["stop"]:
                    stops[result["stop"]] += 1
            new = (result["score"], result["grade"], json.dumps(result["reasons"], ensure_ascii=False))
            if new != (row["quality_score"], row["quality_grade"], row["quality_reasons"]):
                changes.append((*new, row["id"]))
        if changes and not dry_run:
            con.executemany("UPDATE contact_recovery SET quality_score = ?, quality_grade = ?, quality_reasons = ? "
                            "WHERE id = ?", changes)
            con.commit()
    return {"grades": dict(sorted(grades.items())), "stops": dict(stops), "changed": len(changes)}


def main():
    parser = argparse.ArgumentParser(description="Grade leads by reply chance")
    parser.add_argument("--dry-run", action="store_true")
    print(update_all(dry_run=parser.parse_args().dry_run))


if __name__ == "__main__":
    main()
