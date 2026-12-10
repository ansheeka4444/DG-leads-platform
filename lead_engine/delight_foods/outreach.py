"""
Where Delight Foods leads come from, how they are filed under a persona, and the pitch.

Lead sources
  1. Landing-page forms (site.py) - already filed under the page's persona.
  2. The Dhampur Green engine's businesses: hotels, restaurants, cafes, stores,
     sweet shops, caterers... copied once into delight.db (never changed there),
     each filed under a B2B persona by its category. Leads that Dhampur archived
     only because they had no email are taken too: they have a phone / WhatsApp.
  3. A file upload: a Shopify ORDERS export (each customer is filed under the
     persona of what they bought) or any list of businesses / people.

Pitch: persona email (SMTP when DELIGHT_SMTP_USERNAME / DELIGHT_SMTP_PASSWORD
are set, otherwise a ready Gmail compose link) and WhatsApp click-to-chat text.

python -m lead_engine.delight_foods.outreach --pull-dhampur [--dry-run]
"""

import argparse
import csv
import io
import os
from pathlib import Path
import re
import smtplib
import sqlite3
from collections import Counter, defaultdict
from email.message import EmailMessage
from urllib.parse import quote

from . import catalog, config, personas, store

DHAMPUR_DB = config.PROJECT_ROOT / "leads.db"
# Dhampur leads archived for these reasons are still worth a WhatsApp from Delight Foods.
_KEEP_ARCHIVED = "No valid email address found%"
_GRADE_BONUS = {"A": 20, "B": 12, "C": 5}


def _clean_phone(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return f"+91{digits}" if len(digits) == 10 and digits[0] in "6789" else (f"+91{digits}" if len(digits) == 10 else None)


def _first_phone(raw):
    for part in re.split(r"[,;/|]", str(raw or "")):
        phone = _clean_phone(part)
        if phone:
            return phone
    return None


def _first_email(raw):
    m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", str(raw or ""))
    return m.group(0).lower() if m else None


# ------------------------------------------------------------------ 1. Dhampur engine

def pull_from_dhampur(dry_run=False, db_path=None):
    """Copy every fitting business from the Dhampur engine, filed under a Delight persona."""
    path = db_path or DHAMPUR_DB
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cols = {r[1] for r in con.execute("PRAGMA table_info(contact_recovery)")}
    grade = "quality_grade" if "quality_grade" in cols else "NULL"
    found = con.execute(
        f"SELECT id, business_name, city, category, phone, email, website, archived, {grade} AS grade "
        "FROM contact_recovery WHERE (COALESCE(archived,0)=0 OR archived_reason LIKE ?) "
        "AND category != 'inbound_enquiry'", (_KEEP_ARCHIVED,)).fetchall()
    con.close()
    added, by_persona, skipped = 0, Counter(), Counter()
    existing = {r["external_id"] for r in store.rows("SELECT external_id FROM leads WHERE external_id LIKE 'dg:%'")}
    for row in found:
        slug = personas.b2b_persona_for(row["category"], row["business_name"])
        phone, email = _first_phone(row["phone"]), _first_email(row["email"])
        if not slug:
            skipped[row["category"] or "unknown"] += 1
            continue
        if not (phone or email):
            skipped["no contact"] += 1
            continue
        ext = f"dg:{row['id']}"
        by_persona[slug] += 1
        if ext in existing or dry_run:
            continue
        lead = {"kind": "b2b", "persona": slug, "business_name": row["business_name"], "city": row["city"],
                "category": row["category"], "phone": phone, "email": email, "website": row["website"],
                "source": "dhampur_engine", "external_id": ext}
        lead["score"] = min(100, store.score_lead(lead) + _GRADE_BONUS.get(row["grade"] or "", 0))
        if store.add_lead(**lead):
            added += 1
    return {"checked": len(found), "added": added, "by_persona": dict(by_persona),
            "skipped": dict(skipped.most_common(12)), "dry_run": dry_run}


def pull_rocketreach_contacts(dry_run=False, db_path=None):
    """Import cached RocketReach decision makers for companies already in Delight leads.

    Uses only stored RocketReach results; this does not make API calls or consume lookup credits.
    Emails are imported only when RocketReach returned an A/B-grade or SMTP-valid address.
    """
    path = Path(db_path or DHAMPUR_DB)
    if not path.is_file():
        raise FileNotFoundError("The Dhampur lead database is not available here.")
    source = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    try:
        exists = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_makers'").fetchone()
        if not exists:
            return {"checked": 0, "added": 0, "updated": 0, "by_persona": {}, "missing_companies": 0}
        found = source.execute(
            "SELECT d.lead_id, d.rr_id, d.name, d.title, d.email, d.email_grade, d.phone, "
            "d.linkedin_url, d.rank, c.business_name, c.city, c.category, c.phone company_phone, "
            "c.email company_email, c.website FROM decision_makers d "
            "JOIN contact_recovery c ON c.id=d.lead_id "
            "WHERE COALESCE(d.name,'')!='' OR COALESCE(d.linkedin_url,'')!='' "
            "ORDER BY d.lead_id, d.rank DESC, d.id"
        ).fetchall()
    finally:
        source.close()

    leads = {r["external_id"]: r for r in store.rows(
        "SELECT id, external_id, persona FROM leads WHERE external_id LIKE 'dg:%'")}
    added, updated, added_leads, missing, unreachable = 0, 0, 0, 0, 0
    by_persona = Counter()
    grades = {"A", "A-", "B", "B+", "B-", "VALID"}
    for row in found:
        company_key = f"dg:{row['lead_id']}"
        lead = leads.get(company_key)
        if not lead:
            missing += 1
        grade = (row["email_grade"] or "").strip().upper()
        email = row["email"] if grade in grades else None
        phone = row["phone"] if row["phone"] and "X" not in row["phone"].upper() else None
        if not lead:
            slug = personas.b2b_persona_for(row["category"], row["business_name"])
            if not slug or not (email or phone or row["linkedin_url"]):
                unreachable += 1
                continue
            lead = {"id": None, "persona": slug}
            if dry_run:
                added_leads += 1
                leads[company_key] = lead
            else:
                lead_id = store.add_lead(
                    kind="b2b", persona=slug, business_name=row["business_name"],
                    contact_name=row["name"], city=row["city"], category=row["category"],
                    website=row["website"], email=email,
                    phone=phone or _first_phone(row["company_phone"]), source="rocketreach",
                    external_id=company_key)
                if lead_id:
                    lead["id"] = lead_id
                    added_leads += 1
                    leads[company_key] = lead
                else:
                    lead = store.one("SELECT id, persona FROM leads WHERE external_id=?", (company_key,))
                    if not lead:
                        unreachable += 1
                        continue
                    leads[company_key] = lead
        external_id = f"rocketreach:{row['lead_id']}:{row['rr_id']}"
        by_persona[lead["persona"] or "unassigned"] += 1
        if dry_run:
            continue
        inserted = store.upsert_lead_contact(
            lead["id"], external_id, name=row["name"], title=row["title"], email=email,
            email_grade=grade or None, phone=phone, linkedin_url=row["linkedin_url"],
            source="rocketreach", rank=row["rank"] or 0)
        if inserted:
            added += 1
        else:
            updated += 1
    return {"checked": len(found), "added": added, "updated": updated,
            "new_leads": added_leads, "by_persona": dict(by_persona),
            "missing_companies": missing, "unreachable_skipped": unreachable, "dry_run": dry_run}


# ------------------------------------------------------------------ 2. file upload

def _rows_from_upload(filename, data):
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
        it = ws.iter_rows(values_only=True)
        head = [str(h or "").strip() for h in next(it)]
        return [dict(zip(head, ["" if v is None else str(v) for v in r])) for r in it]
    text = data.decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(io.StringIO(text)))


def _pick(row, *names):
    low = {k.lower().strip(): v for k, v in row.items() if k}
    for n in names:
        if low.get(n):
            return str(low[n]).strip()
    return ""


def _persona_from_items(titles):
    """Persona of a shopper = the B2C persona most of their purchased products belong to."""
    votes = Counter()
    by_title = {p["raw_title"].lower(): p for p in catalog.products(False)}
    for title in titles:
        t = title.lower().split(" - ")[0].strip()
        product = by_title.get(t) or next((p for k, p in by_title.items() if t[:18] and k.startswith(t[:18])), None)
        if product:
            for slug in personas.personas_for_product(product):
                if slug in personas.B2C:
                    votes[slug] += 1
    return votes.most_common(1)[0][0] if votes else None


def import_upload(filename, data):
    rows = _rows_from_upload(filename, data)
    if not rows:
        return {"added": 0, "kind": "empty"}
    keys = {k.lower() for k in rows[0]}
    added, updated, by_persona = 0, 0, Counter()
    if "lineitem name" in keys:  # Shopify orders export: one row per line item
        customers = defaultdict(lambda: {"items": [], "row": None})
        for r in rows:
            key = _pick(r, "email") or _pick(r, "billing phone", "phone")
            if not key:
                continue
            customers[key]["items"].append(_pick(r, "lineitem name"))
            if _pick(r, "billing name"):
                customers[key]["row"] = r
        for key, c in customers.items():
            r = c["row"] or {}
            slug = _persona_from_items(c["items"]) or "chai-time"
            gift = bool(re.search(r"\b(pvt|ltd|llp|technolog|solutions)\b", _pick(r, "billing company").lower()))
            lead = {"kind": "b2b" if gift else "b2c", "persona": "corporate-gifting" if gift else slug,
                    "contact_name": _pick(r, "billing name"), "business_name": _pick(r, "billing company"),
                    "phone": _first_phone(_pick(r, "billing phone", "phone", "shipping phone")),
                    "email": _first_email(key), "city": _pick(r, "billing city", "shipping city"),
                    "message": "Bought: " + "; ".join(sorted(set(c["items"])))[:600], "source": "shopify_orders",
                    "external_id": f"shopify:{key.lower()}", "consent": 1 if _pick(r, "accepts marketing") == "yes" else 0}
            if store.add_lead(**lead):
                added += 1
                by_persona[lead["persona"]] += 1
            else:
                existing = store.one("SELECT id, source FROM leads WHERE external_id=?", (lead["external_id"],))
                if existing and existing["source"] == "shopify_orders":
                    store.update_lead(existing["id"], **{k: v for k, v in lead.items() if k != "external_id"})
                    updated += 1
                    by_persona[lead["persona"]] += 1
        return {"kind": "shopify_orders", "customers": len(customers), "added": added,
                "updated": updated, "by_persona": dict(by_persona)}
    for r in rows:  # any list of businesses or people
        name = _pick(r, "business name", "business", "company", "company name", "organisation", "organization", "name")
        phone = _first_phone(_pick(r, "phone", "mobile", "whatsapp", "contact number", "phone number"))
        email = _first_email(_pick(r, "email", "email address", "e-mail"))
        if not (phone or email):
            continue
        category = _pick(r, "category", "type", "industry")
        slug = (_pick(r, "persona") if _pick(r, "persona") in personas.PERSONAS else None) or \
            personas.b2b_persona_for(category.lower().replace(" ", "_"), name) or "corporate-gifting"
        lead = {"kind": personas.get(slug)["type"], "persona": slug, "business_name": name,
                "contact_name": _pick(r, "contact name", "contact person", "person", "first name"),
                "phone": phone, "email": email, "city": _pick(r, "city", "location", "town"), "category": category,
                "website": _pick(r, "website", "url"), "source": "import",
                "external_id": f"import:{(email or phone).lower()}"}
        if store.add_lead(**lead):
            added += 1
            by_persona[slug] += 1
    return {"kind": "list", "rows": len(rows), "added": added, "by_persona": dict(by_persona)}


# ------------------------------------------------------------------ pitch

B2C_WHATSAPP = {
    "ghar-ka-swaad": "Agra petha, Bikaneri bhujia, Kerala chips: ghar ka swaad, delivered fresh.",
    "south-indian-kitchen": "Fresh stock of Mylapore Iyer's thokkus and podis is in.",
    "festive-gifting": "Our festive mithai boxes and combos are ready to gift.",
    "chai-time": "New chai-time namkeen, mathri and rusks are in.",
    "mindful-snacker": "Baked, roasted and millet snacks plus the sugar-free sweets range are in.",
    "after-meal": "Calcutta paan, gur saunf and 10+ mukhwas, ready for after dinner.",
    "heritage-pantry": "Gobindobhog, Joha and Black rice are back in stock.",
}


def messages(lead):
    slug = lead.get("persona") or "corporate-gifting"
    p = personas.get(slug)
    name = (lead.get("contact_name") or "").split(" ")[0]
    if p["type"] == "b2b":
        subject, body = personas.email_for(slug, lead, config.phone(), config.email())
        wa = personas.whatsapp_for(slug, lead, config.phone())
    else:
        link = f"{config.STORE_URL}?utm_source=whatsapp&utm_medium=outreach&utm_campaign={slug}"
        wa = (f"Namaste {name or 'ji'}! Delight Foods here. {B2C_WHATSAPP.get(slug, '')} "
              f"Free delivery above ₹499, cash on delivery. Order: {link}")
        subject = f"{p['headline']} | Delight Foods"
        body = (f"Hi {name or 'there'},\n\n{p['sub']}\n\nOrder here: {link}\nFree delivery above ₹499, cash on delivery.\n\n"
                + personas.SIGN_OFF.format(phone=config.phone(), email=config.email()))
    phone = re.sub(r"\D", "", lead.get("phone") or "")
    return {
        "persona": slug, "subject": subject, "email": body, "whatsapp": wa,
        "whatsapp_link": f"https://wa.me/{phone}?text={quote(wa)}" if phone else None,
        "gmail_link": (f"https://mail.google.com/mail/?view=cm&fs=1&to={quote(lead['email'])}&su={quote(subject)}"
                       f"&body={quote(body)}") if lead.get("email") else None,
    }


def smtp_ready():
    return bool(os.getenv("DELIGHT_SMTP_USERNAME") and os.getenv("DELIGHT_SMTP_PASSWORD"))


def send_email(lead_id):
    lead = store.one("SELECT * FROM leads WHERE id=?", (lead_id,))
    if not lead or not lead.get("email"):
        raise ValueError("This lead has no email")
    if not smtp_ready():
        raise ValueError("Delight Foods mailbox not connected (DELIGHT_SMTP_USERNAME / DELIGHT_SMTP_PASSWORD in .env)")
    sent_today = store.one("SELECT COUNT(*) n FROM activities WHERE channel='email' AND action='sent' "
                           "AND created_at >= date('now','localtime')")["n"]
    if sent_today >= int(os.getenv("DELIGHT_EMAIL_DAILY_LIMIT", "80")):
        raise ValueError("Today's email limit is reached; the rest go tomorrow")
    m = messages(lead)
    msg = EmailMessage()
    sender = os.getenv("DELIGHT_EMAIL_FROM", os.getenv("DELIGHT_SMTP_USERNAME"))
    msg["From"] = f"Team Delight Foods <{sender}>"
    msg["To"] = lead["email"]
    msg["Subject"] = m["subject"]
    msg.set_content(m["email"])
    with smtplib.SMTP(os.getenv("DELIGHT_SMTP_HOST", "smtp.gmail.com"), int(os.getenv("DELIGHT_SMTP_PORT", "587")),
                      timeout=30) as smtp:
        smtp.starttls()
        smtp.login(os.getenv("DELIGHT_SMTP_USERNAME"), os.getenv("DELIGHT_SMTP_PASSWORD"))
        smtp.send_message(msg)
    store.log_activity(lead_id, "email", "sent", m["subject"])
    return {"sent_to": lead["email"]}


def persona_counts():
    return store.rows("SELECT persona, kind, COUNT(*) total, SUM(status='new') new, "
                      "SUM(status IN ('replied','interested')) warm, SUM(status='won') won, "
                      "SUM(phone IS NOT NULL) with_phone, SUM(email IS NOT NULL) with_email, "
                      "SUM(source='landing_page') from_web FROM leads GROUP BY persona, kind ORDER BY total DESC")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pull-dhampur", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    store.init()
    if args.pull_dhampur:
        print(pull_from_dhampur(dry_run=args.dry_run))
