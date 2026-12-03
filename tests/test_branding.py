import io

import httpx
import pytest
from pptx import Presentation

from conftest import DATA

THEME = {
    "name": "Acme Energy",
    "app_title": "Use Case Command Center",
    "subtitle": "Acme Data & AI COE",
    "logo": "data:image/png;base64,iVBORw0KGgo=",
    "powered_by": {"name": "Cloudera", "logo": "/cloudera.png"},
    "colors": {"primary": "#0055a5", "accent": "#ffb000", "neutral": "#0b1f33"},
    "website": "https://acme.example",
}


@pytest.fixture()
def fresh_branding(client):
    (DATA / "branding.json").unlink(missing_ok=True)
    yield client
    (DATA / "branding.json").unlink(missing_ok=True)


def test_cloudera_is_the_default_and_sample_brand_is_saved(fresh_branding):
    r = fresh_branding.get("/api/branding").json()
    assert r["active_id"] == "cloudera" == r["default_id"]
    ids = [t["id"] for t in r["themes"]]
    assert ids[:2] == ["cloudera", "zephyra"]
    cloudera = r["themes"][0]
    assert cloudera["colors"] == {"primary": "#5555F9", "accent": "#FF550D", "neutral": "#120046"}
    assert cloudera["powered_by"] is None
    sample = r["themes"][1]
    assert sample["colors"]["primary"] == "#087563" and sample["powered_by"]["name"] == "Cloudera"
    assert "ar" + "amco" not in str(r).lower()


def test_create_activate_switch_and_delete(fresh_branding):
    c = fresh_branding
    state = c.post("/api/branding/themes?activate=true", json=THEME).json()
    new = next(t for t in state["themes"] if t["name"] == "Acme Energy")
    assert state["active_id"] == new["id"] and new["colors"]["primary"] == "#0055A5" and not new["builtin"]
    assert c.put("/api/branding/active", json={"id": "zephyra"}).json()["active_id"] == "zephyra"
    edited = c.put(f"/api/branding/themes/{new['id']}", json={**THEME, "name": "Acme"}).json()
    assert any(t["name"] == "Acme" for t in edited["themes"])
    c.put("/api/branding/active", json={"id": new["id"]})
    after = c.delete(f"/api/branding/themes/{new['id']}").json()
    assert after["active_id"] == "cloudera"
    assert c.delete("/api/branding/themes/cloudera").status_code == 400
    assert c.put("/api/branding/themes/zephyra", json=THEME).status_code == 400
    assert c.put("/api/branding/active", json={"id": "nope"}).status_code == 404


def test_theme_validation(fresh_branding):
    c = fresh_branding
    assert c.post("/api/branding/themes", json={**THEME, "colors": {**THEME["colors"], "primary": "teal"}}).status_code == 422
    assert c.post("/api/branding/themes", json={**THEME, "logo": "javascript:alert(1)"}).status_code == 422
    assert c.post("/api/branding/themes", json={**THEME, "logo": "/../../etc/passwd"}).status_code == 422
    assert c.post("/api/branding/themes", json={**THEME, "logo": "data:text/html;base64,PGI+"}).status_code == 422


def test_only_managers_change_branding(fresh_branding, as_user):
    viewer = as_user("someone", "RO")
    assert viewer.get("/api/branding").status_code == 200
    assert viewer.post("/api/branding/themes", json=THEME).status_code == 403
    assert viewer.put("/api/branding/active", json={"id": "zephyra"}).status_code == 403
    assert viewer.post("/api/branding/extract", json={"url": "https://example.com"}).status_code == 403


SITE = """<html><head><title>Acme Energy | Home</title>
<meta name="theme-color" content="#0055A5"><meta property="og:site_name" content="Acme Energy">
<link rel="stylesheet" href="/main.css"><link rel="apple-touch-icon" href="/icon.png">
<style>:root{--brand-primary:#0055a5;--brand-accent:rgb(255, 176, 0)} body{color:#222}</style></head>
<body><img class="site-logo" src="/logo.svg" alt="Acme"></body></html>"""
CSS = ".btn{background:#0055a5;color:#fff}.cta{background-color:#ffb000}.hero{background:#0b1f33}.x{color:rgba(0,0,0,.2)}"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="#0055a5"/></svg>'


def _mock_client():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text=SITE, headers={"content-type": "text/html"})
        if path == "/main.css":
            return httpx.Response(200, text=CSS, headers={"content-type": "text/css"})
        if path == "/logo.svg":
            return httpx.Response(200, content=SVG, headers={"content-type": "image/svg+xml"})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_extract_ranks_brand_colours(monkeypatch):
    from app.services import branding

    monkeypatch.setattr(branding, "_check_host", lambda url: None)
    r = branding.extract_from_website("acme.example", client=_mock_client())
    hexes = [c["hex"] for c in r["colors"]]
    assert hexes[0] == "#0055A5"
    assert "#FFB000" in hexes and "#0B1F33" in hexes
    assert "#000000" not in hexes  # translucent colours are ignored
    assert r["theme_color"] == "#0055A5" and r["name"] == "Acme Energy"
    assert r["logo"].startswith("data:image/svg+xml;base64,")


def test_extract_refuses_private_addresses():
    from app.services import branding

    for url in ("http://127.0.0.1/", "http://localhost:8080", "ftp://example.com", "http://169.254.169.254/latest"):
        with pytest.raises(branding.FetchError):
            branding.extract_from_website(url)


def test_extract_reports_unreachable_site_clearly(fresh_branding, monkeypatch):
    from app.services import branding

    def boom(url, client=None):
        raise branding.FetchError("Could not reach acme.example. Corporate networks often block this; upload the logo instead.")

    monkeypatch.setattr(branding, "extract_from_website", boom)
    r = fresh_branding.post("/api/branding/extract", json={"url": "acme.example"})
    assert r.status_code == 422 and "upload the logo" in r.json()["detail"]


def test_exports_follow_the_active_brand(demo):
    (DATA / "branding.json").unlink(missing_ok=True)
    try:
        rep = demo.post("/api/reports/draft", json={"kind": "weekly"}).json()
        html = demo.get("/api/digest").text
        deck = Presentation(io.BytesIO(demo.get(f"/api/reports/{rep['id']}/export/pptx").content))
        text = " ".join(sh.text_frame.text for sh in deck.slides[0].shapes if sh.has_text_frame)
        assert "AI USE CASE PORTFOLIO" in text and "ARAMCO" not in text
        assert "AI USE CASE PORTFOLIO" in html and "ARAMCO" not in html and "#120046" in html.upper()

        demo.put("/api/branding/active", json={"id": "zephyra"})
        deck = Presentation(io.BytesIO(demo.get(f"/api/reports/{rep['id']}/export/pptx").content))
        text = " ".join(sh.text_frame.text for sh in deck.slides[0].shapes if sh.has_text_frame)
        assert "DATA & AI COE" in text and "Powered by" in text
    finally:
        (DATA / "branding.json").unlink(missing_ok=True)
