"""Public demo mode: every visitor sees and changes only their own audits; usage is limited; old work is deleted."""
import pytest
from fastapi.testclient import TestClient

from finaudit.api import create_app

A = {"X-Session-Id": "a" * 32}
B = {"X-Session-Id": "b" * 32}


@pytest.fixture()
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("FINAUDIT_DEMO", "1")
    monkeypatch.setenv("FINAUDIT_DEMO_AUDITS_PER_HOUR", "3")
    return TestClient(create_app(tmp_path))


def test_visitors_are_kept_apart(c):
    a = c.post("/api/audits/sample", headers=A).json()
    assert [x["id"] for x in c.get("/api/audits", headers=A).json()] == [a["id"]]
    assert c.get("/api/audits", headers=B).json() == []
    assert c.get(f"/api/audits/{a['id']}", headers=B).status_code == 404
    assert c.delete(f"/api/audits/{a['id']}", headers=B).status_code == 404
    fid = a["findings"][0]["id"]
    assert c.put(f"/api/audits/{a['id']}/findings/{fid}/review", headers=B, json={"status": "confirmed"}).status_code == 404
    assert c.get(f"/api/audits/{a['id']}/pages/3.png", headers=B).status_code == 404
    assert c.get(f"/api/audits/{a['id']}/export.csv?sid={'b' * 32}").status_code == 404
    assert c.get(f"/api/audits/{a['id']}/export.csv?sid={'a' * 32}").status_code == 200
    assert c.delete(f"/api/audits/{a['id']}", headers=A).status_code == 200


def test_session_is_required(c):
    r = c.get("/api/audits")
    assert r.status_code == 400 and "reload" in r.json()["detail"].lower()
    assert c.get("/api/audits", headers={"X-Session-Id": "../../etc"}).status_code == 400


def test_usage_is_limited(c):
    for _ in range(3):
        assert c.post("/api/audits/sample", headers=A).status_code == 200
    r = c.post("/api/audits/sample", headers=A)
    assert r.status_code == 429 and "hour" in r.json()["detail"]
    assert c.post("/api/audits/sample", headers=B).status_code == 200


def test_old_audits_are_deleted(c, tmp_path):
    a = c.post("/api/audits/sample", headers=A).json()
    c.app.state.store.db.execute("update audits set created = created - interval 2 day where id = ?", [a["id"]])
    assert c.get("/api/audits", headers=A).json() == []


def test_health_says_demo(c):
    h = c.get("/api/health").json()
    assert h["demo"] is True and h["demo_hours"] == 24


def test_server_key_never_reaches_the_browser(tmp_path, monkeypatch):
    secret = "sk-test-SECRET-should-never-leak-9876"
    monkeypatch.setenv("FINAUDIT_DEMO", "1")
    monkeypatch.setenv("FINENGINE_AI", "api")
    monkeypatch.setenv("AI_API_URL", "https://api.example.com/v1")
    monkeypatch.setenv("AI_MODEL", "m")
    monkeypatch.setenv("AI_API_KEY", secret)
    from fastapi.testclient import TestClient

    from finaudit.api import create_app
    c = TestClient(create_app(tmp_path))
    h = {"X-Session-Id": "c" * 32}
    for url in ["/api/health", "/api/audits"]:
        r = c.get(url, headers=h)
        assert secret not in r.text and "9876" not in r.text, url
