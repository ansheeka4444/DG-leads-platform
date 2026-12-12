"""
The support@delightfoods.com Gmail, connected with "Login with Google" (no App Password needed).

With the https://mail.google.com/ permission the Studio can
  * put a ready email (persona picture inline + text) into Gmail Drafts and open it, for hand-sent mail
  * send the automatic persona emails through smtp.gmail.com (XOAUTH2) as support@
  * read replies through imap.gmail.com (XOAUTH2)
The Google OAuth client is the one saved in Studio > Channels (the same one YouTube uses).
"""

import base64
import os
import time
from urllib.parse import urlencode

import requests

from . import store

SETTING = "gmail:oauth"
STATE = "gmail_oauth_state"
SCOPES = "https://mail.google.com/ openid email"
API = "https://gmail.googleapis.com/gmail/v1/users/me"


def client():
    cid = os.getenv("DELIGHT_GOOGLE_CLIENT_ID", "").strip() or str(store.get_setting("social_google_client_id", "") or "")
    secret = (os.getenv("DELIGHT_GOOGLE_CLIENT_SECRET", "").strip()
              or str(store.get_setting("social_google_client_secret", "") or ""))
    return cid.strip(), secret.strip()


def creds():
    return store.get_setting(SETTING, {}) or {}


def connected():
    return bool(creds().get("refresh_token"))


def address():
    return creds().get("email", "")


def authorize_url(redirect_uri, state, hint="support@delightfoods.com"):
    cid, secret = client()
    if not (cid and secret):
        raise ValueError("Save the Google Client ID and Secret in Channels (YouTube card) first.")
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": cid, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "login_hint": hint, "state": state})


def finish(code, redirect_uri):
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
    email = profile.get("emailAddress")
    if not email:
        raise ValueError(profile.get("error", {}).get("message") or
                         "Gmail API did not answer. Enable the Gmail API in the Google Cloud project.")
    refresh = tokens.get("refresh_token") or (creds().get("refresh_token") if creds().get("email") == email else None)
    if not refresh:
        raise ValueError("Google did not return offline access. Log in again.")
    store.set_setting(SETTING, {"email": email, "access_token": tokens["access_token"], "refresh_token": refresh,
                                "expires_at": int(time.time()) + int(tokens.get("expires_in", 3600))})
    return email


def disconnect():
    store.set_setting(SETTING, {})


def token():
    c = creds()
    if not c.get("refresh_token"):
        raise ValueError("Gmail (support@) is not connected.")
    if c.get("access_token") and int(c.get("expires_at", 0)) > time.time() + 120:
        return c["access_token"]
    cid, secret = client()
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": cid, "client_secret": secret, "refresh_token": c["refresh_token"],
        "grant_type": "refresh_token"}, timeout=30).json()
    if not r.get("access_token"):
        raise ValueError("Gmail login expired: " + (r.get("error_description") or r.get("error") or "log in again"))
    c.update(access_token=r["access_token"], expires_at=int(time.time()) + int(r.get("expires_in", 3600)))
    store.set_setting(SETTING, c)
    return c["access_token"]


def xoauth2():
    """SASL XOAUTH2 string for smtplib / imaplib."""
    return f"user={address()}\x01auth=Bearer {token()}\x01\x01"


def create_draft(msg):
    """Put the message into Gmail Drafts; returns (draft id, link that opens it in Gmail)."""
    raw = base64.urlsafe_b64encode(bytes(msg)).decode()
    r = requests.post(f"{API}/drafts", headers={"Authorization": "Bearer " + token()},
                      json={"message": {"raw": raw}}, timeout=60)
    data = r.json() if r.content else {}
    if not r.ok:
        raise ValueError("Gmail draft failed: " + (data.get("error", {}).get("message") or str(r.status_code)))
    mid = data["message"]["id"]
    return data["id"], f"https://mail.google.com/mail/?authuser={address()}#drafts?compose={mid}"
