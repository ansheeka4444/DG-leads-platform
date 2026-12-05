from fastapi.testclient import TestClient

import app as app_module


def test_login_guards_everything_when_a_password_is_set(monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "s3cret-pass")
    client = TestClient(app_module.app)
    assert client.get("/personas").status_code == 401
    page = client.get("/app/leads/", headers={"accept": "text/html"}, follow_redirects=False)
    assert page.status_code == 303 and page.headers["location"].startswith("/login?next=/app/leads/")
    assert client.get("/health").status_code == 200
    assert client.get("/outreach/banner/home_baker").status_code == 200
    assert client.post("/login", data={"password": "wrong"}).status_code == 401
    ok = client.post("/login", data={"password": "s3cret-pass", "next": "//evil.example"}, follow_redirects=False)
    assert ok.status_code == 303 and ok.headers["location"] == "/app/"
    assert client.get("/personas").status_code == 200
    monkeypatch.setenv("DASHBOARD_PASSWORD", "changed")  # new password logs everyone out
    assert client.get("/personas").status_code == 401


def test_no_password_means_no_login(monkeypatch):
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    assert TestClient(app_module.app).get("/personas").status_code == 200
