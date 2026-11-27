"""
Outbound email (HTML with the banner embedded inline + plain-text fallback).

EMAIL_MODE=mock (default) writes each email to uploads/outbox/*.eml so it can
be opened in Outlook / Mail to check exactly what would be sent - nothing is
delivered. EMAIL_MODE=smtp sends through the configured SMTP server, e.g.
Google Workspace: SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, an app password.
"""

import os
import re
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

OUTBOX_DIR = Path(os.getenv("EMAIL_OUTBOX_DIR", PROJECT_ROOT / "uploads" / "outbox"))
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def email_settings():
    username = os.getenv("SMTP_USERNAME", "").strip()
    return {
        "mode": os.getenv("EMAIL_MODE", "mock").strip().lower(),
        "host": os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
        "port": int(os.getenv("SMTP_PORT", "587") or 587),
        "username": username,
        "password": os.getenv("SMTP_PASSWORD", ""),
        "from_email": os.getenv("EMAIL_FROM", username or "care@dhampurgreen.com").strip(),
        "from_name": os.getenv("EMAIL_FROM_NAME", "Team Dhampur Green").strip(),
        "reply_to": os.getenv("EMAIL_REPLY_TO", "").strip(),
        "bcc": [a.strip() for a in os.getenv("EMAIL_BCC", "").split(",") if a.strip()],
    }


def email_status():
    cfg = email_settings()
    if cfg["mode"] == "smtp":
        missing = [k for k in ("host", "username", "password") if not cfg[k]]
        if missing:
            return {
                "mode": "smtp", "ready": False, "from": cfg["from_email"],
                "message": f"SMTP is selected but {', '.join('SMTP_' + m.upper() for m in missing)} is missing in .env",
            }
        return {"mode": "smtp", "ready": True, "from": cfg["from_email"], "message": f"Sending as {cfg['from_email']} via {cfg['host']}"}
    return {
        "mode": "mock", "ready": True, "from": cfg["from_email"],
        "message": "Test mode: emails are saved to uploads/outbox as .eml files and not delivered. Set EMAIL_MODE=smtp in .env to send.",
    }


def is_valid_email(address):
    return bool(EMAIL_RE.match(str(address or "").strip()))


def build_message(to, subject, text, html_template, banner_bytes, banner_subtype="jpeg"):
    """html_template must contain {banner_src}; it is replaced with the inline image cid."""
    cfg = email_settings()
    cid = make_msgid(domain=cfg["from_email"].split("@")[-1] or "dhampurgreen.com")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((cfg["from_name"], cfg["from_email"]))
    msg["To"] = to
    if cfg["reply_to"]:
        msg["Reply-To"] = cfg["reply_to"]
    msg["Message-ID"] = make_msgid(domain=cfg["from_email"].split("@")[-1] or "dhampurgreen.com")
    msg.set_content(text)
    msg.add_alternative(html_template.replace("{banner_src}", f"cid:{cid[1:-1]}"), subtype="html")
    msg.get_payload()[1].add_related(
        banner_bytes, maintype="image", subtype=banner_subtype, cid=cid,
        disposition="inline", filename="dhampur-green.jpg",
    )
    return msg


class Mailer:
    """
    One sending session: a single SMTP login reused for many messages (bulk
    campaigns), or the test-mode outbox. Use as a context manager.
    """

    def __init__(self):
        self.cfg = email_settings()
        self.mode = "smtp" if self.cfg["mode"] == "smtp" else "mock"
        self._cm = None
        self._smtp = None

    def __enter__(self):
        status = email_status()
        if not status["ready"]:
            raise RuntimeError(status["message"])
        if self.mode == "smtp":
            self._connect()
        return self

    def _connect(self):
        cfg = self.cfg
        context = ssl.create_default_context()
        if cfg["port"] == 465:
            self._cm = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=30, context=context)
            self._smtp = self._cm.__enter__()
        else:
            self._cm = smtplib.SMTP(cfg["host"], cfg["port"], timeout=30)
            self._smtp = self._cm.__enter__()
            self._smtp.starttls(context=context)
        self._smtp.login(cfg["username"], cfg["password"])

    def _close(self):
        if self._cm is not None:
            try:
                self._cm.__exit__(None, None, None)
            except Exception:
                pass
        self._cm = self._smtp = None

    def send(self, msg, lead_id=None):
        """Send (smtp) or save (mock). Returns {status, provider_id, path?, message}."""
        if self.mode != "smtp":
            OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
            path = OUTBOX_DIR / f"{datetime.now():%Y%m%d-%H%M%S-%f}-lead{lead_id or 'x'}.eml"
            path.write_bytes(bytes(msg))
            return {"status": "MOCK", "provider_id": msg["Message-ID"], "path": str(path),
                    "message": f"Test email saved to {path.name} (not delivered)"}

        recipients = [msg["To"], *self.cfg["bcc"]]
        try:
            self._smtp.send_message(msg, to_addrs=recipients)
        except smtplib.SMTPServerDisconnected:
            # Long campaigns can outlive the server's idle timeout: reconnect once.
            self._close()
            self._connect()
            self._smtp.send_message(msg, to_addrs=recipients)
        return {"status": "SENT", "provider_id": msg["Message-ID"], "message": f"Email sent to {msg['To']}"}

    def __exit__(self, *exc):
        self._close()
        return False


def deliver(msg, lead_id=None):
    """Send one message in its own session."""
    with Mailer() as mailer:
        return mailer.send(msg, lead_id=lead_id)


# ------------------------------------------------- Gmail connection setup

ENV_PATH = PROJECT_ROOT / ".env"
GMAIL_HOST = "smtp.gmail.com"
GMAIL_PORT = 587


def _write_env(values):
    """Persist settings to .env (git-ignored) and apply them to this process."""
    from dotenv import set_key

    ENV_PATH.touch(exist_ok=True)
    for key, value in values.items():
        set_key(str(ENV_PATH), key, value, quote_mode="never")
        os.environ[key] = value


def verify_gmail_login(username, password):
    """Log in to Gmail SMTP without sending anything. Raises ValueError with a helpful hint."""
    context = ssl.create_default_context()
    try:
        with smtplib.SMTP(GMAIL_HOST, GMAIL_PORT, timeout=30) as smtp:
            smtp.starttls(context=context)
            smtp.login(username, password)
    except smtplib.SMTPAuthenticationError as exc:
        raise ValueError(
            "Gmail did not accept this login. Use a 16-letter App Password (not the normal Gmail password); "
            "2-Step Verification must be on for the account, and a Workspace admin must allow App Passwords."
        ) from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise ValueError(f"Could not reach Gmail: {exc}") from exc


def connect_gmail(username, password, from_name="Team Dhampur Green"):
    username = (username or "").strip().lower()
    password = "".join((password or "").split())  # app passwords are shown with spaces
    if not is_valid_email(username):
        raise ValueError("Enter the Gmail / Google Workspace address, e.g. care@dhampurgreen.com")
    if len(password) < 8:
        raise ValueError("Paste the 16-letter App Password")
    verify_gmail_login(username, password)
    _write_env({
        "EMAIL_MODE": "smtp",
        "SMTP_HOST": GMAIL_HOST,
        "SMTP_PORT": str(GMAIL_PORT),
        "SMTP_USERNAME": username,
        "SMTP_PASSWORD": password,
        "EMAIL_FROM": username,
        "EMAIL_FROM_NAME": (from_name or "Team Dhampur Green").strip(),
    })
    return email_status()


def disconnect_gmail():
    """Back to test mode; the saved password is removed."""
    _write_env({"EMAIL_MODE": "mock", "SMTP_PASSWORD": ""})
    return email_status()
