"""
Outreach message templates, one per business-type audience.

Defaults live in this file; edits made in the dashboard are stored in the
message_templates table and override them (reset = delete the row).
Placeholders: {greeting_name} {business_name} {contact_name} {city}
{business_type} {sender_name} {company_phone} {company_phone_2} {company_email}
{whatsapp_link} (wa.me chat link to the banner WhatsApp number, pre-filled)
"""

import html
import os
import re
from urllib.parse import quote
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv

from .audiences import AUDIENCES, DEFAULT_AUDIENCE, audience_label
from .storage import get_connection, init_storage


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_BANNER = PROJECT_ROOT / "assets" / "outreach" / "default_banner.jpg"
BANNER_DIR = PROJECT_ROOT / "uploads" / "outreach"
BANNER_MAX_WIDTH = 1200
BANNER_MAX_UPLOAD = 8 * 1024 * 1024


def company_details():
    return {
        "sender_name": os.getenv("OUTREACH_SENDER_NAME", "Team Dhampur Green").strip(),
        "company_email": os.getenv("OUTREACH_COMPANY_EMAIL", "care@dhampurgreen.com").strip(),
        "company_phone": os.getenv("OUTREACH_PHONE_1", "+91 96508 94449").strip(),
        "company_phone_2": os.getenv("OUTREACH_PHONE_2", "+91 98183 62962").strip(),
    }


def company_whatsapp():
    """Digits of the WhatsApp number buyers reply to (banner number 1 unless
    OUTREACH_WHATSAPP is set)."""
    value = os.getenv("OUTREACH_WHATSAPP", "").strip() or company_details()["company_phone"]
    digits = re.sub(r"\D", "", value)
    return f"91{digits}" if len(digits) == 10 else digits


def whatsapp_chat_link(business_name=""):
    """wa.me link that opens a chat with Dhampur Green, message pre-filled."""
    who = f"I am from {business_name}. " if business_name else ""
    text = (
        f"Hello Dhampur Green! {who}I received your message and would like "
        "samples / the price list for your sugar, brown sugar and jaggery."
    )
    return f"https://wa.me/{company_whatsapp()}?text={quote(text)}"


_SIGN_OFF = """Together, We Grow.

Warm regards,
{sender_name}
Dhampur Green · Call / WhatsApp {company_phone} · {company_phone_2} · {company_email}"""

DEFAULT_TEMPLATES = {
    "chefs_horeca": {
        "email_subject": "Natural sweeteners for your kitchen | Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

Great food starts with great ingredients. For kitchens like yours at {business_name}, we supply natural sweeteners — sulphur-free sugar, brown sugar and jaggery — that dissolve cleanly and taste consistent, from desserts and beverages to traditional Indian recipes.

What we offer chefs, restaurants and hotels:
- Bulk kitchen packs at trade pricing
- Consistent quality, batch after batch
- Reliable supply, backed by our heritage since 1933

We would be glad to send samples for your chefs to try. Simply reply to this email or call us on {company_phone}.

""" + _SIGN_OFF,
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. We supply natural sulphur-free sugar, brown sugar and jaggery to restaurants and hotels — bulk kitchen packs, consistent quality and trade pricing. May we send samples for your chefs to try? Call or WhatsApp {company_phone}",
    },
    "bakery": {
        "email_subject": "Better sugar for better bakes | Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

Every great bake depends on the sugar that goes into it. We supply bakeries like {business_name} with free-flowing sulphur-free sugar for cakes, cookies and breads, brown sugar for richer colour and flavour, and jaggery for wholesome recipes.

Why bakers choose Dhampur Green:
- Consistent granulation for even texture and browning
- Bulk packs sized for daily production
- Trade pricing for bakeries in {city}

Can we send you samples for a trial bake? Reply to this email or call {company_phone}.

""" + _SIGN_OFF,
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. We supply bakeries with free-flowing sulphur-free sugar, brown sugar and jaggery — consistent results in every bake, bulk packs and trade pricing. May we send samples for a trial bake? Call or WhatsApp {company_phone}",
    },
    "confectioners": {
        "email_subject": "Pure, sulphur-free sugar for your mithai | Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

The taste of great mithai begins with pure sugar. We supply sweet shops and confectioners like {business_name} with sulphur-free sugar and traditional jaggery that give clean sweetness and consistent results in every batch — from barfi and laddoo to chikki and halwa.

For confectioners we offer:
- Sulphur-free sugar of consistent quality
- Bulk packing for daily production
- Festive-season supply planning so you never run short

We would love to send samples to your karigars. Reply to this email or call {company_phone}.

""" + _SIGN_OFF,
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. We supply sweet shops with pure sulphur-free sugar and traditional jaggery for mithai — consistent quality, bulk packing and festive-season supply. May we send you samples? Call or WhatsApp {company_phone}",
    },
    "caterers": {
        "email_subject": "Reliable bulk sweeteners for every event | Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

Weddings, parties and corporate events need ingredients you can count on. We supply caterers like {business_name} with natural sweeteners — sulphur-free sugar, brown sugar and jaggery — for sweets, desserts and beverages.

For caterers we offer:
- Bulk supply ready for peak wedding seasons
- Consistent quality across every event
- Dependable delivery timelines in {city}

Shall we share our trade price list? Reply to this email or call {company_phone}.

""" + _SIGN_OFF,
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. We supply caterers with natural sulphur-free sugar, brown sugar and jaggery in bulk — reliable for every event and peak season. Shall we share our trade price list? Call or WhatsApp {company_phone}",
    },
    "dairy_beverages": {
        "email_subject": "Natural sweeteners for your beverages and desserts | Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

From ice-cream and kulfi to shakes, lassi, juices and tea, the right sweetener makes all the difference. We supply {business_name} and businesses like yours with natural sulphur-free sugar and brown sugar that dissolve quickly and taste clean.

What you can expect:
- Quick-dissolving, consistent sugar for drinks and desserts
- Bulk packs for daily production
- Trade pricing and reliable supply in {city}

Can we send you samples? Reply to this email or call {company_phone}.

""" + _SIGN_OFF,
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. We supply natural sulphur-free sugar and brown sugar for ice-cream, shakes, juices and tea — quick-dissolving, consistent and in bulk. May we send samples? Call or WhatsApp {company_phone}",
    },
    "manufacturers": {
        "email_subject": "Consistent sugar supply for your production | Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

With a heritage in sugar since 1933, we offer food and beverage manufacturers like {business_name} a dependable supply of sulphur-free sugar, brown sugar and jaggery in production quantities.

What we offer manufacturers:
- Consistent quality, lot after lot
- Production volumes with scheduled deliveries
- Specifications shared on request

Could we share our specifications and a quotation? Reply to this email or call {company_phone}.

""" + _SIGN_OFF,
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green (sugar heritage since 1933). We supply manufacturers with sulphur-free sugar, brown sugar and jaggery in production volumes with scheduled deliveries. Could we share specifications and a quote? Call or WhatsApp {company_phone}",
    },
    "wholesale": {
        "email_subject": "Distribution partnership with Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

We are expanding the distribution of Dhampur Green natural sweeteners in {city} and would love to explore a partnership with {business_name}.

Why partner with us:
- A trusted name with a heritage since 1933
- Natural, sulphur-free sugar, brown sugar and jaggery that customers ask for
- Attractive margins and reliable supply

Can we set up a short call to discuss? Reply to this email or call {company_phone}.

""" + _SIGN_OFF,
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. We are expanding distribution of our natural sulphur-free sugar, brown sugar and jaggery in {city} and would love to partner with {business_name}. Can we set up a short call? Call or WhatsApp {company_phone}",
    },
    "retail": {
        "email_subject": "Stock Dhampur Green natural sweeteners in your store",
        "email_body": """Dear Team {business_name},

Greetings from Dhampur Green!

Today's consumers are increasingly looking for natural, wholesome alternatives for their everyday needs. We believe Dhampur Green can be a valuable addition to {business_name}'s carefully curated range of organic and natural products.

With our consumer packs of sulphur-free sugar, brown sugar and jaggery, we aim to bring quality, choice and trusted natural sweetness to your customers.

Why consider Dhampur Green?
- A trusted legacy brand with a heritage dating back to 1933.
- Attractive retail margins and a range suited to modern consumers.
- Reliable supply and replenishment support in {city}.

We would love to explore an opportunity to work with {business_name} and understand your product requirements.

Would you be open to receiving our product catalogue and retail price list for a quick review?

Looking forward to hearing from you.

Warm regards,
{sender_name}

Dhampur Green
Call / WhatsApp: {company_phone} | {company_phone_2}
Email: {company_email}

Together, We Grow.""",
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. Our natural sulphur-free sugar, brown sugar and jaggery packs are in demand with health-conscious shoppers — good margins and reliable supply for {business_name}. Shall we share our retail price list? Call or WhatsApp {company_phone}",
    },
    "other": {
        "email_subject": "Together, We Grow | Introducing Dhampur Green",
        "email_body": """Dear {greeting_name},

Greetings from Dhampur Green!

At Dhampur Green, we believe every step towards a better tomorrow begins with people.

From supporting farmers in the fields to empowering women and nurturing communities, we believe growth is meaningful when it creates value for everyone.

We would love to introduce our work and explore how we could connect with your business.

Together, We Grow.

Growing Goodness. Creating Impact. Together.

Regards,
{sender_name}
{company_email}""",
        "whatsapp_body": "Namaste {greeting_name}! Greetings from Dhampur Green. From supporting farmers to empowering women, we grow together with our partners. We would love to introduce our natural sweeteners to {business_name}. Call or WhatsApp {company_phone}",
    },
}

FIELDS = ("email_subject", "email_body", "whatsapp_body")


# ------------------------------------------------------------- templates

def is_template_key(key):
    """A business-type audience or one of the kit's consumer personas."""
    from .personas import PERSONAS

    return key in AUDIENCES or key in PERSONAS


def _defaults(key):
    from .personas import PERSONAS

    if key in PERSONAS:
        return {f: PERSONAS[key][f] for f in FIELDS}
    return DEFAULT_TEMPLATES[key]


def get_template(audience):
    key = audience if is_template_key(audience) else DEFAULT_AUDIENCE
    template = dict(_defaults(key))
    init_storage()
    with get_connection() as con:
        row = con.execute("SELECT * FROM message_templates WHERE audience = ?", (key,)).fetchone()
    customised = bool(row)
    if row:
        template.update({f: row[f] for f in FIELDS if row[f]})
    return {
        "audience": key,
        "label": audience_label(key),
        "short": audience_label(key, short=True),
        **template,
        "customised": customised,
        "updated_at": row["updated_at"] if row else None,
        "has_custom_banner": banner_file(key) is not None,
        "kind": "audience" if key in AUDIENCES else "persona",
        **_persona_meta(key),
    }


def _persona_meta(key):
    from .personas import PERSONAS

    meta = PERSONAS.get(key)
    if not meta:
        return {}
    return {"persona": {k: meta[k] for k in ("num", "cluster", "priority", "who", "reach", "headline",
                                             "key_message", "hero_products", "signature", "watch_outs")}}


def list_templates():
    from .personas import PERSONAS

    return [get_template(key) for key in PERSONAS] + [get_template(key) for key in AUDIENCES]


def save_template(audience, **fields):
    if not is_template_key(audience):
        raise ValueError(f"Unknown audience: {audience}")
    values = {f: str(fields.get(f) or "").strip() or _defaults(audience)[f] for f in FIELDS}
    now = datetime.now(timezone.utc).isoformat()
    init_storage()
    with get_connection() as con:
        con.execute(
            """
            INSERT INTO message_templates (audience, email_subject, email_body, whatsapp_body, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(audience) DO UPDATE SET
                email_subject = excluded.email_subject,
                email_body = excluded.email_body,
                whatsapp_body = excluded.whatsapp_body,
                updated_at = excluded.updated_at
            """,
            (audience, values["email_subject"], values["email_body"], values["whatsapp_body"], now),
        )
        con.commit()
    return get_template(audience)


def reset_template(audience):
    init_storage()
    with get_connection() as con:
        con.execute("DELETE FROM message_templates WHERE audience = ?", (audience,))
        con.commit()
    return get_template(audience)


# ----------------------------------------------------------------- banners

def banner_file(audience):
    """Custom banner for an audience ("default" = the shared banner), if uploaded."""
    path = BANNER_DIR / f"banner_{audience}.jpg"
    return path if path.exists() else None


def resolve_banner(audience):
    """Uploaded banner -> the persona's kit image -> uploaded default -> bundled default."""
    from .personas import PERSONAS

    persona_image = PERSONAS[audience]["image"] if audience in PERSONAS else None
    if persona_image is not None and not persona_image.exists():
        persona_image = None
    return banner_file(audience) or persona_image or banner_file("default") or DEFAULT_BANNER


def save_banner(audience, data):
    """Validate, resize (max 1200px wide) and store an uploaded banner as JPEG."""
    from PIL import Image, UnidentifiedImageError

    if audience != "default" and not is_template_key(audience):
        raise ValueError(f"Unknown audience: {audience}")
    if not data or len(data) > BANNER_MAX_UPLOAD:
        raise ValueError("Banner must be an image up to 8 MB")
    try:
        image = Image.open(BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Unsupported image file") from exc

    image = image.convert("RGB")
    image.thumbnail((BANNER_MAX_WIDTH, BANNER_MAX_WIDTH * 2), Image.Resampling.LANCZOS)
    BANNER_DIR.mkdir(parents=True, exist_ok=True)
    path = BANNER_DIR / f"banner_{audience}.jpg"
    image.save(path, "JPEG", quality=84, optimize=True, progressive=True)
    return path


def delete_banner(audience):
    path = banner_file(audience)
    if path:
        path.unlink()


# --------------------------------------------------------------- rendering

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def fill(text, values):
    """Replace {placeholders}; unknown ones are left untouched."""
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), m.group(0))), text or "")


def lead_values(lead, sender_name=None):
    company = company_details()
    business = (lead.get("business_name") or "").strip() or "your business"
    contact = (lead.get("contact_person") or "").strip()
    return {
        **company,
        "sender_name": (sender_name or "").strip() or company["sender_name"],
        "business_name": business,
        "contact_name": contact,
        "greeting_name": contact or f"{business} Team",
        "city": lead.get("city_name") or "your city",
        "business_type": audience_label(lead.get("audience") or DEFAULT_AUDIENCE, short=True).lower(),
        "whatsapp_link": whatsapp_chat_link(business if business != "your business" else ""),
    }


_BULLET = re.compile(r"^\s*[-•*]\s+")


def _paragraph(lines, gap=16):
    return f'<p style="margin:0 0 {gap}px;">' + "<br>".join(html.escape(l) for l in lines) + "</p>"


def _bullet_list(lines):
    items = "".join(f'<li style="margin:0 0 6px;">{html.escape(_BULLET.sub("", l))}</li>' for l in lines)
    return f'<ul style="margin:0 0 16px;padding-left:20px;">{items}</ul>'


def _blocks(text):
    """Plain text -> HTML paragraphs; "- item" lines become bullet lists."""
    parts = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines = [line.rstrip() for line in block.splitlines() if line.strip()]
        bullets = [l for l in lines if _BULLET.match(l)]
        intro = [l for l in lines if not _BULLET.match(l)]
        if intro:
            parts.append(_paragraph(intro, gap=8 if bullets else 16))
        if bullets:
            parts.append(_bullet_list(bullets))
    return "".join(parts)


def render_email_html(body_text, banner_src, title="Dhampur Green"):
    company = company_details()
    phones = " · ".join(p for p in (company["company_phone"], company["company_phone_2"]) if p)
    chat = html.escape(whatsapp_chat_link())
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title></head>
<body style="margin:0;padding:0;background:#f3f6f4;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f6f4;padding:24px 12px;">
<tr><td align="center">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border-radius:12px;overflow:hidden;font-family:Arial,Helvetica,sans-serif;color:#1c2922;">
<tr><td><img src="{html.escape(banner_src)}" width="600" alt="Dhampur Green - Unrefined since 1933" style="display:block;width:100%;max-width:600px;height:auto;border:0;"></td></tr>
<tr><td style="padding:28px 32px 12px;font-size:15px;line-height:1.6;">{_blocks(body_text)}</td></tr>
<tr><td align="center" style="padding:4px 32px 24px;">
<a href="{chat}" style="display:inline-block;background:#25d366;color:#ffffff;text-decoration:none;font-weight:bold;font-size:15px;padding:12px 22px;border-radius:24px;">Chat with us on WhatsApp &middot; {html.escape(company["company_phone"])}</a>
<div style="font-size:12px;color:#5d6b62;margin-top:8px;">Reply on WhatsApp for free samples and the trade price list</div>
</td></tr>
<tr><td style="background:#176b45;color:#ffffff;padding:16px 32px;font-size:13px;line-height:1.6;">
<strong>Dhampur Green</strong> &middot; Jaggery &amp; natural sweeteners &middot; Unrefined since 1933<br>
{html.escape(company["company_email"])} &middot; {html.escape(phones)}
</td></tr>
</table>
<p style="font-family:Arial,Helvetica,sans-serif;font-size:11px;color:#88958c;margin:12px 0 0;">
If you would prefer not to hear from us, simply reply with "unsubscribe".
</p>
</td></tr></table>
</body></html>"""


def plain_text_footer():
    return '\n\n--\nIf you would prefer not to hear from us, simply reply with "unsubscribe".'
