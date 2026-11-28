"""Website traffic (GA4) and Google search demand (Search Console)."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, storage, web_analytics as wa
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.mark.parametrize("source,medium,channel,ai", [
    ("google", "organic", "Google search", ""),
    ("chatgpt.com", "referral", "ChatGPT & AI assistants", "ChatGPT"),
    ("perplexity.ai", "referral", "ChatGPT & AI assistants", "Perplexity"),
    ("gemini.google.com", "referral", "ChatGPT & AI assistants", "Gemini"),
    ("(direct)", "(none)", "Direct", ""),
    ("l.instagram.com", "referral", "Social media", ""),
    ("google", "cpc", "Paid ads", ""),
    ("bing", "organic", "Other sites & search", ""),
])
def test_classify_source(source, medium, channel, ai):
    assert wa.classify_source(source, medium) == (channel, ai)


def test_query_grouping():
    assert wa.product_of("organic jaggery powder 1kg") == "Jaggery (gur)"
    assert wa.product_of("dhampur brown sugar price") == "Brown sugar"
    assert wa.product_of("sulphur free sugar") == "Sulphur-free sugar"
    assert wa.product_of("hotel near me") == ""
    assert wa.is_branded("Dhampur Green jaggery")
    assert wa.has_intent("jaggery wholesale price per kg")
    assert not wa.has_intent("corporate gifting ideas")  # "rate" inside a word is not intent


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "web_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    monkeypatch.setattr(wa, "SECRETS_DIR", tmp_path / "secrets")
    monkeypatch.setattr(wa, "KEY_FILE", tmp_path / "secrets" / "key.json")
    storage.init_storage()
    init_whatsapp_storage()
    with TestClient(api.app) as test_client:
        yield test_client


GA_CSV = """# ----------------------------------------
# Traffic acquisition: Session source / medium
# 20260801-20261128
# ----------------------------------------
Session source / medium,Users,Sessions,Engaged sessions,Key events,Ecommerce purchases
google / organic,"1,200","1,850",900,40,12
(direct) / (none),800,1100,500,10,5
chatgpt.com / referral,60,75,50,6,1
l.instagram.com / referral,90,120,40,0,0
Grand total,"2,150","3,145",1490,56,18
"""


def test_upload_ga4_csv(client):
    r = client.post("/integrations/google-analytics/upload",
                    files={"file": ("traffic.csv", GA_CSV.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["part"] == "ga"
    ga = client.get("/analytics/website").json()["ga"]
    channels = {c["channel"]: c["sessions"] for c in ga["channels"]}
    assert channels == {"Google search": 1850, "ChatGPT & AI assistants": 75, "Direct": 1100, "Social media": 120}
    assert ga["ai_assistants"][0] == {"assistant": "ChatGPT", "sessions": 75, "users": 60, "key_events": 6}
    assert ga["totals"]["sessions"] == 3145 and ga["totals"]["purchases"] == 18


def test_upload_search_console_zip(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Queries.csv", "Top queries,Clicks,Impressions,CTR,Position\n"
                                   "dhampur green jaggery,120,900,13.3%,1.4\n"
                                   "brown sugar wholesale price,8,2400,0.3%,18.2\n"
                                   "sulphur free sugar,15,700,2.1%,9.0\n"
                                   "best mithai recipes,1,300,0.3%,30\n")
        zf.writestr("Dates.csv", "Date,Clicks,Impressions,CTR,Position\n2026-11-01,70,2000,3.5%,8\n2026-11-02,74,2300,3.2%,8\n")
    r = client.post("/integrations/google-analytics/upload",
                    files={"file": ("export.zip", buf.getvalue(), "application/zip")})
    assert r.status_code == 200, r.text
    gsc = client.get("/analytics/website").json()["gsc"]
    assert gsc["totals"] == {"clicks": 144, "impressions": 4300, "ctr": 3.35}
    products = {p["product"]: p["impressions"] for p in gsc["products"]}
    assert products == {"Brown sugar": 2400, "Jaggery (gur)": 900, "Sulphur-free sugar": 700}
    assert [q["query"] for q in gsc["intent_queries"]] == ["brown sugar wholesale price"]
    assert gsc["branded"] == {"clicks": 120, "impressions": 900}


def test_key_upload_validation(client):
    bad = client.post("/integrations/google-analytics/key", files={"file": ("k.json", b'{"type": "user"}', "application/json")})
    assert bad.status_code == 400
    key = {"type": "service_account", "private_key": "x", "client_email": "dg@proj.iam.gserviceaccount.com", "project_id": "proj"}
    ok = client.post("/integrations/google-analytics/key", files={"file": ("k.json", json.dumps(key).encode(), "application/json")})
    assert ok.status_code == 200
    assert client.get("/analytics/website").json()["status"]["key"]["client_email"] == "dg@proj.iam.gserviceaccount.com"


class FakeResp:
    def __init__(self, payload, status=200):
        self.payload, self.status_code, self.text = payload, status, json.dumps(payload)

    def json(self):
        return self.payload


class FakeGoogle:
    def get(self, url, timeout=None):
        if "accountSummaries" in url:
            return FakeResp({"accountSummaries": [{"propertySummaries": [{"property": "properties/42", "displayName": "Dhampur Green"}]}]})
        return FakeResp({"siteEntry": [{"siteUrl": "sc-domain:dhampurgreen.com", "permissionLevel": "siteFullUser"}]})

    def post(self, url, json=None, timeout=None):
        if "runReport" in url:
            dims = [d["name"] for d in json["dimensions"]]
            if dims == ["date", "sessionSource", "sessionMedium"]:
                rows = [(["20261101", "google", "organic"], [50, 40, 30, 2, 1, 900]),
                        (["20261101", "chatgpt.com", "referral"], [5, 4, 3, 1, 0, 0])]
            elif not dims:
                rows = [([], [44, 55, 3, 1, 900, 30])]
            elif dims == ["landingPage"]:
                rows = [(["/products/jaggery"], [20, 2])]
            else:
                rows = [(["Delhi", "Delhi"], [12])]
            return FakeResp({"rows": [{"dimensionValues": [{"value": v} for v in d],
                                       "metricValues": [{"value": str(v)} for v in m]} for d, m in rows]})
        dims = json["dimensions"]
        if dims == ["query"]:
            rows = [{"keys": ["jaggery bulk supplier"], "clicks": 3, "impressions": 500, "position": 12.3}]
        elif dims == ["date"]:
            rows = [{"keys": ["2026-11-01"], "clicks": 3, "impressions": 500, "position": 12.3}]
        else:
            rows = [{"keys": ["https://www.dhampurgreen.com/"], "clicks": 3, "impressions": 500, "position": 12.3}]
        return FakeResp({"rows": rows})


def test_api_refresh(client, monkeypatch):
    wa.SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    wa.KEY_FILE.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(wa, "_session", lambda: FakeGoogle())
    r = client.post("/integrations/google-analytics/refresh")
    assert r.status_code == 200 and r.json()["errors"] == {}
    data = client.get("/analytics/website").json()
    assert data["ga"]["property"] == "42" and data["ga"]["totals"]["users"] == 44
    assert data["ga"]["daily"][0]["day"] == "2026-11-01"
    assert data["ga"]["daily"][0]["ChatGPT & AI assistants"] == 5
    assert data["gsc"]["site"] == "sc-domain:dhampurgreen.com"
    assert data["gsc"]["intent_queries"][0]["query"] == "jaggery bulk supplier"


def test_refresh_without_key(client):
    assert client.post("/integrations/google-analytics/refresh").status_code == 400
