import hashlib
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .config import PROJECT_ROOT
from .storage import get_connection, get_lead_by_id
from .whatsapp import (
    get_provider_status,
    get_whatsapp_config,
    validate_image,
    upload_media,
    send_image_template,
)
from .whatsapp_storage import (
    set_lead_consent,
    get_consent_management_leads,
    count_consent_management_leads,
    get_consent_eligible_leads,
    count_consent_eligible_leads,
    create_campaign,
    get_campaign,
    list_campaigns,
    get_campaign_messages,
    queue_campaign_recipients,
    update_campaign_status,
    update_message_status,
    get_queued_campaign_messages,
)


router = APIRouter(prefix="/whatsapp", tags=["WhatsApp Campaigns"])

UPLOAD_DIR = PROJECT_ROOT / "uploads" / "whatsapp"
MAX_UPLOAD_SIZE = 5 * 1024 * 1024

IMAGE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


class ConsentRequest(BaseModel):
    consent_status: Literal["OPTED_IN", "OPTED_OUT"]
    consent_source: str = Field(min_length=3, max_length=150)
    consent_evidence: str | None = Field(default=None, max_length=1000)
    consent_confirmed: bool = False


class QueueRequest(BaseModel):
    lead_ids: list[int] = Field(min_length=1, max_length=500)


@router.get("/status")
def whatsapp_status():
    return {
        "provider": get_provider_status(),
        "eligible_contacts": count_consent_eligible_leads(),
    }


@router.get("/contacts")
def whatsapp_contacts(
    limit: int = 500,
    offset: int = 0,
):
    return {
        "total": count_consent_eligible_leads(),
        "items": get_consent_eligible_leads(limit, offset),
    }


@router.get("/consent-contacts")
def whatsapp_consent_contacts(
    limit: int = 500,
    offset: int = 0,
):
    return {
        "total": count_consent_management_leads(),
        "items": get_consent_management_leads(limit, offset),
    }


@router.post("/consent/{lead_id}")
def update_lead_consent(lead_id: int, request: ConsentRequest):
    if request.consent_status == "OPTED_IN":
        if not request.consent_confirmed:
            raise HTTPException(
                status_code=400,
                detail="Confirm that documented WhatsApp marketing consent exists.",
            )
        if not request.consent_evidence or not request.consent_evidence.strip():
            raise HTTPException(
                status_code=400,
                detail="Evidence or reference for opt-in consent is required.",
            )

    try:
        set_lead_consent(
            lead_id=lead_id,
            consent_status=request.consent_status,
            consent_source=request.consent_source,
            consent_evidence=request.consent_evidence,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "lead_id": lead_id,
        "consent_status": request.consent_status,
        "message": "Consent record updated.",
    }


@router.get("/campaigns")
def whatsapp_campaign_history():
    return {"items": list_campaigns()}


@router.get("/campaigns/{campaign_id}/image")
def whatsapp_campaign_image(campaign_id: int):
    campaign = get_campaign(campaign_id)

    if not campaign or not campaign.get("image_path"):
        raise HTTPException(status_code=404, detail="Campaign image not found.")

    try:
        image_path = Path(campaign["image_path"]).resolve()
        upload_root = UPLOAD_DIR.resolve()
        image_path.relative_to(upload_root)
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Campaign image not found.")

    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="Campaign image not found.")

    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }

    media_type = media_types.get(image_path.suffix.lower())
    if not media_type:
        raise HTTPException(status_code=404, detail="Unsupported campaign image.")

    return FileResponse(image_path, media_type=media_type)


@router.post("/campaigns")
async def create_whatsapp_campaign(
    campaign_name: str = Form(..., min_length=2, max_length=120),
    image: UploadFile = File(...),
):
    content_type = (image.content_type or "").lower()

    if content_type not in IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Upload a JPEG, PNG or WEBP image.",
        )

    content = await image.read(MAX_UPLOAD_SIZE + 1)

    if not content:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")

    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Image size must not exceed 5 MB.",
        )

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    filename = f"{uuid.uuid4().hex}{IMAGE_EXTENSIONS[content_type]}"
    image_path = UPLOAD_DIR / filename

    try:
        image_path.write_bytes(content)
        image_info = validate_image(image_path)

        config = get_whatsapp_config()
        campaign_id = create_campaign(
            campaign_name=campaign_name.strip(),
            image_path=str(image_path),
            image_sha256=hashlib.sha256(content).hexdigest(),
            template_name=config["template_name"] or None,
            template_language=config["template_language"],
            mode=config["mode"],
        )

        return {
            "campaign_id": campaign_id,
            "campaign_name": campaign_name.strip(),
            "image_size": image_info["size"],
            "status": "DRAFT",
            "message": "Campaign draft created. Select opted-in recipients next.",
        }

    except Exception:
        image_path.unlink(missing_ok=True)
        raise


@router.post("/campaigns/{campaign_id}/queue")
def queue_whatsapp_campaign(campaign_id: int, request: QueueRequest):
    try:
        count = queue_campaign_recipients(
            campaign_id,
            request.lead_ids,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "campaign_id": campaign_id,
        "queued_recipients": count,
        "status": "QUEUED",
        "message": "Recipients queued after consent verification.",
    }


@router.post("/campaigns/{campaign_id}/send")
def send_whatsapp_campaign(campaign_id: int):
    campaign = get_campaign(campaign_id)

    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")

    if campaign["status"] != "QUEUED":
        raise HTTPException(
            status_code=400,
            detail="Only queued campaigns can be sent.",
        )

    provider = get_provider_status()

    if not provider["ready"]:
        raise HTTPException(status_code=400, detail=provider["message"])

    image_path = Path(campaign["image_path"]).resolve()

    try:
        image_path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid campaign image path.")

    try:
        validate_image(image_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    recipients = get_queued_campaign_messages(campaign_id)
    eligible_ids = {item["message_id"] for item in recipients}

    all_messages = get_campaign_messages(campaign_id)

    # Suppress recipients who opted out after the campaign was queued.
    for message in all_messages:
        if message["status"] == "QUEUED" and message["id"] not in eligible_ids:
            update_message_status(message["id"], "OPTED_OUT")

    if not recipients:
        update_campaign_status(campaign_id, "FAILED")
        raise HTTPException(
            status_code=400,
            detail="No recipients remain eligible. Check consent records.",
        )

    update_campaign_status(campaign_id, "SENDING")

    sent_count = 0
    failed_count = 0

    try:
        media = upload_media(image_path)
    except Exception as exc:
        for recipient in recipients:
            update_message_status(
                recipient["message_id"],
                "FAILED",
                error_message=str(exc)[:500],
            )
        update_campaign_status(campaign_id, "FAILED")
        raise HTTPException(
            status_code=502,
            detail=f"Image upload failed: {exc}",
        )

    for recipient in recipients:
        message_id = recipient["message_id"]
        lead_id = recipient["lead_id"]

        # Recheck consent immediately before attempting each send.
        with get_connection() as con:
            consent = con.execute("""
                SELECT consent_status
                FROM whatsapp_consent
                WHERE lead_id = ?
            """, (lead_id,)).fetchone()

        if consent is None or consent["consent_status"] != "OPTED_IN":
            update_message_status(message_id, "OPTED_OUT")
            continue

        update_message_status(message_id, "SENDING")

        try:
            result = send_image_template(
                recipient["phone"],
                media["media_id"],
            )

            update_message_status(
                message_id,
                result["status"],
                provider_message_id=result.get("provider_message_id"),
            )

            sent_count += 1

        except Exception as exc:
            update_message_status(
                message_id,
                "FAILED",
                error_message=str(exc)[:500],
            )
            failed_count += 1

    final_status = (
        "COMPLETED" if sent_count and not failed_count
        else "PARTIAL" if sent_count
        else "FAILED"
    )

    update_campaign_status(campaign_id, final_status)

    return {
        "campaign_id": campaign_id,
        "status": final_status,
        "successful_attempts": sent_count,
        "failed_attempts": failed_count,
        "mode": provider["mode"],
        "message": (
            "Mock attempts recorded; no real WhatsApp messages were sent."
            if provider["mode"] == "mock"
            else "Meta accepted the successful message requests. Delivery status may update separately."
        ),
    }


@router.get("/campaigns/{campaign_id}/messages")
def whatsapp_campaign_messages(campaign_id: int):
    if get_campaign(campaign_id) is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")

    return {
        "campaign_id": campaign_id,
        "items": get_campaign_messages(campaign_id),
    }

@router.post("/leads/{lead_id}/send-image")
def send_image_to_single_lead(lead_id: int):
    lead = get_lead_by_id(lead_id)

    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found.")

    phone = lead.get("phone")
    if not phone or not str(phone).strip():
        raise HTTPException(
            status_code=400,
            detail="This lead does not have a phone number.",
        )

    # Require documented opt-in before any promotional send.
    with get_connection() as con:
        consent = con.execute("""
            SELECT consent_status
            FROM whatsapp_consent
            WHERE lead_id = ?
        """, (lead_id,)).fetchone()

    if consent is None or consent["consent_status"] != "OPTED_IN":
        raise HTTPException(
            status_code=403,
            detail="WhatsApp consent is required before sending an image.",
        )

    provider = get_provider_status()
    if not provider["ready"]:
        raise HTTPException(status_code=400, detail=provider["message"])

    # Use the most recently created campaign that has an image.
    campaigns = list_campaigns(limit=50)
    campaign = next(
        (item for item in campaigns if item.get("image_path")),
        None,
    )

    if campaign is None:
        raise HTTPException(
            status_code=404,
            detail="No uploaded campaign image found. Upload an image first.",
        )

    image_path = Path(campaign["image_path"]).resolve()

    try:
        image_path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid campaign image path.",
        )

    try:
        validate_image(image_path)
        media = upload_media(image_path)
        result = send_image_template(phone, media["media_id"])
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="WhatsApp image send failed. Check provider configuration and logs.",
        )

    return {
        "lead_id": lead_id,
        "campaign_id": campaign["id"],
        "status": result["status"],
        "mode": provider["mode"],
        "message": (
            "Mock attempt completed; no real WhatsApp message was sent."
            if provider["mode"] == "mock"
            else "Meta accepted the message request. Delivery status may update separately."
        ),
    }
