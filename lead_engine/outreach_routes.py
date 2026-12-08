"""API routes for outreach messaging, templates, banners and inbound leads."""

import hmac
import os
from typing import Literal, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import campaigns, emailer, indiamart, inbound, messaging
from .audiences import AUDIENCES, audience_list
from .message_templates import banner_file, delete_banner, list_templates, get_template, reset_template, resolve_banner, save_banner, save_template
from . import google_places, list_import, message_templates
from .storage import INBOUND_SOURCES, get_lead_by_id


router = APIRouter(tags=["outreach"])


def _audience_or_404(audience, allow_default=False):
    from .message_templates import is_template_key

    if is_template_key(audience) or (allow_default and audience == "default"):
        return audience
    raise HTTPException(status_code=404, detail="Unknown business type")


def _lead_or_404(lead_id):
    lead = get_lead_by_id(lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


# ---------------------------------------------------------------- status

@router.get("/outreach/status")
def outreach_status():
    return {
        "email": emailer.email_status(),
        "indiamart": indiamart.status(),
        "webhook": {"configured": bool(os.getenv("INBOUND_TOKEN", "").strip()), "path": "/inbound/leads"},
        "default_banner_custom": banner_file("default") is not None,
        "audiences": audience_list(),
        "inbound_sources": list(INBOUND_SOURCES),
        "google_places": google_places.status(),
        "import_sources": list(list_import.SOURCES),
        # Banner numbers: WhatsApp messages should be sent from (and replies
        # come back to) these.
        "company": {
            **message_templates.company_details(),
            "whatsapp": message_templates.company_whatsapp(),
            "whatsapp_link": message_templates.whatsapp_chat_link(),
        },
    }


# ------------------------------------------------------------- templates

class TemplateUpdate(BaseModel):
    email_subject: str = Field(min_length=3, max_length=200)
    email_body: str = Field(min_length=10, max_length=8000)
    whatsapp_body: str = Field(min_length=10, max_length=2000)


@router.get("/outreach/templates")
def templates():
    return {"items": list_templates()}


@router.get("/outreach/templates/{audience}")
def template(audience: str):
    return get_template(_audience_or_404(audience))


@router.put("/outreach/templates/{audience}")
def update_template(audience: str, body: TemplateUpdate):
    return save_template(_audience_or_404(audience), **body.model_dump())


@router.delete("/outreach/templates/{audience}")
def restore_template(audience: str):
    return reset_template(_audience_or_404(audience))


@router.post("/outreach/templates/{audience}/banner")
async def upload_banner(audience: str, image: UploadFile = File(...)):
    _audience_or_404(audience, allow_default=True)
    try:
        save_banner(audience, await image.read())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"message": "Banner updated", "banner_url": messaging.banner_url(audience)}


@router.delete("/outreach/templates/{audience}/banner")
def remove_banner(audience: str):
    delete_banner(_audience_or_404(audience, allow_default=True))
    return {"message": "Custom banner removed"}


@router.get("/outreach/banner/{audience}")
def banner(audience: str):
    path = resolve_banner(_audience_or_404(audience, allow_default=True))
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=300"})


class PreviewRequest(BaseModel):
    audience: str = "other"
    body: str = Field(default="", max_length=8000)


@router.post("/outreach/preview")
def preview(request: PreviewRequest):
    return {"html": messaging.preview_html(_audience_or_404(request.audience), request.body)}


# ------------------------------------------------------------ per lead

@router.get("/leads/{lead_id}/draft")
def lead_draft(
    lead_id: int,
    audience: Optional[str] = Query(default=None, max_length=40),
    sender_name: Optional[str] = Query(default=None, max_length=80),
):
    lead = _lead_or_404(lead_id)
    if audience:
        _audience_or_404(audience)
    return messaging.draft_for_lead(lead, audience=audience, sender_name=sender_name)


class EmailRequest(BaseModel):
    to: str = Field(max_length=200)
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=8000)
    audience: Optional[str] = Field(default=None, max_length=40)
    created_by: Optional[str] = Field(default=None, max_length=80)
    sender: Optional[Literal["care", "horeca", "horeca2", "mailbox4", "mailbox5", "each"]] = None


def _send_from_each(lead_id, request):
    """The same email from every connected mailbox; one failing does not stop the rest."""
    result, done, errors = None, [], []
    for account in campaigns.email_senders(campaigns.SENDER_EACH):
        address = emailer.email_settings(account)["from_email"]
        try:
            result = messaging.send_lead_email(lead_id, **{**request.model_dump(), "sender": account})
            done.append(address)
        except ValueError:
            raise
        except Exception as exc:
            errors.append(f"{address}: {exc}")
    if result is None:
        raise RuntimeError("; ".join(errors))
    message = f"Sent from {', '.join(done)}" + (f" · failed from {'; '.join(errors)}" if errors else "")
    return {**result, "message": message, "sent_from": done, "failed_from": errors}


@router.post("/leads/{lead_id}/email")
def send_email(lead_id: int, request: EmailRequest):
    _lead_or_404(lead_id)
    try:
        if request.sender == "each":
            return _send_from_each(lead_id, request)
        return messaging.send_lead_email(lead_id, **request.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Email could not be sent: {exc}") from exc


class PriceListRequest(BaseModel):
    created_by: Optional[str] = Field(default=None, max_length=80)
    force: bool = False


@router.post("/leads/{lead_id}/price-list")
def send_price_list(lead_id: int, request: PriceListRequest):
    """Answer the lead's reply with the price list PDF, in the same email thread."""
    from . import price_list

    _lead_or_404(lead_id)
    try:
        return price_list.send(lead_id, created_by=request.created_by, force=request.force)
    except (ValueError, LookupError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Price list could not be sent: {exc}") from exc


@router.get("/leads/{lead_id}/messages")
def lead_messages(lead_id: int):
    _lead_or_404(lead_id)
    return {"items": messaging.message_history(lead_id)}


# ------------------------------------------------------------- inbound

class ManualLead(BaseModel):
    business_name: Optional[str] = Field(default=None, max_length=200)
    contact_name: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=40)
    email: Optional[str] = Field(default=None, max_length=200)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    audience: Optional[str] = Field(default=None, max_length=40)
    source: str = Field(default="Phone call", max_length=40)
    message: Optional[str] = Field(default=None, max_length=2000)
    website: Optional[str] = Field(default=None, max_length=200)


@router.post("/leads/manual", status_code=201)
def add_manual_lead(request: ManualLead):
    """Add an enquiry received by phone, at an exhibition, on Amazon, etc."""
    item = {
        "source": request.source,
        "name": request.contact_name,
        "company": request.business_name,
        "phone": request.phone,
        "email": request.email,
        "city": request.city,
        "state": request.state,
        "audience": request.audience if request.audience in AUDIENCES else "",
        "message": request.message,
        "website": request.website,
    }
    try:
        result = inbound.save_inbound(item)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


@router.post("/inbound/leads", status_code=201)
async def inbound_webhook(request: Request, token: Optional[str] = Query(default=None)):
    """
    Webhook for website forms, Google Ads lead forms, IndiaMART push, Zapier/Make.
    Authenticate with ?token=, an X-Inbound-Token header or Google's google_key.
    """
    expected = os.getenv("INBOUND_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="Set INBOUND_TOKEN in .env to accept inbound leads")

    if "application/json" in request.headers.get("content-type", ""):
        payload = await request.json()
    else:
        payload = dict(await request.form())

    supplied = token or request.headers.get("x-inbound-token") or (payload.get("google_key") if isinstance(payload, dict) else None)
    if not supplied or not hmac.compare_digest(str(supplied), expected):
        raise HTTPException(status_code=401, detail="Invalid inbound token")

    # Website forms: a hidden "website_url" field that bots fill in marks spam.
    redirect_to = str(payload.pop("redirect", "") or "") if isinstance(payload, dict) else ""
    if isinstance(payload, dict) and str(payload.pop("website_url", "") or "").strip():
        result = {"received": 1, "created": 0, "merged": 0, "duplicates": 0, "lead_ids": [], "errors": ["spam"]}
    else:
        try:
            result = inbound.ingest(payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    if redirect_to.startswith(("https://", "http://")):
        return RedirectResponse(redirect_to, status_code=303)
    return result


@router.post("/integrations/indiamart/sync")
def indiamart_sync():
    return indiamart.sync()


# ------------------------------------------------------- bulk campaigns

class CampaignRequest(BaseModel):
    filters: dict = Field(default_factory=dict)
    channel: Literal["email", "whatsapp"] = "email"
    # One mailbox, "each" (every lead from every connected mailbox) or "all"
    # (the list is split across the connected mailboxes).
    sender: Literal["care", "horeca", "horeca2", "mailbox4", "mailbox5", "all", "each"] = "care"
    skip_already_emailed: bool = True
    best_only: bool = False  # only leads with a good reply chance (grade A / B)
    # Email: start the next batch every day until every mailbox has emailed every lead.
    keep_going: bool = False
    created_by: Optional[str] = Field(default=None, max_length=80)
    name: Optional[str] = Field(default=None, max_length=120)


class PermissionRequest(BaseModel):
    filters: dict = Field(default_factory=dict)
    evidence: str = Field(min_length=10, max_length=500)  # where and how they agreed
    confirmed: bool = False
    created_by: Optional[str] = Field(default=None, max_length=80)


@router.post("/campaigns/whatsapp-permission")
def record_permission(request: PermissionRequest):
    """The team confirms that these enquirers / customers agreed to WhatsApp messages."""
    from .whatsapp_storage import set_lead_consent

    if not request.confirmed or len(request.evidence.strip()) < 10:
        raise HTTPException(status_code=422, detail="Confirm the permission and write where they gave it")
    leads = campaigns.permission_candidates(request.filters)
    who = (request.created_by or "").strip() or "Dashboard"
    for lead in leads:
        set_lead_consent(lead["id"], "OPTED_IN", f"Recorded in bulk by {who}", request.evidence.strip())
    return {"recorded": len(leads)}


@router.post("/campaigns/preview")
def campaign_preview(request: CampaignRequest):
    """Who a bulk email would reach (and who is skipped) for the given filters."""
    try:
        return campaigns.preview(request.filters, request.skip_already_emailed, request.channel, request.sender,
                                 request.best_only)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/campaigns", status_code=202)
def start_campaign(request: CampaignRequest):
    """Email every matching lead with its business-type template + banner."""
    from . import auto_email

    keep_going = request.keep_going and request.channel == "email"
    try:
        created = campaigns.create_campaign(
            request.filters, request.skip_already_emailed, request.created_by, request.name, request.channel,
            request.sender, request.best_only,
        )
    except campaigns.CampaignError as exc:
        if keep_going and "daily sending limit" in str(exc):
            # Nothing fits today: the daily check starts it once the mailboxes have room.
            state = auto_email.start(request.filters, request.sender, request.best_only, request.created_by)
            return {"id": None, "total": 0, "auto": state,
                    "message": "Today's limit is used up: sending starts automatically when the mailboxes have room"}
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if keep_going:
        created["auto"] = auto_email.start(request.filters, request.sender, request.best_only, request.created_by,
                                           created["id"])
    return created


@router.get("/campaigns/auto")
def auto_campaign_status():
    """The "keep sending every day" Email all, if one is on."""
    from . import auto_email

    return auto_email.status()


@router.post("/campaigns/auto/stop")
def auto_campaign_stop():
    from . import auto_email

    return auto_email.stop()


@router.get("/campaigns")
def recent_campaigns(limit: int = Query(default=8, ge=1, le=50)):
    return {"items": campaigns.list_campaigns(limit)}


@router.get("/campaigns/{campaign_id}")
def campaign_detail(campaign_id: int):
    campaign = campaigns.get_campaign(campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.post("/campaigns/{campaign_id}/cancel")
def cancel(campaign_id: int):
    campaign = campaigns.cancel_campaign(campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


# ------------------------------------------------- Gmail sending account

class GmailConnect(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=100)
    from_name: Optional[str] = Field(default="Team Dhampur Green", max_length=80)
    account: Literal["care", "horeca", "horeca2", "mailbox4", "mailbox5"] = "care"


@router.post("/outreach/email/connect")
def connect_gmail(request: GmailConnect):
    """Check the Gmail App Password and switch this mailbox to live sending."""
    try:
        return emailer.connect_gmail(request.username, request.password, request.from_name, request.account)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class MailboxRequest(BaseModel):
    account: Literal["care", "horeca", "horeca2", "mailbox4", "mailbox5"] = "care"


@router.post("/outreach/email/disconnect")
def disconnect_gmail(request: Optional[MailboxRequest] = None):
    return emailer.disconnect_gmail((request or MailboxRequest()).account)


@router.get("/outreach/email/accounts")
def email_accounts():
    """All sending mailboxes with today's usage."""
    out = []
    for account in emailer.accounts_status():
        sent = campaigns.sent_last_24h("email", account["account"])
        out.append({**account, "sent_last_24h": sent,
                    "remaining_today": max(0, campaigns.daily_limit("email") - sent)})
    return {"accounts": out, "daily_limit": campaigns.daily_limit("email")}


class TestEmail(BaseModel):
    to: Optional[str] = Field(default=None, max_length=200)
    account: Literal["care", "horeca", "horeca2", "mailbox4", "mailbox5"] = "care"


@router.post("/outreach/email/test")
def send_test_email(request: TestEmail):
    """Send one sample email (banner included) to check how it looks in the inbox."""
    to = (request.to or emailer.email_settings(request.account)["from_email"]).strip()
    if not emailer.is_valid_email(to):
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    body = (
        "Hello,\n\nThis is a test email from the Dhampur Green lead dashboard. "
        "Outreach emails to leads will look like this, with the banner on top.\n\n"
        "- Sent through your Gmail account, so it also appears in Gmail's Sent folder\n"
        "- Leads that receive an email move to Approached automatically\n\n"
        "Regards,\nTeam Dhampur Green"
    )
    try:
        result = emailer.deliver(messaging.build_lead_email(to, "Test email | Dhampur Green dashboard", body, "other"),
                                 account=request.account)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Test email failed: {exc}") from exc
    return result
