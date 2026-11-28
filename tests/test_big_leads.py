"""Big buyers (chains / companies), Google Maps source, lead list import."""

import io

import pytest
from fastapi.testclient import TestClient

import app as api
from lead_engine import discovery_state, google_places, storage
from lead_engine.models import Lead
from lead_engine.scoring import qualify_buyer
from lead_engine.size import brand_key
from lead_engine.whatsapp_storage import init_whatsapp_storage


@pytest.mark.parametrize("name,key", [
    ("Adyar Ananda Bhavan - T Nagar", "adyar ananda bhavan"),
    ("Theobroma (Bandra)", "theobroma"),
    ("Hagg Foods Pvt Ltd", "hagg foods"),
    ("Best Bakery", ""),
    ("Sri Krishna Bakery", ""),
    ("Flour Mill", ""),
    ("New Sweet Shop", ""),
])
def test_brand_key(name, key):
    assert brand_key(name) == key


def scored(name, city, category, **kw):
    lead = Lead(business_name=name, city=city, category=category, **kw)
    fit = qualify_buyer(lead)
    lead.buyer_fit_score, lead.buyer_fit_tier = fit["buyer_fit_score"], fit["buyer_fit_tier"]
    return lead


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "big_test.db"
    monkeypatch.setattr(storage, "DB_PATH", db_path)
    monkeypatch.setattr(discovery_state, "DB_PATH", db_path)
    storage.init_storage()
    init_whatsapp_storage()
    discovery_state.init_discovery_state()
    for i, city in enumerate(["Chennai", "Madurai", "Coimbatore", "Salem", "Trichy"]):
        storage.upsert_lead(scored("Adyar Ananda Bhavan", f"{city}, Tamil Nadu, India", "confectionery",
                                   phone=f"+91900000000{i}"))
    storage.upsert_lead(scored("Raju Sweets", "Patna, Bihar, India", "confectionery"))
    storage.upsert_lead(scored("Hagg Foods Pvt Ltd - Factory", "Madurai, Tamil Nadu, India", "food_industry",
                               website="https://hagg.in", email="sales@hagg.in"))
    storage.upsert_lead(scored("Best Bakery", "Patna, Bihar, India", "bakery"))
    storage.upsert_lead(scored("Best Bakery", "Gaya, Bihar, India", "bakery"))
    storage.refresh_size_scores()
    with TestClient(api.app) as test_client:
        yield test_client


def test_big_filter_sort_and_reasons(client):
    response = client.get("/leads", params={"big": "true", "sort": "big"})
    assert response.status_code == 200
    items = response.json()["items"]
    names = {i["business_name"] for i in items}
    assert names == {"Adyar Ananda Bhavan", "Hagg Foods Pvt Ltd - Factory"}
    a2b = next(i for i in items if i["business_name"] == "Adyar Ananda Bhavan")
    assert a2b["branch_count"] == 5 and a2b["big_buyer"] is True
    assert any("5 branches" in r for r in a2b["size_reasons"])
    facets = client.get("/leads/facets").json()
    assert facets["segments"]["B2B"]["big_buyers"] == 6


# --------------------------------------------------------------- Google Maps

class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code, self.text = payload, status, str(payload)

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, pages):
        self.pages, self.calls = list(pages), []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append(json)
        return FakeResponse(self.pages.pop(0))


PLACE = {
    "id": "abc123", "displayName": {"text": "Adyar Ananda Bhavan"},
    "formattedAddress": "Anna Nagar, Chennai", "location": {"latitude": 13.08, "longitude": 80.21},
    "types": ["bakery", "store"], "internationalPhoneNumber": "+91 98400 12345",
    "websiteUri": "https://aabsweets.com", "rating": 4.3, "userRatingCount": 5400,
    "businessStatus": "OPERATIONAL", "googleMapsUri": "https://maps.google.com/?cid=1",
}


def test_google_requires_key(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    response = client.post("/discovery/google", json={"city": "Chennai, Tamil Nadu"})
    assert response.status_code == 400
    assert "GOOGLE_PLACES_API_KEY" in response.json()["detail"]


def test_google_search_saves_new_and_skips_closed(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-key")
    closed = {**PLACE, "id": "zzz", "displayName": {"text": "Old Bakery"}, "businessStatus": "CLOSED_PERMANENTLY"}
    fresh = {**PLACE, "id": "new1", "displayName": {"text": "Lucknow Chikki Udyog"},
             "location": {"latitude": 26.8, "longitude": 80.9}, "internationalPhoneNumber": "+91 98390 11111",
             "userRatingCount": 40}
    session = FakeSession([{"places": [PLACE, closed, fresh]}])
    monkeypatch.setattr(google_places.requests, "Session", lambda: session)

    result = google_places.run_google_discovery(city="Chennai, Tamil Nadu", queries=["sweet shop"], max_requests=1)
    assert result["requests"] == 1 and result["found"] == 2 and result["new"] == 2
    assert session.calls[0]["textQuery"] == "sweet shop in Chennai, Tamil Nadu"

    item = client.get("/leads", params={"search": "Chikki"}).json()["items"][0]
    assert item["source_name"] == "Google Maps"
    assert item["phone"] == "+919839011111"
    a2b = client.get("/leads", params={"search": "Adyar", "sort": "big"}).json()["items"][0]
    assert a2b["review_count"] == 5400
    assert any("Google reviews" in r for r in a2b["size_reasons"])


def test_google_merges_into_existing_lead_nearby(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "test-key")
    storage.upsert_lead(scored("Lucknow Chikki Udyog", "Lucknow, Uttar Pradesh, India", "confectionery",
                               latitude=26.8001, longitude=80.9001))
    place = {**PLACE, "id": "g2", "displayName": {"text": "Lucknow Chikki Udyog"},
             "location": {"latitude": 26.8, "longitude": 80.9}, "internationalPhoneNumber": "+91 98390 22222"}
    monkeypatch.setattr(google_places.requests, "Session", lambda: FakeSession([{"places": [place]}]))
    result = google_places.run_google_discovery(city="Lucknow, Uttar Pradesh", queries=["sweet shop"], max_requests=1)
    assert result["merged"] == 1 and result["new"] == 0
    items = client.get("/leads", params={"search": "Chikki"}).json()["items"]
    assert len(items) == 1 and items[0]["phone"] == "+919839022222"


# ---------------------------------------------------------------- list import

def test_import_csv_list(client):
    csv_text = (
        "Company Name,Contact Person,Designation,Mobile,Email,City,State,Product\n"
        "Gupta Biscuits Pvt Ltd,Ramesh Gupta,Purchase Manager,9876543210,buy@guptabiscuits.in,Kanpur,Uttar Pradesh,biscuits\n"
        "Raju Sweets,,,9811111111,,Patna,Bihar,mithai\n"
        ",,,,,,,\n"
    )
    response = client.post(
        "/leads/import",
        files={"file": ("indiamart.csv", io.BytesIO(csv_text.encode()), "text/csv")},
        data={"source": "IndiaMART"},
    )
    assert response.status_code == 201, response.text
    stats = response.json()
    assert stats["new"] == 2 and stats["skipped"] == 1
    assert stats["ingredient_users"] == 2
    item = client.get("/leads", params={"search": "Gupta Biscuits"}).json()["items"][0]
    assert item["source_name"] == "IndiaMART list"
    assert item["contact_person"] == "Ramesh Gupta" and item["designation"] == "Purchase Manager"
    assert item["city_name"] == "Kanpur" and item["state_name"] == "Uttar Pradesh"


def test_import_xlsx_merges_by_phone(client):
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Name", "Phone", "Email", "City"])
    wb.active.append(["Adyar Ananda Bhavan", "+919000000000", "orders@aabsweets.com", "Chennai"])
    buf = io.BytesIO()
    wb.save(buf)
    response = client.post(
        "/leads/import",
        files={"file": ("jd.xlsx", buf.getvalue(), "application/octet-stream")},
        data={"source": "JustDial"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["merged"] == 1
    items = client.get("/leads", params={"search": "orders@aabsweets.com"}).json()["items"]
    assert len(items) == 1


def test_import_rejects_unknown_columns(client):
    response = client.post(
        "/leads/import",
        files={"file": ("x.csv", io.BytesIO(b"foo,bar\n1,2\n"), "text/csv")},
        data={"source": "Other"},
    )
    assert response.status_code == 400


# ------------------------------------------------------------- source sections

def test_source_sections_and_shopify_customers(client):
    csv_text = (
        "First Name,Last Name,Email,Accepts Email Marketing,Default Address Company,Default Address City,"
        "Default Address Province Code,Default Address Phone,Total Spent,Total Orders\n"
        "Meena,Rao,meena@raocaterers.in,yes,Rao Caterers,Bengaluru,KA,9845012345,12500.00,6\n"
        "Arjun,Mehta,arjun@gmail.com,no,,Pune,MH,9822012345,450.00,1\n"
    )
    r = client.post("/leads/import", files={"file": ("customers_export.csv", io.BytesIO(csv_text.encode()), "text/csv")},
                    data={"source": "Shopify customers"})
    assert r.status_code == 201, r.text
    assert r.json()["new"] == 2
    items = client.get("/leads", params={"source": "website", "show": "all"}).json()["items"]
    names = {i["business_name"]: i for i in items}
    assert set(names) == {"Rao Caterers", "Arjun Mehta"}
    assert names["Rao Caterers"]["contact_person"] == "Meena Rao"
    assert "6 orders" in names["Rao Caterers"]["notes"]
    assert client.get("/leads", params={"source": "google"}).json()["total"] == 0
    assert client.get("/leads", params={"source": "rocketreach"}).json()["total"] == 0
    assert client.get("/leads", params={"source": "nope"}).status_code == 422
