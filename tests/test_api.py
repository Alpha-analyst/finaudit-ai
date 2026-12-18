import pytest
from fastapi.testclient import TestClient

from finaudit.api import create_app


@pytest.fixture()
def client(tmp_path, samples):
    return TestClient(create_app(tmp_path))


def test_upload_review_export(client, samples):
    files = [("report", ("meghna_annual_report_with_error.pdf", open(samples / "meghna_annual_report_with_error.pdf", "rb"), "application/pdf")),
             ("analyses", ("dcf.xlsx", open(samples / "meghna_dcf_with_errors.xlsx", "rb"))),
             ("analyses", ("note.md", open(samples / "meghna_ai_note_with_errors.md", "rb")))]
    r = client.post("/api/audits", files=files)
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["summary"]["errors"] == 12 and a["summary"]["warnings"] == 3
    fid = a["findings"][0]["id"]
    r = client.put(f"/api/audits/{a['id']}/findings/{fid}/review", json={"status": "confirmed", "note": "Checked p.3"})
    assert r.json()["review"] == "confirmed"
    assert client.get("/api/audits").json()[0]["reviewed"] == 1
    assert client.get(f"/api/audits/{a['id']}").json()["findings"][0]["review_note"] == "Checked p.3"
    png = client.get(f"/api/audits/{a['id']}/pages/3.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG" and float(png.headers["x-page-width"]) > 500
    csv = client.get(f"/api/audits/{a['id']}/export.csv").text
    assert "Total expenses" in csv and "confirmed" in csv
    assert "Net debt is added" in client.get(f"/api/audits/{a['id']}/report.html").text
    assert client.delete(f"/api/audits/{a['id']}").status_code == 200
    assert client.get(f"/api/audits/{a['id']}").status_code == 404


def test_sample_audit(client):
    r = client.post("/api/audits/sample")
    assert r.status_code == 200 and r.json()["sample"] is True


@pytest.mark.parametrize("name,body,code,msg", [
    ("report.txt", b"hello", 422, "not supported"),
    ("report.pdf", b"", 422, "empty"),
    ("report.pdf", b"not a pdf at all", 422, "could not be opened"),
])
def test_bad_uploads_get_clear_messages(client, name, body, code, msg):
    r = client.post("/api/audits", files=[("report", (name, body))])
    assert r.status_code == code and msg in r.json()["detail"]


def test_review_status_is_validated(client):
    a = client.post("/api/audits/sample").json()
    r = client.put(f"/api/audits/{a['id']}/findings/{a['findings'][0]['id']}/review", json={"status": "maybe"})
    assert r.status_code == 422


def test_cli(samples, capsys):
    from finaudit.cli import main
    code = main(["check", str(samples / "meghna_annual_report.pdf"), str(samples / "meghna_dcf_clean.xlsx")])
    assert code == 0 and "0 errors" in capsys.readouterr().out
