"""
Password login for the dashboard when it is reachable from the internet.

Set DASHBOARD_PASSWORD in .env to switch it on (empty = no login, the old
behaviour on a private PC). Every page and API call then needs the session
cookie that /login sets after the right password; only the login page, the
health check, persona banner images and the token-protected QuickReply
webhook stay open. The cookie is signed (HMAC) and lasts 30 days.
Changing the password logs everybody out.
"""

import hashlib
import hmac
import html
import os
import time
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

COOKIE = "dg_session"
MAX_AGE = 30 * 24 * 3600
OPEN_PATHS = ("/login", "/logout", "/health", "/integrations/quickreply/webhook", "/favicon.ico")
OPEN_PREFIXES = ("/outreach/banner/", "/delight/")  # Delight Foods public landing pages (team page is /delight-admin)

router = APIRouter()


def password():
    return os.getenv("DASHBOARD_PASSWORD", "").strip()


def enabled():
    return bool(password())


def _secret():
    extra = os.getenv("DASHBOARD_SECRET", "").strip()
    return hashlib.sha256(f"dg-leads|{password()}|{extra}".encode()).digest()


def make_token(issued=None):
    issued = str(int(issued or time.time()))
    sig = hmac.new(_secret(), issued.encode(), hashlib.sha256).hexdigest()
    return f"{issued}.{sig}"


def valid_token(token):
    try:
        issued, sig = (token or "").split(".", 1)
        fresh = time.time() - int(issued) < MAX_AGE
    except ValueError:
        return False
    expected = hmac.new(_secret(), issued.encode(), hashlib.sha256).hexdigest()
    return fresh and hmac.compare_digest(sig, expected)


def is_open(path):
    if path.startswith("/delight/social"):  # Delight social API (tokens, posting) stays behind the login
        return False
    return path in OPEN_PATHS or path == "/delight" or path.startswith(OPEN_PREFIXES)


async def middleware(request: Request, call_next):
    if not enabled() or request.method == "OPTIONS" or is_open(request.url.path):
        return await call_next(request)
    if valid_token(request.cookies.get(COOKIE)):
        return await call_next(request)
    wants_page = request.method == "GET" and "text/html" in request.headers.get("accept", "")
    if wants_page:
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(target)}", status_code=303)
    return JSONResponse({"detail": "Login required"}, status_code=401)


def _safe_next(target):
    return target if target.startswith("/") and not target.startswith("//") else "/app/"


_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Dhampur Green Leads · Login</title>
<style>body{{font-family:system-ui,sans-serif;background:#f4f6f1;display:grid;place-items:center;min-height:100vh;margin:0}}
form{{background:#fff;padding:32px;border-radius:16px;box-shadow:0 4px 24px #0001;width:300px}}
h1{{font-size:20px;margin:0 0 4px;color:#1f5130}}p{{color:#666;font-size:13px;margin:0 0 18px}}
input{{width:100%;box-sizing:border-box;padding:11px;border:1px solid #ccc;border-radius:10px;font-size:15px}}
button{{margin-top:12px;width:100%;padding:11px;border:0;border-radius:10px;background:#1f5130;color:#fff;font-size:15px;cursor:pointer}}
.err{{color:#b42318;font-size:13px;margin-top:10px}}</style></head><body>
<form method="post" action="/login"><h1>Dhampur Green Leads</h1><p>Enter the team password</p>
<input type="hidden" name="next" value="{next}"><input type="password" name="password" autofocus required
placeholder="Password" autocomplete="current-password"><button type="submit">Log in</button>{error}</form></body></html>"""


@router.get("/login", include_in_schema=False)
def login_page(next: str = "/app/"):
    if not enabled():
        return RedirectResponse(_safe_next(next), status_code=303)
    return HTMLResponse(_PAGE.format(next=html.escape(_safe_next(next)), error=""))


@router.post("/login", include_in_schema=False)
def login(request: Request, password_: str = Form(alias="password"), next: str = Form(default="/app/")):
    target = _safe_next(next)
    if not enabled():
        return RedirectResponse(target, status_code=303)
    if not hmac.compare_digest(password_.encode(), password().encode()):
        time.sleep(1.5)  # slows down guessing
        page = _PAGE.format(next=html.escape(target), error='<div class="err">Wrong password</div>')
        return HTMLResponse(page, status_code=401)
    response = RedirectResponse(target, status_code=303)
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(COOKIE, make_token(), max_age=MAX_AGE, httponly=True, samesite="lax", secure=https)
    return response


@router.get("/logout", include_in_schema=False)
def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(COOKIE)
    return response
