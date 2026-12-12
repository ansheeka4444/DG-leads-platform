"""
Delight Foods' own mailboxes (Mailbox 1-5), each connected with "Login with Google" (Google Workspace /
Gmail, e.g. support@delightfoods.com). Kept apart from the Dhampur Green mailboxes on purpose: nothing
here reads or uses care@ / horeca@ or the Dhampur .env SMTP settings.

With the https://mail.google.com/ permission a connected mailbox can
  * hold a ready email (persona banner inline) in its Drafts, for hand-sent mail
  * send through smtp.gmail.com (XOAUTH2)
  * be read for replies through imap.gmail.com (XOAUTH2)
The Google OAuth client is the one saved in Studio > Channels (the same one YouTube uses).
"""

import base64
import os
import time
from datetime import datetime
from urllib.parse import urlencode

import requests

from . import store

SLOTS = (1, 2, 3, 4, 5)
SCOPES = "https://mail.google.com/ openid email"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
DEFAULT_LIMIT = 40


def _key(slot):
    return f"delight_mailbox:{int(slot)}"


def _migrate():
    old = store.get_setting("gmail:oauth")
    if old and old.get("refresh_token") and not store.get_setting(_key(1)):
        store.set_setting(_key(1), old)
    if old is not None:
        store.set_setting("gmail:oauth", None)


def client():
    """The mailboxes' own Google login app (Delight Foods Studio project). Kept apart from the YouTube one,
    so connecting mailboxes never disturbs the YouTube channel."""
    own = (str(store.get_setting("delight_gmail_client_id", "") or ""), str(store.get_setting("delight_gmail_client_secret", "") or ""))
    if all(own):
        cid, secret = own
    else:
        cid = os.getenv("DELIGHT_GOOGLE_CLIENT_ID", "").strip() or str(store.get_setting("social_google_client_id", "") or "")
        secret = (os.getenv("DELIGHT_GOOGLE_CLIENT_SECRET", "").strip()
                  or str(store.get_setting("social_google_client_secret", "") or ""))
    return cid.strip(), secret.strip()


def own_client():
    return bool(store.get_setting("delight_gmail_client_id", "") and store.get_setting("delight_gmail_client_secret", ""))


def set_client(client_id, client_secret):
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise ValueError("That does not look like a Google Client ID (it ends with .apps.googleusercontent.com).")
    if len(client_secret) < 10:
        raise ValueError("Paste the Client Secret too.")
    store.set_setting("delight_gmail_client_id", client_id)
    store.set_setting("delight_gmail_client_secret", client_secret)


def creds(slot):
    return store.get_setting(_key(slot), {}) or {}


def connected_slots():
    _migrate()
    return [s for s in SLOTS if creds(s).get("refresh_token")]


def connected(slot=None):
    return bool(creds(slot).get("refresh_token")) if slot else bool(connected_slots())


def address(slot):
    return creds(slot).get("email", "")


def limit(slot):
    return int(store.get_setting(f"delight_mailbox_limit:{int(slot)}", DEFAULT_LIMIT))


def set_limit(slot, value):
    store.set_setting(f"delight_mailbox_limit:{int(slot)}", max(0, min(int(value), 500)))


def sent_today(slot):
    with store.connect() as con:
        con.execute("CREATE TABLE IF NOT EXISTS mailbox_log (id INTEGER PRIMARY KEY, slot INTEGER, address TEXT, "
                    "lead_id INTEGER, created_at TEXT)")
    return store.one("SELECT COUNT(*) n FROM mailbox_log WHERE slot=? AND created_at >= ?",
                     (int(slot), datetime.now().strftime("%Y-%m-%d")))["n"]


def left_today(slot):
    return max(0, limit(slot) - sent_today(slot))


def record(slot, lead_id):
    sent_today(slot)  # makes sure the table exists
    with store.connect() as con:
        con.execute("INSERT INTO mailbox_log(slot, address, lead_id, created_at) VALUES(?,?,?,?)",
                    (int(slot), address(slot), lead_id, store.now()))


def boxes():
    """The five Delight mailbox slots, as the Studio shows them."""
    _migrate()
    out = []
    for s in SLOTS:
        c = creds(s)
        on = bool(c.get("refresh_token"))
        out.append({"slot": s, "label": f"Mailbox {s}", "connected": on, "address": c.get("email", ""),
                    "limit": limit(s), "sent_today": sent_today(s) if on else 0,
                    "left": left_today(s) if on else 0, "error": c.get("error", "")})
    return out


def authorize_url(redirect_uri, state, hint=""):
    cid, secret = client()
    if not (cid and secret):
        raise ValueError("Save the Google Client ID and Secret in Channels (YouTube card) first.")
    params = {"client_id": cid, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPES,
              "access_type": "offline", "prompt": "consent select_account", "state": state}
    if hint:
        params["login_hint"] = hint
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


def finish(slot, code, redirect_uri):
    cid, secret = client()
    tokens = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": cid, "client_secret": secret, "code": code, "redirect_uri": redirect_uri,
        "grant_type": "authorization_code"}, timeout=30).json()
    if not tokens.get("access_token"):
        raise ValueError(tokens.get("error_description") or tokens.get("error") or "Google token exchange failed.")
    if "https://mail.google.com/" not in tokens.get("scope", ""):
        raise ValueError("Gmail permission was not granted. Log in again and tick the Gmail box.")
    profile = requests.get(f"{API}/profile", headers={"Authorization": "Bearer " + tokens["access_token"]},
                           timeout=30).json()
    email = (profile.get("emailAddress") or "").lower()
    if not email:
        raise ValueError(profile.get("error", {}).get("message") or
                         "Gmail API did not answer. Enable the Gmail API in the Google Cloud project.")
    if email.endswith("@dhampurgreen.com"):
        raise ValueError(f"{email} is a Dhampur Green mailbox. Delight Foods mailboxes must be Delight addresses "
                         "(for example support@delightfoods.com).")
    for other in SLOTS:
        if other != int(slot) and address(other).lower() == email:
            raise ValueError(f"{email} is already Mailbox {other}.")
    old = creds(slot)
    refresh = tokens.get("refresh_token") or (old.get("refresh_token") if old.get("email") == email else None)
    if not refresh:
        raise ValueError("Google did not return offline access. Log in again.")
    store.set_setting(_key(slot), {"email": email, "access_token": tokens["access_token"], "refresh_token": refresh,
                                   "expires_at": int(time.time()) + int(tokens.get("expires_in", 3600))})
    return email


def disconnect(slot):
    store.set_setting(_key(slot), {})


def token(slot):
    c = creds(slot)
    if not c.get("refresh_token"):
        raise ValueError(f"Mailbox {slot} is not connected.")
    if c.get("access_token") and int(c.get("expires_at", 0)) > time.time() + 120:
        return c["access_token"]
    cid, secret = client()
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": cid, "client_secret": secret, "refresh_token": c["refresh_token"],
        "grant_type": "refresh_token"}, timeout=30).json()
    if not r.get("access_token"):
        c["error"] = "Login expired: press Login again"
        store.set_setting(_key(slot), c)
        raise ValueError(f"Mailbox {slot} login expired: " + (r.get("error_description") or r.get("error") or "log in again"))
    c.update(access_token=r["access_token"], expires_at=int(time.time()) + int(r.get("expires_in", 3600)), error="")
    store.set_setting(_key(slot), c)
    return c["access_token"]


def xoauth2(slot):
    """SASL XOAUTH2 string for smtplib / imaplib."""
    return f"user={address(slot)}\x01auth=Bearer {token(slot)}\x01\x01"


def create_draft(msg, slot):
    """Put the message into this mailbox's Gmail Drafts; returns (draft id, link that opens it)."""
    raw = base64.urlsafe_b64encode(bytes(msg)).decode()
    r = requests.post(f"{API}/drafts", headers={"Authorization": "Bearer " + token(slot)},
                      json={"message": {"raw": raw}}, timeout=60)
    data = r.json() if r.content else {}
    if not r.ok:
        raise ValueError("Gmail draft failed: " + (data.get("error", {}).get("message") or str(r.status_code)))
    return data["id"], f"https://mail.google.com/mail/?authuser={address(slot)}#drafts?compose={data['message']['id']}"
