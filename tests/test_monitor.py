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
