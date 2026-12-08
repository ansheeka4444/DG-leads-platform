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


# Sending mailbox slots. Any email address can be connected to any slot (and
# replaced later). Slot 1 keeps the original SMTP_* / EMAIL_FROM keys; the
# others use the same keys with a suffix (SMTP_USERNAME_HORECA, ...). Slot ids
# never change, so the history of which mailbox sent what stays correct.
ACCOUNTS = {
    "care": {"label": "Mailbox 1", "suffix": "", "default": "care@dhampurgreen.com"},
    "horeca": {"label": "Mailbox 2", "suffix": "_HORECA", "default": "horeca@dhampurgreen.com"},
    "horeca2": {"label": "Mailbox 3", "suffix": "_HORECA2", "default": "horeca2@dhampurgreen.com"},
    "mailbox4": {"label": "Mailbox 4", "suffix": "_MAILBOX4", "default": ""},
    "mailbox5": {"label": "Mailbox 5", "suffix": "_MAILBOX5", "default": ""},
}
ACCOUNT_KEYS = tuple(ACCOUNTS)
DEFAULT_ACCOUNT = "care"


def account_key(account):
    return account if account in ACCOUNTS else DEFAULT_ACCOUNT


def email_settings(account=DEFAULT_ACCOUNT):
    meta = ACCOUNTS[account_key(account)]
    sfx = meta["suffix"]
    username = os.getenv(f"SMTP_USERNAME{sfx}", "").strip()
    return {
        "account": account_key(account),
        "mode": os.getenv("EMAIL_MODE", "mock").strip().lower(),
        "host": os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
        "port": int(os.getenv("SMTP_PORT", "587") or 587),
        "username": username,
        "password": os.getenv(f"SMTP_PASSWORD{sfx}", ""),
        "from_email": os.getenv(f"EMAIL_FROM{sfx}", username or meta["default"]).strip(),
        "from_name": os.getenv(f"EMAIL_FROM_NAME{sfx}", "").strip() or os.getenv("EMAIL_FROM_NAME", "Team Dhampur Green").strip(),
        "reply_to": os.getenv("EMAIL_REPLY_TO", "").strip(),
        "bcc": [a.strip() for a in os.getenv("EMAIL_BCC", "").split(",") if a.strip()],
    }


def email_status(account=DEFAULT_ACCOUNT):
    cfg = email_settings(account)
    if cfg["mode"] == "smtp":
        missing = [k for k in ("host", "username", "password") if not cfg[k]]
        if missing:
            label = ACCOUNTS[cfg["account"]]["label"]
            address = f" ({cfg['from_email']})" if cfg["from_email"] else ""
            return {
                "mode": "smtp", "ready": False, "from": cfg["from_email"], "account": cfg["account"],
                "message": f"{label}{address} is not connected yet: add its Gmail App Password",
            }
        return {"mode": "smtp", "ready": True, "from": cfg["from_email"], "account": cfg["account"],
                "message": f"Sending as {cfg['from_email']} via {cfg['host']}"}
    return {
        "mode": "mock", "ready": True, "from": cfg["from_email"], "account": cfg["account"],
        "message": "Test mode: emails are saved to uploads/outbox as .eml files and not delivered. Set EMAIL_MODE=smtp in .env to send.",
    }


def accounts_status():
    """Every sending mailbox with its connection state."""
    out = []
    for key, meta in ACCOUNTS.items():
        cfg = email_settings(key)
        st = email_status(key)
        out.append({
            "account": key, "label": meta["label"], "address": cfg["from_email"],
            "connected": bool(cfg["username"] and cfg["password"]), "ready": st["ready"] and st["mode"] == "smtp",
            "mode": st["mode"], "message": st["message"],
        })
    return out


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
    msg["List-Unsubscribe"] = f"<mailto:{cfg['from_email']}?subject=unsubscribe>"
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

    def __init__(self, account=DEFAULT_ACCOUNT):
        self.account = account_key(account)
        self.cfg = email_settings(self.account)
        self.mode = "smtp" if self.cfg["mode"] == "smtp" else "mock"
        self._cm = None
        self._smtp = None

    def __enter__(self):
        status = email_status(self.account)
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
        # Messages are built with the default sender: show this mailbox instead.
        sender = formataddr((self.cfg["from_name"], self.cfg["from_email"]))
        if msg["From"] != sender:
            del msg["From"]
            msg["From"] = sender
            del msg["List-Unsubscribe"]
            msg["List-Unsubscribe"] = f"<mailto:{self.cfg['from_email']}?subject=unsubscribe>"
        if self.mode != "smtp":
            OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
            path = OUTBOX_DIR / f"{datetime.now():%Y%m%d-%H%M%S-%f}-lead{lead_id or 'x'}.eml"
            path.write_bytes(bytes(msg))
            return {"status": "MOCK", "provider_id": msg["Message-ID"], "path": str(path),
                    "message": f"Test email saved to {path.name} (not delivered)"}

        recipients = [msg["To"], *self.cfg["bcc"]]
        try:
            self._smtp.send_message(msg, to_addrs=recipients)
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPResponseException) as exc:
            # Long campaigns can outlive the server's idle timeout ("421" /
            # "451 4.4.2 Timeout - closing connection"): reconnect and try once
            # more. A 4xx answer means Gmail did not take the message, so this
            # never sends it twice; permanent 5xx errors are raised as they are.
            code = getattr(exc, "smtp_code", None)
            if code is not None and not 400 <= code < 500:
                raise
            self._close()
            self._connect()
            self._smtp.send_message(msg, to_addrs=recipients)
        return {"status": "SENT", "provider_id": msg["Message-ID"], "message": f"Email sent to {msg['To']}"}

    def __exit__(self, *exc):
        self._close()
        return False


def deliver(msg, lead_id=None, account=DEFAULT_ACCOUNT):
    """Send one message in its own session."""
    with Mailer(account) as mailer:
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


LOGIN_REJECTED = (
    "Gmail did not accept this login for {user}. Use that mailbox's 16-letter App Password, not its normal Google "
    "password: sign in to Google as {user}, turn on 2-Step Verification, then create one at "
    "myaccount.google.com/apppasswords. If App passwords is missing, the Google Workspace admin must allow it "
    "for this user, and the address must be a real mailbox (not only a group or alias)."
)


def verify_gmail_login(username, password):
    """Log in to Gmail SMTP without sending anything. Raises ValueError with a helpful hint."""
    context = ssl.create_default_context()
    try:
        smtp = smtplib.SMTP(GMAIL_HOST, GMAIL_PORT, timeout=30)
    except OSError as exc:
        raise ValueError(f"Could not reach Gmail (check the internet connection): {exc}") from exc
    try:
        smtp.starttls(context=context)
        smtp.login(username, password)
    except (smtplib.SMTPAuthenticationError, smtplib.SMTPServerDisconnected) as exc:
        # Gmail now often just closes the connection on a wrong login instead of replying 535.
        raise ValueError(LOGIN_REJECTED.format(user=username)) from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise ValueError(f"Could not reach Gmail: {exc}") from exc
    finally:
        try:
            smtp.quit()
        except Exception:
            pass


def connect_gmail(username, password, from_name="Team Dhampur Green", account=DEFAULT_ACCOUNT):
    account = account_key(account)
    sfx = ACCOUNTS[account]["suffix"]
    username = (username or "").strip().lower()
    password = "".join((password or "").split())  # app passwords are shown with spaces
    if not is_valid_email(username):
        raise ValueError("Enter the Gmail / Google Workspace address, e.g. care@dhampurgreen.com")
    if not re.fullmatch(r"[A-Za-z]{16}", password):
        raise ValueError(
            f"That is not an App Password ({len(password)} characters). Gmail App Passwords are exactly 16 letters, "
            f"shown as 4 groups of 4 (for example 'abcd efgh ijkl mnop'). Create one for {username} at "
            "myaccount.google.com/apppasswords while signed in as that mailbox."
        )
    verify_gmail_login(username, password)
    _write_env({
        "EMAIL_MODE": "smtp",
        "SMTP_HOST": GMAIL_HOST,
        "SMTP_PORT": str(GMAIL_PORT),
        f"SMTP_USERNAME{sfx}": username,
        f"SMTP_PASSWORD{sfx}": password,
        f"EMAIL_FROM{sfx}": username,
        f"EMAIL_FROM_NAME{sfx}": (from_name or "Team Dhampur Green").strip(),
    })
    return email_status(account)


def disconnect_gmail(account=DEFAULT_ACCOUNT):
    """Remove this mailbox's saved password. Email stays live while any other
    mailbox is connected; with none left the dashboard goes back to test mode."""
    account = account_key(account)
    values = {f"SMTP_PASSWORD{ACCOUNTS[account]['suffix']}": ""}
    _write_env(values)
    if not any(email_settings(a)["password"] for a in ACCOUNTS):
        _write_env({"EMAIL_MODE": "mock"})
    return email_status(account)


def build_reply_message(to, subject, text, in_reply_to=None):
    """A short plain-text email in an existing thread ("Re: ..."): no banner,
    so it reads like a personal note, and Gmail / Outlook show it under the
    first email (In-Reply-To / References)."""
    cfg = email_settings()
    msg = EmailMessage()
    msg["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    msg["From"] = formataddr((cfg["from_name"], cfg["from_email"]))
    msg["To"] = to
    if cfg["reply_to"]:
        msg["Reply-To"] = cfg["reply_to"]
    msg["Message-ID"] = make_msgid(domain=cfg["from_email"].split("@")[-1] or "dhampurgreen.com")
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg["List-Unsubscribe"] = f"<mailto:{cfg['from_email']}?subject=unsubscribe>"
    msg.set_content(text)
    return msg
