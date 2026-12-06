"""Optional live monitoring add-on: off by default and invisible; additive and read-only when on."""

import pytest

from conftest import make_client


@pytest.fixture()
def live(db_reset, tmp_path, monkeypatch):
    """Live monitoring switched on, demo pipelines, its own data folder."""
    from app.config import get_settings
    from app.monitor import service as mon

    mon.stop()
    settings = get_settings()
    monkeypatch.setattr(settings, "tracker_live_monitoring", True)
    monkeypatch.setattr(settings, "tracker_live_demo", "on")
    monkeypatch.setattr(settings, "tracker_data_dir", tmp_path)
    monkeypatch.delenv("DFM_SOURCES", raising=False)
    monkeypatch.delenv("DFM_SOURCES_FILE", raising=False)
    with make_client() as c:
        assert c.post("/api/settings/demo").status_code == 200
        yield c
    mon.stop()


def _case_id(client, name):
    return next(r["id"] for r in client.get("/api/portfolio").json()["rows"] if r["name"] == name)


def test_off_by_default_changes_nothing(demo):
    from app.config import get_settings
    from app.database import SessionLocal
    from app.services.copilot import context_snapshot

    assert get_settings().tracker_live_monitoring is False
    assert demo.get("/api/monitor/status").json() == {"enabled": False, "mode": None, "source": "env", "env_default": False}
    for path in ("/api/monitor/summary", "/api/monitor/search?q=x", f"/api/monitor/use-cases/{_case_id(demo, 'CRM document pipeline')}"):
        assert demo.get(path).status_code == 404
    assert demo.put(f"/api/monitor/use-cases/{_case_id(demo, 'CRM document pipeline')}/links", json={"links": []}).status_code == 404
    with SessionLocal() as db:
        assert "live_pipelines" not in context_snapshot(db)
    assert not (get_settings().tracker_data_dir / "monitor").exists()


def test_summary_shows_the_sample_use_cases(live):
    s = live.get("/api/monitor/summary").json()
    assert s["enabled"] is True and s["mode"] == "demo"
    by_name = {c["name"]: c for c in s["cases"]}
    assert set(by_name) == {"Predictive maintenance feed", "Semantic search & MCP", "CRM document pipeline", "Standards document ingestion"}
    assert by_name["CRM document pipeline"]["status"] == "fail"
    assert by_name["Semantic search & MCP"]["status"] == "ok"
    assert by_name["Predictive maintenance feed"]["n_assets"] == 7
    assert s["cases"][0]["name"] == "CRM document pipeline"  # worst first
    assert any("403" in a["message"] for a in s["alerts"])
    assert {x["name"] for x in s["services"]} >= {"Flow Management", "Streaming Analytics"}
    assert s["totals"]["cases"] == 4 and s["totals"]["fail"] == 1


def test_case_view_has_flow_history_and_diagnosis(live):
    v = live.get(f"/api/monitor/use-cases/{_case_id(live, 'CRM document pipeline')}").json()
    assert v["status"] == "fail"
    assert [a["name"] for a in v["assets"] if a["kind"] == "nifi_flow"] == ["CRM_Docs_Ingest"]
    assert len(v["edges"]) == 2
    assert v["diagnosis"]["title"] == "Why it is failing"
    assert any("Ranger" in line for line in v["diagnosis"]["lines"])
    pm = live.get(f"/api/monitor/use-cases/{_case_id(live, 'Predictive maintenance feed')}").json()
    assert len(pm["series"]) > 300  # six hours of minutes
    assert {k["label"] for k in pm["kpis"]} >= {"Assets healthy", "Data in"}
    other = live.get(f"/api/monitor/use-cases/{_case_id(live, 'Global Optimizer')}").json()
    assert other["status"] is None and other["assets"] == [] and other["links"] == []


def test_links_can_be_saved_by_contributors_only(live, as_user):
    cid = _case_id(live, "Global Optimizer")
    body = {"links": [{"kind": "kafka_topic", "pattern": "plant.*"}]}
    assert as_user("viewer", "RO").put(f"/api/monitor/use-cases/{cid}/links", json=body).status_code == 403
    assert live.put(f"/api/monitor/use-cases/{cid}/links", json={"links": [{"kind": "nope", "pattern": "x"}]}).status_code == 422
    v = live.put(f"/api/monitor/use-cases/{cid}/links", json=body).json()
    assert v["links_saved"] is True and [a["name"] for a in v["assets"]][:1]
    assert "plant.telemetry.v2" in {a["name"] for a in v["assets"]}
    assert live.get("/api/monitor/search?q=plant").json()["items"]


def test_monjez_sees_live_health_only_when_on(live):
    from app.database import SessionLocal
    from app.services.copilot import context_snapshot

    with SessionLocal() as db:
        ctx = context_snapshot(db)
    names = {c["name"] for c in ctx["live_pipelines"]["use_cases"]}
    assert "CRM document pipeline" in names
    assert any("403" in p for p in ctx["live_pipelines"]["problems"])


def test_managers_can_switch_it_on_and_off_without_a_restart(db_reset, tmp_path, monkeypatch, as_user):
    from app.config import get_settings
    from app.monitor import service as mon

    mon.stop()
    settings = get_settings()
    monkeypatch.setattr(settings, "tracker_data_dir", tmp_path)
    monkeypatch.setattr(settings, "tracker_live_demo", "on")
    monkeypatch.delenv("DFM_SOURCES", raising=False)
    try:
        with make_client() as c:
            assert c.post("/api/settings/demo").status_code == 200
            assert as_user("someone", "RW").put("/api/monitor/switch", json={"enabled": True}).status_code == 403
            assert c.get("/api/monitor/summary").status_code == 404
            on = c.put("/api/monitor/switch", json={"enabled": True}).json()
            assert on["enabled"] is True and on["source"] == "settings" and on["mode"] == "demo"
            assert mon.get_monitor().thread is not None  # running now, no restart
            assert c.get("/api/monitor/summary").json()["totals"]["cases"] == 4
            off = c.put("/api/monitor/switch", json={"enabled": False}).json()
            assert off == {"enabled": False, "source": "settings", "env_default": False, "mode": None}
            assert c.get("/api/monitor/summary").status_code == 404
            # The saved switch wins over the environment variable.
            monkeypatch.setattr(settings, "tracker_live_monitoring", True)
            assert c.get("/api/monitor/status").json()["enabled"] is False
    finally:
        mon.stop()


def test_live_cluster_pages_show_every_pipeline_job_and_event(live):
    o = live.get("/api/monitor/overview").json()
    assert o["pipelines"]["total"] >= 4 and o["services"] and o["kinds"]
    p = live.get("/api/monitor/pipelines", params={"q": "telemetry"}).json()
    assert p["total"] >= 1 and p["items"][0]["name"] == "Plant telemetry"
    v = live.get("/api/monitor/pipeline", params={"id": p["items"][0]["id"]}).json()
    assert v["pipeline"]["name"] == "Plant telemetry" and len(v["assets"]) == 7 and v["edges"]
    assert [c["name"] for c in v["linked_cases"]] == ["Predictive maintenance feed"]
    assert v["diagnosis"]["title"] and v["kpis"]
    assert live.get("/api/monitor/pipeline", params={"id": "p:nope"}).status_code == 404
    j = live.get("/api/monitor/jobs", params={"kind": "nifi_flow", "status": "fail"}).json()
    assert [a["name"] for a in j["items"]] == ["CRM_Docs_Ingest"]
    a = live.get("/api/monitor/asset", params={"id": j["items"][0]["id"]}).json()
    assert a["line"] and a["downstream"]
    assert "items" in live.get("/api/monitor/events").json()
    from app.database import SessionLocal
    from app.services.copilot import context_snapshot

    with SessionLocal() as db:
        cluster = context_snapshot(db)["live_pipelines"]["cluster"]
    assert cluster["pipelines"]["total"] >= 4 and "CRM documents" in [p["name"] for p in cluster["needs_attention"]]


def test_data_sources_are_managed_in_the_app_by_managers_only(live, as_user):
    s = live.get("/api/monitor/sources").json()
    assert s["connections"] == [] and s["usecase_demo"] is True
    hub = {"base": "https://127.0.0.1:9/flow-hub/cdp-proxy-api/nifi-app/nifi-api", "services": ["nifi", "cm"], "user": "wl", "secret": "s3cret"}
    assert as_user("someone", "RW").post("/api/monitor/sources/hub", json=hub).status_code == 403
    r = live.post("/api/monitor/sources/hub", json=hub).json()
    names = sorted(c["collector"] for c in r["connections"])
    assert names == ["cm_health@flow-hub", "nifi@flow-hub"]
    assert all(c["has_secret"] and "secret" not in c for c in r["connections"])
    assert r["connections"][0]["url"].startswith("https://127.0.0.1:9/flow-hub/cdp-proxy-api/")
    assert "s3cret" not in live.get("/api/monitor/sources").text
    # A live connection replaces the sample use case pipelines (TRACKER_LIVE_DEMO=auto) ...
    from app.config import get_settings
    get_settings().tracker_live_demo = "auto"
    nifi = next(c for c in r["connections"] if c["service"] == "nifi")
    r = live.put("/api/monitor/sources", json={**nifi, "name": "flow-hub", "secret": ""}).json()
    assert r["usecase_demo"] is False and r["mode"] == "live"
    assert live.post("/api/monitor/sources/hub", json={**hub, "base": "ftp://x"}).status_code == 400
    # ... and they come back when the last connection goes.
    for c in r["connections"]:
        r = live.delete(f"/api/monitor/sources/{c['id']}").json()
    assert r["connections"] == [] and r["usecase_demo"] is True and r["mode"] == "demo"
    d = live.post("/api/monitor/demo", json={"action": "load", "size": "small"}).json()
    assert d["pipelines"] > 0 and d["demo"]["size"] == "small"
    assert live.get("/api/monitor/pipelines", params={"q": "telemetry"}).json()["total"] >= 1  # sample use cases kept
    assert live.post("/api/monitor/demo", json={"action": "remove"}).json()["demo"] is None


def test_one_gateway_from_the_environment(monkeypatch):
    from app.monitor import connections

    env = {"DFM_GATEWAY_URL": "https://gw.example/hub1/cdp-proxy-api/cm-api", "DFM_GATEWAY_SERVICES": "nifi,kafka", "DFM_PASSWORD": "x"}
    srcs = connections.gateway_sources(env)
    assert [(s["service"], s["url"]) for s in srcs] == [("nifi", "https://gw.example/hub1/cdp-proxy-api/nifi-app/nifi-api"), ("kafka", "https://gw.example/hub1/cdp-proxy-api/cm-api")]
    assert srcs[1]["smm_url"].endswith("/smm-api") and all("secret" not in s for s in srcs)
    assert connections.gateway_sources({}) == []
