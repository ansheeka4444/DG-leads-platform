import hashlib
import mimetypes
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

from .config import PROJECT_ROOT


load_dotenv(PROJECT_ROOT / ".env")

ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
}

MAX_IMAGE_SIZE = 5 * 1024 * 1024
REQUEST_TIMEOUT = 30


def get_whatsapp_config():
    return {
        # QuickReply is used automatically once its client ID is in .env.
        "mode": (os.getenv("WHATSAPP_MODE", "").strip().lower()
                 or ("quickreply" if os.getenv("QUICKREPLY_CLIENT_ID", "").strip() else "mock")),
        "access_token": os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip(),
        "phone_number_id": os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip(),
        "business_account_id": os.getenv(
            "WHATSAPP_BUSINESS_ACCOUNT_ID", ""
        ).strip(),
        "api_version": os.getenv(
            "WHATSAPP_API_VERSION", "v23.0"
        ).strip(),
        "template_name": os.getenv(
            "WHATSAPP_TEMPLATE_NAME", ""
        ).strip(),
        "template_language": os.getenv(
            "WHATSAPP_TEMPLATE_LANGUAGE", "en_US"
        ).strip(),
    }


def get_provider_status():
    config = get_whatsapp_config()
    mode = config["mode"]

    if mode == "quickreply":
        from . import quickreply

        st = quickreply.status()
        return {"mode": "quickreply", "ready": st["ready"], "message": st["message"]}

    if mode not in ("mock", "real"):
        return {
            "mode": mode,
            "ready": False,
            "message": "Invalid WHATSAPP_MODE. Use mock or real.",
        }

    if mode == "mock":
        return {
            "mode": "mock",
            "ready": True,
            "message": "Mock mode active. No real WhatsApp messages will be sent.",
        }

    required = [
        "access_token",
        "phone_number_id",
        "template_name",
    ]
    missing = [key for key in required if not config[key]]

    return {
        "mode": "real",
        "ready": not missing,
        "message": (
            "Meta Cloud API configuration is ready."
            if not missing
            else "Missing configuration: " + ", ".join(missing)
        ),
    }


def validate_image(image_path):
    path = Path(image_path)

    if not path.is_file():
        raise ValueError("Image file not found.")

    size = path.stat().st_size
    if size <= 0:
        raise ValueError("Image file is empty.")

    if size > MAX_IMAGE_SIZE:
        raise ValueError("Image size must not exceed 5 MB.")

    mime_type, _ = mimetypes.guess_type(path.name)

    if mime_type not in ALLOWED_IMAGE_TYPES:
        raise ValueError("Only JPEG, PNG and WEBP images are supported.")

    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    return {
        "path": str(path),
        "mime_type": mime_type,
        "size": size,
        "sha256": digest,
    }


def normalize_whatsapp_phone(phone):
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())

    if len(digits) < 10 or len(digits) > 15:
        raise ValueError("Phone number must contain 10 to 15 digits.")

    return digits


def _graph_url(config, endpoint):
    version = config["api_version"].strip("/")
    return f"https://graph.facebook.com/{version}/{endpoint}"


def _meta_request(method, url, config, **kwargs):
    headers = kwargs.pop("headers", {})
    headers["Authorization"] = "Bearer " + config["access_token"]

    try:
        response = requests.request(
            method,
            url,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            **kwargs,
        )
    except requests.RequestException:
        raise RuntimeError("Could not connect to the Meta WhatsApp API.")

    try:
        data = response.json()
    except ValueError:
        data = {}

    if not response.ok:
        error = data.get("error", {})
        message = error.get("message", "Meta API request failed.")
        raise RuntimeError(f"Meta API error: {message}")

    return data


def upload_media(image_path):
    config = get_whatsapp_config()
    image = validate_image(image_path)

    if config["mode"] == "mock":
        return {
            "media_id": "mock-" + image["sha256"][:16],
            "mode": "mock",
        }

    status = get_provider_status()
    if not status["ready"]:
        raise RuntimeError(status["message"])

    url = _graph_url(
        config,
        f"{config['phone_number_id']}/media",
    )

    with open(image["path"], "rb") as image_file:
        data = _meta_request(
            "POST",
            url,
            config,
            data={"messaging_product": "whatsapp"},
            files={
                "file": (
                    Path(image["path"]).name,
                    image_file,
                    image["mime_type"],
                )
            },
        )

    media_id = data.get("id")
    if not media_id:
        raise RuntimeError("Meta API did not return a media ID.")

    return {
        "media_id": media_id,
        "mode": "real",
    }


def send_image_template(phone, media_id):
    config = get_whatsapp_config()
    number = normalize_whatsapp_phone(phone)

    if not media_id:
        raise ValueError("A valid image media ID is required.")

    if config["mode"] == "mock":
        return {
            "status": "MOCK_SENT",
            "provider_message_id": None,
            "mode": "mock",
        }

    status = get_provider_status()
    if not status["ready"]:
        raise RuntimeError(status["message"])

    url = _graph_url(
        config,
        f"{config['phone_number_id']}/messages",
    )

    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": number,
        "type": "template",
        "template": {
            "name": config["template_name"],
            "language": {
                "code": config["template_language"],
            },
            "components": [
                {
                    "type": "header",
                    "parameters": [
                        {
                            "type": "image",
                            "image": {
                                "id": media_id,
                            },
                        }
                    ],
                }
            ],
        },
    }

    data = _meta_request(
        "POST",
        url,
        config,
        json=payload,
    )

    messages = data.get("messages", [])
    message_id = messages[0].get("id") if messages else None

    if not message_id:
        raise RuntimeError("Meta API did not confirm message acceptance.")

    return {
        "status": "SENT",
        "provider_message_id": message_id,
        "mode": "real",
    }
