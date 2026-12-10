import json
import re
from typing import Literal, Optional
import tempfile
import os
from starlette.background import BackgroundTask
from pathlib import Path
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from lead_engine.export import export_leads_csv, export_leads_excel

from fastapi import FastAPI, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from lead_engine.india_locations import get_states, get_location_batches
from lead_engine.storage import (
    init_storage,
    get_leads,
    count_leads,
    get_lead_by_id,
    get_contact_evidence,
    get_lead_facets,
)
from lead_engine.discovery_state import (
    create_discovery_job,
    update_discovery_job,
    get_discovery_job,
    list_discovery_jobs,
)
from lead_engine.india_discovery import run_batch
from lead_engine.hot_discovery import HOT_CATEGORIES, run_hot_discovery
from lead_engine import discovery_state, funnel, google_places, learning, list_import, osm_extract, outreach, reach_enrichment, reply_tracker, rocketreach, web_analytics, inbox_leads, quickreply
from datetime import date
from contextlib import asynccontextmanager

from lead_engine.whatsapp_routes import router as whatsapp_router
from lead_engine.whatsapp_storage import init_whatsapp_storage
from lead_engine.outreach_routes import router as outreach_router
from lead_engine.indiamart import AutoSync
from lead_engine import campaigns, lead_quality
from lead_engine.delight_foods import social as delight_social, personas as delight_personas, store as delight_store
from fastapi import APIRouter


_indiamart_sync = AutoSync()
_reply_check = reply_tracker.AutoCheck()
_email_auto = None  # set in lifespan
_web_refresh = web_analytics.AutoRefresh()

from lead_engine.delight_foods import admin as delight_admin, site as delight_site, social as delight_social, store as delight_store  # noqa: E402

_delight_autopilot = delight_social.Autopilot()


@asynccontextmanager
async def lifespan(_app):
    init_storage()
    delight_store.init()
    init_whatsapp_storage()
    campaigns.mark_interrupted()  # campaigns cut short by a restart
    discovery_state.mark_interrupted_jobs()  # discovery jobs too, or they block the buttons forever
    _indiamart_sync.start()  # no-op unless INDIAMART_CRM_KEY is configured
    funnel.backfill_follow_ups()  # contacted leads always have a next step
    try:
        learning.train()  # priority weights from real replies / bounces
    except Exception:
        learning.load()
    try:
        lead_quality.update_all()  # reply chance of every lead (writes only changes)
    except Exception:
        pass  # grades stay as they were
    try:
        from lead_engine import personas

        personas.update_all()  # consumer persona of every lead (writes only changes)
    except Exception:
        pass
    _reply_check.start()  # checks the outreach mailbox when Gmail is connected
    global _email_auto
    from lead_engine.auto_email import AutoContinue

    _email_auto = AutoContinue()
    _email_auto.start()  # "keep sending every day" Email all
    _web_refresh.start()  # website / Google search data once the Google key is uploaded
    _delight_autopilot.start()
    yield
    _indiamart_sync.stop()
    _reply_check.stop()
    _email_auto.stop()
    _web_refresh.stop()
    _delight_autopilot.stop()


app = FastAPI(
    title="Dhampur Green Lead Discovery API",
    description="India-wide B2B / B2C business lead discovery and enrichment backend",
    version="1.0.0",
    lifespan=lifespan,
)


from lead_engine import auth  # noqa: E402

# Password login (only when DASHBOARD_PASSWORD is set, e.g. when hosted online).
app.middleware("http")(auth.middleware)
app.include_router(auth.router)
app.include_router(whatsapp_router)
app.include_router(outreach_router)
app.include_router(delight_site.router)   # /delight/...        public persona landing pages
app.include_router(delight_admin.router)  # /delight-admin/...  Delight Foods team page (login)


@app.get("/delight/social/status")
def delight_social_status():
    return {**delight_social.status(), **delight_social.summary()}


@app.get("/delight/social/calendar")
def delight_social_calendar(days: int = Query(21, ge=1, le=60)):
    return {"items": delight_social.calendar(days=days)}


@app.get("/delight/social/personas")
def delight_social_personas():
    return {"items": [delight_personas.public(k) | {"key": k} for k in delight_personas.PERSONAS]}


@app.post("/delight/social/plan")
def delight_social_plan(days: int = Query(14, ge=1, le=60)):
    try:
        return {"created": delight_social.plan(days=days)}
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.patch("/delight/social/posts/{post_id}")
def delight_social_update(post_id: int, payload: dict):
    try:
        delight_social.update_post(post_id, caption=payload.get("caption"), status=payload.get("status"),
                                   scheduled_at=payload.get("scheduled_at"))
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/delight/social/posts/{post_id}/regenerate")
def delight_social_regenerate(post_id: int):
    try:
        delight_social.regenerate(post_id)
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/delight/social/settings")
def delight_social_settings(payload: dict):
    for key in ("social_autofill", "social_auto_approve"):
        if key in payload:
            delight_store.set_setting(key, bool(payload[key]))
    return delight_social.status()


@app.post("/delight/social/connect")
def delight_social_connect(payload: dict):
    try:
        platform = payload.get("platform")
        if platform == "meta":
            return delight_social.connect_meta(payload.get("token", ""))
        if platform == "pinterest":
            return delight_social.connect_pinterest(payload.get("token", ""), payload.get("board", ""))
        if platform == "linkedin":
            delight_social.connect_linkedin(payload.get("token", ""), payload.get("org_id", ""))
            return {"ok": True}
        raise ValueError("Choose Meta, Pinterest or LinkedIn")
    except Exception as exc:
        raise HTTPException(400, str(exc))

# Allows `next dev` (localhost:3000) and the hosted dashboard pages
# (DASHBOARD_ORIGINS in .env, e.g. the Netlify site) to call this API.
_DASHBOARD_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"] + [
    o.strip().rstrip("/") for o in os.getenv("DASHBOARD_ORIGINS", "").split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_DASHBOARD_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    # Chrome asks before an https page (Netlify) talks to this computer.
    allow_private_network=True,
)



class DiscoveryRequest(BaseModel):
    state: Optional[str] = None
    custom_location: Optional[str] = Field(default=None, max_length=200)
    batch_size: int = Field(default=10, ge=1, le=50)
    batch_index: int = Field(default=1, ge=1)
    delay: float = Field(default=3.0, ge=0, le=30)
    force: bool = False


def execute_discovery_job(
    job_id, state, batch_size, batch_index, delay, force,
    custom_location=None,
):
    try:
        run_batch(
            state=state,
            batch_size=batch_size,
            batch_index=batch_index,
            delay=delay,
            save=True,
            force=force,
            job_id=job_id,
            custom_location=custom_location,
        )
    except Exception as exc:
        try:
            update_discovery_job(
                job_id,
                status="FAILED",
                error_message=f"{type(exc).__name__}: {exc}",
            )
        except Exception:
            pass


Segment = Literal["B2B", "B2C"]
Tier = Literal["HIGH", "MEDIUM", "LOW"]
SortOrder = Literal["score", "fit", "persona", "big", "priority", "reply", "reach", "contacted", "followup", "recent", "name"]
Stage = Literal["TO_APPROACH", "APPROACHED", "REVERTED"]
Outcome = Literal["INTERESTED", "FOLLOW_UP", "NOT_INTERESTED", "CONVERTED"]
Channel = Literal["CALL", "EMAIL", "WHATSAPP", "SOCIAL", "VISIT", "MEETING", "OTHER"]


def lead_filters(
    segment: Optional[Segment] = Query(default=None, description="B2B or B2C"),
    state: Optional[str] = Query(default=None, max_length=100),
    city_name: Optional[str] = Query(default=None, max_length=100),
    search: Optional[str] = Query(default=None, max_length=120),
    min_buyer_fit: Optional[int] = Query(default=None, ge=0, le=100),
    tier: Optional[Tier] = Query(default=None, description="HIGH = hot leads"),
    has_contact: Optional[bool] = Query(default=None),
    stage: Optional[Stage] = Query(default=None, description="Outreach stage"),
    outcome: Optional[Outcome] = Query(default=None, description="Response outcome"),
    reachable: Optional[bool] = Query(
        default=None, description="true = approachable leads (phone, WhatsApp, email, website or social)"
    ),
    audience: Optional[str] = Query(default=None, max_length=40, description="Business type, e.g. bakery"),
    origin: Optional[Literal["inbound", "discovered"]] = Query(default=None),
    ingredient_user: Optional[bool] = Query(
        default=None, description="true = makes products with sugar / jaggery (uses Dhampur Green as an ingredient)"
    ),
    big: Optional[bool] = Query(
        default=None, description="true = big buyers: relevant chains, registered companies, factories, popular places"
    ),
    source: Optional[Literal["google", "justdial", "indiamart", "tradeindia", "website", "imported", "map",
                             "rocketreach"]] = Query(default=None, description="Lead source section"),
    archived: Optional[bool] = Query(default=None, description="true = show removed (archived) leads"),
    mailbox: Optional[Literal["care", "horeca", "horeca2", "mailbox4", "mailbox5"]] = Query(
        default=None, description="Leads emailed from this sending mailbox"),
    quality: Optional[Literal["best", "A", "B", "C", "D"]] = Query(
        default=None, description="Reply chance grade; best = A + B"),
    persona: Optional[str] = Query(
        default=None, pattern=r"^[a-z_]{3,40}$",
        description="Consumer persona (Communication Kit), or start_here = the six Start-here personas"),
    next_step: Optional[Literal["reply", "call", "email", "first_call"]] = Query(
        default=None, description="Funnel next step: reply waiting, call/WhatsApp, follow-up email, first call"),
):
    """Optional segment / location / search filters shared by lead endpoints."""
    filters = {
        "segment": segment,
        "state": (state or "").strip() or None,
        "city_name": (city_name or "").strip() or None,
        "search": (search or "").strip() or None,
        "min_buyer_fit": min_buyer_fit,
        "tier": tier,
        "has_contact": has_contact,
        "stage": stage,
        "outcome": outcome,
        "reachable": reachable,
        "audience": (audience or "").strip() or None,
        "origin": origin,
        "ingredient_user": ingredient_user,
        "big": big,
        "source": source,
        "archived": archived,
        "mailbox": mailbox,
        "quality": quality,
        "persona": persona,
        "next_step": next_step,
    }
    return {key: value for key, value in filters.items() if value is not None}


@app.get("/personas")
def personas_list():
    """The 17 consumer personas of the Communication Kit, with their pitch building blocks."""
    from lead_engine.personas import persona_list

    stats = {row["key"]: row for row in funnel.persona_stats()}
    return {"items": [{**p, "stats": stats.get(p["key"])} for p in persona_list()]}


@app.get("/health")
def health():
    try:
        init_storage()
        init_whatsapp_storage()
        return {
            "status": "healthy",
            "service": "Dhampur Green Lead Discovery API",
            "database": "connected",
        }
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Database unavailable: {exc}",
        )


@app.get("/discovery/plan")
def discovery_plan(
    state: Optional[str] = None,
    batch_size: int = Query(default=10, ge=1, le=50),
    custom_location: Optional[str] = Query(default=None, max_length=200),
):
    custom_location = " ".join((custom_location or "").strip().split())

    if custom_location:
        if state:
            raise HTTPException(
                status_code=400,
                detail="Choose either a state batch or a custom location",
            )

        location_query = custom_location
        if not location_query.lower().endswith(", india"):
            location_query = f"{location_query}, India"

        return {
            "mode": "custom_location",
            "state": None,
            "custom_location": custom_location,
            "batch_size": 1,
            "total_batches": 1,
            "total_locations": 1,
            "batches": [
                {
                    "batch_index": 1,
                    "locations": [location_query],
                }
            ],
        }

    if state:
        matched = next(
            (s for s in get_states() if s.lower() == state.strip().lower()),
            None,
        )
        if matched is None:
            raise HTTPException(status_code=400, detail="Invalid state or UT")
        state = matched

    batches = get_location_batches(batch_size=batch_size, state=state)

    return {
        "mode": "bulk",
        "states": get_states(),
        "state": state or "ALL INDIA",
        "batch_size": batch_size,
        "total_batches": len(batches),
        "total_locations": sum(len(batch) for batch in batches),
        "batches": [
            {
                "batch_index": index,
                "locations": [
                    location["query_location"] for location in batch
                ],
            }
            for index, batch in enumerate(batches, 1)
        ],
    }


@app.post("/discovery/run", status_code=202)
def start_discovery(
    request: DiscoveryRequest,
    background_tasks: BackgroundTasks,
):
    state = None
    custom_location = (request.custom_location or "").strip() or None

    if custom_location and request.state:
        raise HTTPException(
            status_code=400,
            detail="Choose either a state batch or a custom location",
        )

    if custom_location:
        if request.batch_index != 1:
            raise HTTPException(
                status_code=400,
                detail="Custom location discovery uses batch_index=1",
            )
        location_query = custom_location
        if "india" not in location_query.lower():
            location_query = f"{location_query}, India"
        selected_batch = [{"query_location": location_query}]
        job_state = f"CUSTOM: {custom_location}"
        job_batch_size = 1
        job_batch_index = 1
    else:
        if request.state:
            state = next(
                (
                    s for s in get_states()
                    if s.lower() == request.state.strip().lower()
                ),
                None,
            )
            if state is None:
                raise HTTPException(status_code=400, detail="Invalid state or UT")

        batches = get_location_batches(
            batch_size=request.batch_size,
            state=state,
        )

        if not batches:
            raise HTTPException(status_code=400, detail="No locations available")

        if request.batch_index > len(batches):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid batch_index. Choose 1 to {len(batches)}",
            )

        selected_batch = batches[request.batch_index - 1]
        job_state = state
        job_batch_size = request.batch_size
        job_batch_index = request.batch_index

    init_storage()

    job_id = create_discovery_job(
        state=job_state,
        batch_size=job_batch_size,
        batch_index=job_batch_index,
        total_locations=len(selected_batch),
    )

    background_tasks.add_task(
        execute_discovery_job,
        job_id,
        state,
        job_batch_size,
        job_batch_index,
        request.delay,
        request.force,
        custom_location,
    )

    return {
        "message": "Discovery job accepted",
        "job_id": job_id,
        "status": "PENDING",
        "state": job_state or "ALL INDIA",
        "batch_index": job_batch_index,
        "total_locations": len(selected_batch),
        "mode": "custom_location" if custom_location else "bulk",
    }


class HotDiscoveryRequest(BaseModel):
    state: Optional[str] = None
    limit: Optional[int] = Field(default=None, ge=1, le=500)
    force: bool = False


HOT_CRAWL_LIMIT = 600


def execute_hot_discovery(job_id, state, limit, force):
    """Hot-lead refresh: re-read the local India map data (minutes, not hours of
    one-city-at-a-time public server queries), then crawl websites for phone /
    email of the hottest leads that have none."""
    try:
        osm_extract.run_india_import(state=state, include_horeca=False, crawl_limit=HOT_CRAWL_LIMIT, job_id=job_id)
    except Exception as exc:
        try:
            update_discovery_job(job_id, status="FAILED", error_message=f"{type(exc).__name__}: {exc}")
        except Exception:
            pass


@app.post("/discovery/hot-run", status_code=202)
def start_hot_discovery(request: HotDiscoveryRequest, background_tasks: BackgroundTasks):
    """Fast hot-lead discovery across all India (or one state)."""
    state = None
    if request.state:
        state = next(
            (s for s in get_states() if s.lower() == request.state.strip().lower()),
            None,
        )
        if state is None:
            raise HTTPException(status_code=400, detail="Invalid state or UT")

    if any(job["status"] in ("PENDING", "RUNNING") for job in list_discovery_jobs(20)):
        raise HTTPException(status_code=409, detail="Another discovery job is running")
    total = 1 if state else len(get_states())  # progress counts states

    init_storage()
    job_id = create_discovery_job(
        state=f"HOT: {state or 'ALL INDIA'}",
        batch_size=total,
        batch_index=1,
        total_locations=total,
    )
    background_tasks.add_task(execute_hot_discovery, job_id, state, request.limit, request.force)

    return {
        "message": "Hot-lead discovery accepted",
        "job_id": job_id,
        "status": "PENDING",
        "state": state or "ALL INDIA",
        "total_locations": total,
        "categories": HOT_CATEGORIES,
    }


class IndiaImportRequest(BaseModel):
    state: Optional[str] = None
    include_horeca: bool = False
    crawl_limit: int = Field(default=osm_extract.DEFAULT_CRAWL_LIMIT, ge=0, le=5000)
    refresh_extract: bool = False


def execute_india_import(job_id, request: IndiaImportRequest):
    try:
        osm_extract.run_india_import(
            state=request.state,
            include_horeca=request.include_horeca,
            crawl_limit=request.crawl_limit,
            refresh_extract=request.refresh_extract,
            job_id=job_id,
        )
    except Exception:
        pass  # run_india_import already marked the job FAILED


@app.post("/discovery/india-import", status_code=202)
def start_india_import(request: IndiaImportRequest, background_tasks: BackgroundTasks):
    """Import every mapped business in India (or one state) from the OSM extract."""
    if any(
        job["status"] in ("PENDING", "RUNNING") and (job["state"] or "").startswith("OSM IMPORT")
        for job in list_discovery_jobs(20)
    ):
        raise HTTPException(status_code=409, detail="An India import is already running")

    state = None
    if request.state:
        state = next((s for s in get_states() if s.lower() == request.state.strip().lower()), None)
        if state is None:
            raise HTTPException(status_code=400, detail="Invalid state or UT")
        request.state = state

    init_storage()
    total = 1 if state else len(get_states())
    job_id = create_discovery_job(
        state=f"OSM IMPORT: {state or 'ALL INDIA'}",
        batch_size=total,
        batch_index=1,
        total_locations=total,
    )
    background_tasks.add_task(execute_india_import, job_id, request)
    return {"message": "India import accepted", "job_id": job_id, "state": state or "ALL INDIA", "total_locations": total}


class WebSignalsRequest(BaseModel):
    limit: int = Field(default=300, ge=1, le=5000)
    workers: int = Field(default=6, ge=1, le=12)


def execute_web_signals(job_id, limit, workers):
    try:
        reach_enrichment.run_reach_enrichment(limit=limit, workers=workers, job_id=job_id, mode="signals")
    except Exception as exc:
        update_discovery_job(job_id, status="FAILED", error_message=f"{type(exc).__name__}: {exc}")


@app.post("/discovery/web-signals", status_code=202)
def start_web_signals(request: WebSignalsRequest, background_tasks: BackgroundTasks):
    """Read lead websites for sugar-based products, Dhampur mentions,
    published WhatsApp numbers and LinkedIn / Instagram / Facebook pages."""
    if any(
        job["status"] in ("PENDING", "RUNNING") and (job["state"] or "").startswith("ENRICH")
        for job in list_discovery_jobs(20)
    ):
        raise HTTPException(status_code=409, detail="A website scan is already running")
    init_storage()
    job_id = create_discovery_job(
        state="ENRICH: website products & WhatsApp",
        batch_size=request.limit,
        batch_index=1,
        total_locations=request.limit,
    )
    background_tasks.add_task(execute_web_signals, job_id, request.limit, request.workers)
    return {"message": "Website scan accepted", "job_id": job_id, "limit": request.limit}


class GoogleDiscoveryRequest(BaseModel):
    state: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=200)
    queries: Optional[list[str]] = None
    max_requests: int = Field(default=100, ge=1, le=2000)
    pages: int = Field(default=1, ge=1, le=3)


def execute_google_discovery(job_id, request: GoogleDiscoveryRequest):
    try:
        google_places.run_google_discovery(
            state=request.state, city=request.city, queries=request.queries,
            max_requests=request.max_requests, max_pages=request.pages, job_id=job_id,
        )
    except Exception:
        pass  # run_google_discovery already marked the job FAILED


@app.get("/analytics/funnel")
def funnel_analytics(days: int = Query(default=30, ge=7, le=180)):
    """Lead funnel, traffic by source / day / channel, breakdowns and leaks."""
    report = funnel.funnel_report(days)
    report["replies"] = reply_tracker.status()
    return report


@app.get("/integrations/quickreply/status")
def quickreply_status():
    return quickreply.status()


@app.post("/integrations/quickreply/verify")
def verify_quickreply():
    """Check the saved login and template with QuickReply (sends nothing)."""
    return quickreply.verify()


class QuickReplyTest(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    name: str = Field(default="Dhampur Green team", max_length=80)
    persona: Optional[str] = Field(default=None, pattern=r"^[a-z_]{3,40}$")  # test that persona's banner


@app.post("/integrations/quickreply/test")
def test_quickreply(request: QuickReplyTest):
    """Send the template to your own number to see how it looks."""
    lead = {"business_name": request.name, "contact_person": request.name, "city_name": "Delhi", "audience": "other",
            "persona": request.persona}
    try:
        return quickreply.send_template(lead, request.phone)
    except quickreply.QuickReplyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class QuickReplySettings(BaseModel):
    client_id: Optional[str] = Field(default=None, max_length=100)
    secret_key: Optional[str] = Field(default=None, max_length=200)
    template_id: Optional[str] = Field(default=None, max_length=100)
    templates: Optional[dict[str, str]] = None  # business type -> template ID
    template_params: Optional[str] = Field(default=None, max_length=300)
    media_url: Optional[str] = Field(default=None, max_length=500)
    button_param: Optional[str] = Field(default=None, max_length=200)


@app.post("/integrations/quickreply/settings")
def save_quickreply_settings(settings: QuickReplySettings):
    """Store QuickReply credentials / template in .env (git-ignored)."""
    from lead_engine.emailer import _write_env

    mapping = {
        "QUICKREPLY_CLIENT_ID": settings.client_id,
        "QUICKREPLY_SECRET_KEY": settings.secret_key, "QUICKREPLY_TEMPLATE_ID": settings.template_id,
        "QUICKREPLY_TEMPLATE_PARAMS": settings.template_params, "QUICKREPLY_MEDIA_URL": settings.media_url,
        "QUICKREPLY_BUTTON_PARAM": settings.button_param,
    }
    values = {k: v.strip() for k, v in mapping.items() if v is not None}
    if settings.templates is not None:
        if any(not re.fullmatch(r"[\w-]{0,100}", x) for pair in settings.templates.items() for x in pair):
            raise HTTPException(status_code=422, detail="A template ID has only letters, digits, - and _")
        values["QUICKREPLY_TEMPLATES"] = ";".join(f"{k}={v}" for k, v in settings.templates.items() if v)
    if any("\n" in v or "\r" in v for v in values.values()):
        raise HTTPException(status_code=422, detail="Values must be on one line")
    if values:
        _write_env(values)
    return quickreply.status()


class WhatsAppSendRequest(BaseModel):
    phone: Optional[str] = Field(default=None, max_length=30)
    created_by: Optional[str] = Field(default=None, max_length=80)


@app.post("/leads/{lead_id}/whatsapp/send")
def send_whatsapp_to_lead(lead_id: int, request: WhatsAppSendRequest):
    """Send the approved template to one lead through QuickReply (user-clicked)."""
    from lead_engine.messaging import log_message

    lead = get_lead_by_id(lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    to = request.phone or lead.get("whatsapp_number") or lead.get("contact_phone") or lead.get("phone")
    if lead.get("consent_status") == "OPTED_OUT":
        raise HTTPException(status_code=409, detail="This lead asked not to get WhatsApp messages")
    if campaigns.messaged_recently(lead_id, quickreply.e164(to)):
        raise HTTPException(status_code=409, detail="This lead already got a WhatsApp template in the last 24 hours")
    try:
        result = quickreply.send_template(lead, to)
    except quickreply.QuickReplyError as exc:
        log_message(lead_id, "WHATSAPP", lead.get("audience"), to, "WhatsApp template via QuickReply", None,
                    "FAILED", error=str(exc)[:500], created_by=request.created_by)
        raise HTTPException(status_code=400, detail=str(exc))
    log_message(lead_id, "WHATSAPP", lead.get("audience"), result["to"], "WhatsApp template via QuickReply",
                " | ".join(result["params"]), "SENT", provider_id=result.get("id"), created_by=request.created_by)
    outreach.record_activity(lead_id, "APPROACH", channel="WHATSAPP",
                             notes=f"WhatsApp template sent to {result['to']} via QuickReply",
                             created_by=request.created_by)
    return result


@app.post("/integrations/quickreply/webhook")
async def quickreply_webhook(request: Request, token: str = Query(default="")):
    """QuickReply delivery events (SENT / DELIVERED / READ) and customer replies."""
    expected = quickreply.config()["webhook_token"]
    if not expected or token != expected:
        raise HTTPException(status_code=403, detail="Invalid webhook token")
    payload = await request.json()
    return quickreply.handle_webhook(payload if isinstance(payload, dict) else {})


@app.get("/integrations/rocketreach/status")
def rocketreach_status():
    return rocketreach.status()


class ArchiveRequest(BaseModel):
    archived: bool = True
    reason: Optional[str] = Field(default=None, max_length=200)


@app.post("/leads/{lead_id}/archive")
def archive_lead(lead_id: int, request: ArchiveRequest):
    """Remove a lead from the dashboard (or restore it with archived=false)."""
    from lead_engine.storage import set_archived

    set_archived(lead_id, request.archived, request.reason)
    return {"ok": True, "archived": request.archived}


@app.get("/leads/{lead_id}/decision-makers")
def lead_decision_makers(lead_id: int):
    return {"items": rocketreach.list_people(lead_id)}


class FindPeopleRequest(BaseModel):
    lookups: int = Field(default=1, ge=0, le=5)


@app.get("/decision-makers")
def all_decision_makers(
    search: Optional[str] = Query(default=None, max_length=100),
    with_email: Optional[bool] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """Every RocketReach decision maker found, best titles first."""
    return rocketreach.list_all(search=search, with_email=with_email, limit=limit, offset=offset)


@app.post("/leads/{lead_id}/decision-makers")
def find_decision_makers(lead_id: int, request: FindPeopleRequest):
    """RocketReach: owners / purchase heads at this company (+ verified emails)."""
    try:
        return rocketreach.find_for_lead(lead_id, lookups=request.lookups)
    except rocketreach.RocketReachError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/decision-makers/{person_id}/lookup")
def lookup_decision_maker(person_id: int):
    try:
        return rocketreach.lookup(person_id)
    except rocketreach.RocketReachError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class BigBuyerPeopleRequest(BaseModel):
    limit: int = Field(default=25, ge=1, le=450)


def execute_rocketreach(job_id, limit):
    try:
        rocketreach.run_big_buyers(limit=limit, job_id=job_id)
    except Exception:
        pass  # run_big_buyers marked the job FAILED


@app.post("/discovery/rocketreach", status_code=202)
def start_rocketreach(request: BigBuyerPeopleRequest, background_tasks: BackgroundTasks):
    """Decision makers for the top big buyers (one per chain / company)."""
    if not rocketreach.api_key():
        raise HTTPException(status_code=400, detail="Add ROCKETREACH_API_KEY to the .env file")
    if any(job["status"] in ("PENDING", "RUNNING") and (job["state"] or "").startswith("ROCKETREACH")
           for job in list_discovery_jobs(20)):
        raise HTTPException(status_code=409, detail="A RocketReach run is already going")
    init_storage()
    job_id = create_discovery_job(state="ROCKETREACH: big buyers", batch_size=request.limit, batch_index=1,
                                  total_locations=request.limit)
    background_tasks.add_task(execute_rocketreach, job_id, request.limit)
    return {"message": "Finding decision makers", "job_id": job_id, "limit": request.limit}


@app.get("/analytics/website")
def website_analytics():
    """Website visitors (GA4) and Google search demand (Search Console), last ~4 months."""
    return web_analytics.report()


@app.post("/integrations/google-analytics/key")
async def upload_google_key(file: UploadFile = File(...)):
    """Store the Google Cloud service-account key (read-only GA4 + Search Console)."""
    try:
        info = web_analytics.save_key(await file.read())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"key": info, "message": "Key saved. Give this email Viewer access in GA4 and Search Console, then refresh."}


@app.post("/integrations/google-analytics/refresh")
def refresh_website_analytics():
    try:
        snapshot = web_analytics.refresh()
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"errors": snapshot.get("errors", {}), "refreshed_at": snapshot.get("refreshed_at")}


@app.post("/integrations/google-analytics/upload")
async def upload_analytics_export(file: UploadFile = File(...)):
    """GA4 Traffic acquisition CSV, or the Search Console Performance export (zip / CSV)."""
    data = await file.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large (max 20 MB)")
    try:
        result = await run_in_threadpool(web_analytics.import_upload, data, file.filename)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read the file: {exc}")
    part = "Google Analytics" if result["part"] == "ga" else "Search Console"
    return {"part": result["part"], "message": f"{part} data imported"}


@app.get("/integrations/website-enquiries/status")
def website_enquiries_status():
    return inbox_leads.stats()


class EnquiryImportRequest(BaseModel):
    days: int = Field(default=365, ge=1, le=1500)


@app.post("/integrations/website-enquiries/import")
def import_website_enquiries(request: EnquiryImportRequest):
    """Import buyer enquiries from the Shopify contact-form emails (read-only)."""
    return inbox_leads.sync(days=request.days)


@app.get("/analytics/learning")
def learning_status():
    """What the engine learned about which buyer types reply."""
    return learning.load() or learning.train()


@app.post("/analytics/learning/train")
def learning_train():
    return learning.train()


@app.get("/integrations/replies/status")
def replies_status():
    return reply_tracker.status()


@app.post("/integrations/inbox/tidy")
def tidy_inboxes_now():
    """Sent copies, auto-replies and bounces out of the Inbox; real replies stay."""
    from lead_engine import inbox_tidy

    reply_tracker.check_replies()  # record everything on its lead first
    return inbox_tidy.tidy()


@app.get("/integrations/inbox/tidy")
def inbox_tidy_status():
    from lead_engine import inbox_tidy
    from lead_engine.storage import get_connection

    with get_connection() as con:
        row = con.execute("SELECT value FROM integration_state WHERE key = ?", (inbox_tidy.STATE_KEY,)).fetchone()
    return {"enabled": inbox_tidy.enabled(), "last_result": json.loads(row["value"]) if row else None}


@app.post("/integrations/replies/check")
def check_replies_now():
    """Check the outreach mailbox for replies, bounces and unsubscribes now."""
    return reply_tracker.check_replies()


@app.get("/integrations/google/status")
def google_status():
    return google_places.status()


@app.post("/discovery/google", status_code=202)
def start_google_discovery(request: GoogleDiscoveryRequest, background_tasks: BackgroundTasks):
    """Find businesses on Google Maps (official Places API; needs GOOGLE_PLACES_API_KEY)."""
    if not google_places.api_key():
        raise HTTPException(
            status_code=400,
            detail="Google Maps is not connected: add GOOGLE_PLACES_API_KEY to the .env file and restart",
        )
    if request.state:
        state = next((s for s in get_states() if s.lower() == request.state.strip().lower()), None)
        if state is None:
            raise HTTPException(status_code=400, detail="Invalid state or UT")
        request.state = state
    if any(
        job["status"] in ("PENDING", "RUNNING") and (job["state"] or "").startswith("GOOGLE")
        for job in list_discovery_jobs(20)
    ):
        raise HTTPException(status_code=409, detail="A Google Maps search is already running")
    init_storage()
    label = request.city or request.state or "ALL INDIA"
    job_id = create_discovery_job(
        state=f"GOOGLE MAPS: {label}", batch_size=request.max_requests, batch_index=1,
        total_locations=request.max_requests,
    )
    background_tasks.add_task(execute_google_discovery, job_id, request)
    return {"message": "Google Maps search accepted", "job_id": job_id, "scope": label}


@app.post("/leads/import", status_code=201)
async def import_lead_list(
    file: UploadFile = File(...),
    source: str = Form(default="Other"),
    created_by: Optional[str] = Form(default=None),
):
    """Import a CSV / Excel lead list (IndiaMART, JustDial, trade-fair, registry exports)."""
    data = await file.read()
    try:
        return await run_in_threadpool(list_import.import_file, data, file.filename, source, created_by)
    except list_import.ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/discovery/jobs/{job_id}/cancel")
def cancel_discovery_job(job_id: str):
    if not discovery_state.cancel_job(job_id):
        raise HTTPException(status_code=404, detail="No running job with that id")
    return {"ok": True}


@app.get("/discovery/jobs")
def discovery_jobs(limit: int = Query(default=10, ge=1, le=100)):
    return {"items": list_discovery_jobs(limit)}


@app.get("/discovery/jobs/{job_id}")
def discovery_job_status(job_id: str):
    job = get_discovery_job(job_id)

    if job is None:
        raise HTTPException(status_code=404, detail="Discovery job not found")

    return job


@app.get("/leads")
def list_leads(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    city: Optional[str] = None,
    category: Optional[str] = None,
    min_score: Optional[int] = Query(default=None, ge=0, le=100),
    sort: SortOrder = "fit",
    filters: dict = Depends(lead_filters),
):
    items = get_leads(
        limit=limit,
        offset=offset,
        city=city,
        category=category,
        min_score=min_score,
        sort=sort,
        **filters,
    )

    total = count_leads(
        city=city,
        category=category,
        min_score=min_score,
        **filters,
    )

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": items,
    }



@app.get("/leads/facets")
def lead_facets(
    category: Optional[str] = None,
    filters: dict = Depends(lead_filters),
):
    """Segment, state, city and category counts for the leads dashboard."""
    return get_lead_facets(category=category, **filters)


@app.get("/leads/export.csv")
def download_leads_csv(
    city: Optional[str] = None,
    category: Optional[str] = None,
    min_score: Optional[int] = Query(default=None, ge=0, le=100),
    filters: dict = Depends(lead_filters),
):
    file_descriptor, file_path = tempfile.mkstemp(suffix=".csv")
    os.close(file_descriptor)

    try:
        export_leads_csv(
            file_path,
            city=city,
            category=category,
            min_score=min_score,
            **filters,
        )
        return FileResponse(
            file_path,
            media_type="text/csv",
            filename="dhampur_green_leads.csv",
            background=BackgroundTask(os.unlink, file_path),
        )
    except Exception:
        if os.path.exists(file_path):
            os.unlink(file_path)
        raise


@app.get("/leads/export.xlsx")
def download_leads_excel(
    city: Optional[str] = None,
    category: Optional[str] = None,
    min_score: Optional[int] = Query(default=None, ge=0, le=100),
    filters: dict = Depends(lead_filters),
):
    file_descriptor, file_path = tempfile.mkstemp(suffix=".xlsx")
    os.close(file_descriptor)

    try:
        export_leads_excel(
            file_path,
            city=city,
            category=category,
            min_score=min_score,
            **filters,
        )
        return FileResponse(
            file_path,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename="dhampur_green_leads.xlsx",
            background=BackgroundTask(os.unlink, file_path),
        )
    except Exception:
        if os.path.exists(file_path):
            os.unlink(file_path)
        raise

@app.get("/leads/{lead_id}")
def lead_details(lead_id: int):
    lead = get_lead_by_id(lead_id)

    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    return lead


class ActivityRequest(BaseModel):
    activity_type: Literal["APPROACH", "RESPONSE", "NOTE"]
    channel: Optional[Channel] = None
    outcome: Optional[Outcome] = None
    notes: Optional[str] = Field(default=None, max_length=4000)
    next_follow_up: Optional[date] = None
    created_by: Optional[str] = Field(default=None, max_length=80)


class OutreachUpdate(BaseModel):
    contact_person: Optional[str] = Field(default=None, max_length=120)
    designation: Optional[str] = Field(default=None, max_length=120)
    contact_phone: Optional[str] = Field(default=None, max_length=40)
    contact_email: Optional[str] = Field(default=None, max_length=160)
    next_follow_up: Optional[date] = None
    status: Optional[Stage] = None
    outcome: Optional[Outcome] = None
    created_by: Optional[str] = Field(default=None, max_length=80)


def _require_lead(lead_id: int):
    if get_lead_by_id(lead_id) is None:
        raise HTTPException(status_code=404, detail="Lead not found")


@app.get("/leads/{lead_id}/outreach")
def lead_outreach(lead_id: int):
    _require_lead(lead_id)
    return outreach.get_outreach(lead_id)


@app.post("/leads/{lead_id}/activities", status_code=201)
def log_lead_activity(lead_id: int, request: ActivityRequest):
    """Record an approach, a response (with outcome) or a note."""
    _require_lead(lead_id)
    if request.activity_type == "RESPONSE" and request.outcome is None:
        raise HTTPException(status_code=422, detail="Choose the response outcome")
    return outreach.record_activity(lead_id, **request.model_dump())


@app.patch("/leads/{lead_id}/outreach")
def update_lead_outreach(lead_id: int, request: OutreachUpdate):
    """Update decision-maker details, follow-up date or override the stage."""
    _require_lead(lead_id)
    fields = request.model_dump(exclude_unset=True)
    created_by = fields.pop("created_by", None)
    return outreach.update_outreach(lead_id, created_by=created_by, **fields)


@app.get("/portfolio/summary")
def portfolio_summary():
    """Outreach pipeline numbers for the portfolio dashboard."""
    return outreach.portfolio_summary()


@app.get("/leads/{lead_id}/evidence")
def lead_evidence(lead_id: int):
    lead = get_lead_by_id(lead_id)

    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    return {
        "lead_id": lead_id,
        "evidence": get_contact_evidence(lead_id),
    }





# Frontend dashboard
# Next.js static export (frontend-next/ -> `npm run build` -> frontend-next/out)
# is served at /app; the original static dashboard remains as a fallback.
BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
NEXT_BUILD_DIR = BASE_DIR / "frontend-next" / "out"

app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

class NextExportFiles(StaticFiles):
    """
    Static files for the Next.js export. The client router requests segment
    payloads as `__next.<segment>.__PAGE__.txt`, while the export writes them
    as `__next.<segment>/__PAGE__.txt`; map one to the other on a miss.
    """

    def get_path(self, scope):
        path = super().get_path(scope)
        name = Path(path).name
        if name.startswith("__next.") and name.endswith(".txt") and name.count(".") > 2:
            candidate = Path(path).parent / ("__next." + name[len("__next."):-len(".txt")].replace(".", "/") + ".txt")
            full_original = Path(self.directory) / path
            if not full_original.exists() and (Path(self.directory) / candidate).exists():
                return str(candidate)
        return path


if NEXT_BUILD_DIR.is_dir():
    app.mount("/app", NextExportFiles(directory=str(NEXT_BUILD_DIR), html=True), name="dashboard")


@app.get("/")
def frontend_dashboard():
    if NEXT_BUILD_DIR.is_dir():
        return RedirectResponse(url="/app/")
    return FileResponse(str(FRONTEND_DIR / "index.html"))
