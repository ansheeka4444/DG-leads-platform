"""Team page for Delight Foods (/delight-admin/, behind the dashboard login) and its API."""

import csv
import io
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import audit, catalog, config, mailer, outreach, personas, social, store

router = APIRouter(prefix="/delight-admin", include_in_schema=False)
PAGE = Path(__file__).resolve().parent / "admin.html"


def _fail(exc):
    raise HTTPException(400, str(exc))


@router.get("")
@router.get("/")
def page():
    return FileResponse(PAGE, headers={"Cache-Control": "no-store"})


@router.get("/api/overview")
def overview(days: int = 30):
    data = catalog.load()
    return {
        "traffic": store.traffic(days),
        "personas": outreach.persona_counts(),
        "leads_total": store.one("SELECT COUNT(*) n FROM leads")["n"],
        "new_web_leads": store.rows("SELECT * FROM leads WHERE source='landing_page' ORDER BY id DESC LIMIT 8"),
        "social": social.summary(),
        "next_posts": store.rows("SELECT id, platform, persona, scheduled_at, status, image_url FROM social_posts "
                                 "WHERE scheduled_at >= datetime('now','localtime') AND status IN ('draft','approved') "
                                 "ORDER BY scheduled_at LIMIT 6"),
        "catalog": {"fetched_at": data.get("fetched_at"), "products": len(data["products"]),
                    "in_stock": sum(p["available"] for p in data["products"])},
        "public_url": config.public_url(),
        "smtp": outreach.smtp_ready(),
        "email_autosend": {
            "enabled": mailer.settings()["auto"],
            "daily_limit": mailer.settings()["daily_limit"],
            "sent_today": mailer.sent_today(),
            "sender": mailer.mailbox()["address"],
            "mode": mailer.mailbox()["mode"],
        },
    }


@router.get("/api/personas")
def persona_list():
    counts = {r["persona"]: r for r in outreach.persona_counts()}
    out = []
    for slug in personas.PERSONAS:
        p = personas.public(slug)
        picks = personas.products_for(slug, 4)
        p["picks"] = [{"title": x["title"], "image": catalog.image_url(x["image"], 200), "price": x["price"]} for x in picks]
        p["product_count"] = len(personas.products_for(slug, 500))
        p["leads"] = counts.get(slug, {})
        p["share"] = {pl: f"/delight/p/{slug}?utm_source={pl}&utm_medium=social&utm_campaign={slug}"
                      for pl in ("instagram", "facebook", "whatsapp", "linkedin", "google")}
        out.append(p)
    return {"items": out}


@router.get("/api/leads")
def leads(persona: Optional[str] = None, status: Optional[str] = None, kind: Optional[str] = None,
          q: Optional[str] = None, offset: int = 0, limit: int = 50):
    return store.list_leads(persona, status, kind, q, min(limit, 200), offset)


@router.get("/api/leads.csv")
def leads_csv(persona: Optional[str] = None, status: Optional[str] = None, kind: Optional[str] = None):
    items = store.list_leads(persona, status, kind, None, 100000)["items"]
    buf = io.StringIO()
    cols = ["id", "persona", "kind", "business_name", "contact_name", "phone", "email", "city", "category", "status",
            "score", "source", "utm_source", "quantity", "occasion", "message", "created_at"]
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(items)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="delight_leads.csv"'})


@router.get("/api/leads/{lead_id}")
def lead(lead_id: int):
    row = store.one("SELECT * FROM leads WHERE id=?", (lead_id,))
    if not row:
        raise HTTPException(404, "Lead not found")
    return {"lead": row, "messages": outreach.messages(row),
            "activities": store.rows("SELECT * FROM activities WHERE lead_id=? ORDER BY id DESC", (lead_id,))}


class LeadPatch(BaseModel):
    status: Optional[str] = None
    persona: Optional[str] = None
    notes: Optional[str] = None


@router.patch("/api/leads/{lead_id}")
def patch_lead(lead_id: int, body: LeadPatch):
    data = body.model_dump(exclude_none=True)
    if "status" in data and data["status"] not in store.STATUSES:
        _fail("Unknown status")
    if "persona" in data:
        if data["persona"] not in personas.PERSONAS:
            _fail("Unknown persona")
        data["kind"] = personas.get(data["persona"])["type"]
    store.update_lead(lead_id, **data)
    if "status" in data:
        store.log_activity(lead_id, "team", "status", data["status"])
    return lead(lead_id)


class LogBody(BaseModel):
    channel: str
    action: str
    detail: str = ""


class EmailAutoSendBody(BaseModel):
    auto: bool


@router.post("/api/email/autosend")
def email_autosend(body: EmailAutoSendBody):
    return mailer.save_settings(auto=body.auto)


@router.post("/api/leads/{lead_id}/log")
def log(lead_id: int, body: LogBody):
    store.log_activity(lead_id, body.channel[:20], body.action[:30], body.detail[:300])
    return {"ok": True}


@router.post("/api/leads/{lead_id}/email")
def email(lead_id: int):
    try:
        return outreach.send_email(lead_id)
    except Exception as exc:
        _fail(exc)


@router.post("/api/pull-dhampur")
def pull_dhampur():
    return outreach.pull_from_dhampur()


@router.post("/api/import")
async def import_file(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 20_000_000:
        _fail("File is larger than 20 MB")
    try:
        return outreach.import_upload(file.filename or "upload.csv", data)
    except Exception as exc:
        _fail(f"Could not read the file: {exc}")


@router.post("/api/catalog/refresh")
def refresh_catalog():
    try:
        data = catalog.refresh()
    except Exception as exc:
        _fail(exc)
    return {"products": len(data["products"]), "fetched_at": data["fetched_at"]}


@router.get("/api/audit")
def website_audit():
    return audit.report()


# ------------------------------------------------------------------ social

@router.get("/api/social/status")
def social_status():
    return social.status()


@router.get("/api/social/calendar")
def social_calendar(days: int = 21):
    posts = social.calendar(days=days)
    titles = {p["handle"]: p["title"] for p in catalog.products(False)}
    for p in posts:
        p["product_title"] = titles.get(p["product"], p["product"])
        p["persona_label"] = personas.get(p["persona"])["label"] if personas.get(p["persona"]) else p["persona"]
    return {"items": posts}


class PlanBody(BaseModel):
    days: int = 14


@router.post("/api/social/plan")
def social_plan(body: PlanBody):
    return {"created": social.plan(days=max(1, min(body.days, 60)))}


@router.post("/api/social/approve-all")
def social_approve_all():
    return {"approved": social.approve_all()}


class PostPatch(BaseModel):
    caption: Optional[str] = None
    status: Optional[str] = None
    scheduled_at: Optional[str] = None


@router.patch("/api/social/posts/{post_id}")
def social_patch(post_id: int, body: PostPatch):
    if body.status and body.status not in ("draft", "approved", "posted", "skipped"):
        _fail("Unknown status")
    try:
        social.update_post(post_id, body.caption, body.status, body.scheduled_at)
    except ValueError as exc:
        _fail(exc)
    return store.one("SELECT * FROM social_posts WHERE id=?", (post_id,))


@router.post("/api/social/posts/{post_id}/publish")
def social_publish(post_id: int):
    try:
        return social.publish(post_id)
    except Exception as exc:
        _fail(exc)


@router.post("/api/social/posts/{post_id}/regenerate")
def social_regenerate(post_id: int):
    try:
        social.regenerate(post_id)
    except ValueError as exc:
        _fail(exc)
    return store.one("SELECT * FROM social_posts WHERE id=?", (post_id,))


class SocialSettings(BaseModel):
    auto_approve: Optional[bool] = None
    autofill: Optional[bool] = None


@router.post("/api/social/settings")
def social_settings(body: SocialSettings):
    if body.auto_approve is not None:
        store.set_setting("social_auto_approve", body.auto_approve)
    if body.autofill is not None:
        store.set_setting("social_autofill", body.autofill)
    return social.status()


class ConnectBody(BaseModel):
    token: str
    extra: str = ""


@router.post("/api/social/connect/{platform}")
def social_connect(platform: str, body: ConnectBody):
    token = body.token.strip()
    if not token:
        _fail("Paste the access token")
    try:
        if platform in ("facebook", "instagram", "meta"):
            return social.connect_meta(token)
        if platform == "pinterest":
            return social.connect_pinterest(token, body.extra)
        if platform == "linkedin":
            return social.connect_linkedin(token, body.extra)
    except Exception as exc:
        _fail(exc)
    _fail("Unknown platform")


@router.post("/api/social/disconnect/{platform}")
def social_disconnect(platform: str):
    for p in (("facebook", "instagram") if platform in ("facebook", "instagram", "meta") else (platform,)):
        social.disconnect(p)
    return social.status()
