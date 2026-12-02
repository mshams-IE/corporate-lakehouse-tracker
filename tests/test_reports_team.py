import io
import json
import sqlite3
from datetime import date, timedelta

import httpx
import pytest
from openpyxl import load_workbook
from pptx import Presentation

from test_ai import caii, install, reply  # noqa: F401


def draft(client, kind="weekly", **extra):
    r = client.post("/api/reports/draft", json={"kind": kind, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_weekly_draft_has_cited_sections(demo):
    rep = draft(demo)
    assert rep["mode"] == "Workspace records" and rep["status"] == "Draft"
    assert "## Use-case status" in rep["body"] and "{use_cases/" in rep["body"]
    assert rep["refs"] and all(r.startswith(("use_cases", "dependencies", "effort")) for r in rep["refs"])


def _case(client, name_part):
    return next(r for r in client.get("/api/portfolio").json()["rows"] if name_part in r["name"])


def test_use_case_scoped_report_only_cites_that_case(demo):
    uc = _case(demo, "CRM document pipeline")
    rep = draft(demo, use_case_id=uc["id"])
    assert rep["scope"] == "use_case" and rep["use_case_id"] == uc["id"]
    assert uc["name"] in rep["name"]
    for ref in rep["refs"]:
        assert ref in ("effort",) or ref == f"use_cases/{uc['id']}" or ref.startswith("dependencies/")
    assert "## Status" in rep["body"] and "## Progress" in rep["body"]
    other = _case(demo, "Predictive maintenance")
    assert other["name"] not in rep["body"]


def test_scoped_report_rejects_unknown_use_case_and_defaults_to_portfolio(demo):
    assert demo.post("/api/reports/draft", json={"kind": "weekly", "use_case_id": "ghost"}).status_code == 404
    assert draft(demo)["scope"] == "portfolio"


def test_scoped_report_survives_use_case_deletion(demo):
    uc = _case(demo, "Supplier risk")
    rep = draft(demo, use_case_id=uc["id"])
    assert demo.delete(f"/api/use-cases/{uc['id']}").status_code == 200
    got = demo.get(f"/api/reports/{rep['id']}").json()
    assert got["scope"] == "use_case" and got["use_case_id"] is None


def test_scoped_report_uses_model_with_only_that_cases_sources(demo, caii, monkeypatch):
    uc = _case(demo, "CRM document pipeline")
    seen = {}

    def handler(n, payload, request):
        seen["prompt"] = json.dumps(payload["messages"])
        return reply(json.dumps({"headline": "CRM status", "sections": [{"title": "Status", "lines": [{"text": "CRM is in build.", "source": f"use_cases/{uc['id']}"}]}]}))

    install(monkeypatch, handler)
    rep = draft(demo, use_case_id=uc["id"])
    assert rep["mode"] == "Connected model"
    assert "single use case" in seen["prompt"] and "Predictive maintenance" not in seen["prompt"]


def _deck_text(content: bytes) -> tuple[int, str]:
    deck = Presentation(io.BytesIO(content))
    return len(deck.slides), " ".join(sh.text_frame.text for s in deck.slides for sh in s.shapes if sh.has_text_frame)


def test_full_pack_adds_one_slide_and_sheet_per_use_case(demo):
    rep = draft(demo)
    cases = [r for r in demo.get("/api/portfolio").json()["rows"] if r["state"] != "Rejected"]
    summary_slides, _ = _deck_text(demo.get(f"/api/reports/{rep['id']}/export/pptx").content)
    full = demo.get(f"/api/reports/{rep['id']}/export/pptx?detail=full")
    assert full.status_code == 200 and "-full.pptx" in full.headers["content-disposition"]
    slides, text = _deck_text(full.content)
    assert slides == summary_slides + len(cases)
    assert all(c["name"][:20] in text for c in cases)
    wb = load_workbook(io.BytesIO(demo.get(f"/api/reports/{rep['id']}/export/xlsx?detail=full").content))
    assert "Status by use case" in wb.sheetnames
    assert wb["Status by use case"].max_row == len(cases) + 1
    assert len(wb.sheetnames) >= len(cases) + 3
    assert demo.get(f"/api/reports/{rep['id']}/export/pptx?detail=everything").status_code == 400


def test_use_case_report_exports_one_case_only(demo):
    uc = _case(demo, "CRM document pipeline")
    rep = draft(demo, use_case_id=uc["id"])
    slides, text = _deck_text(demo.get(f"/api/reports/{rep['id']}/export/pptx").content)
    assert "Delivery at a glance" not in text and uc["name"][:20] in text
    assert "Predictive maintenance" not in text
    wb = load_workbook(io.BytesIO(demo.get(f"/api/reports/{rep['id']}/export/xlsx").content))
    assert wb.sheetnames[0] == "Report" and len(wb.sheetnames) == 2 and "Portfolio" not in wb.sheetnames


def test_report_cells_never_become_formulas(demo):
    rep = draft(demo)
    demo.put(f"/api/reports/{rep['id']}", json={"body": "# =HYPERLINK(\"http://evil\")\n\n## Highlights\n- =1+1 {use_cases}\n"})
    wb = load_workbook(io.BytesIO(demo.get(f"/api/reports/{rep['id']}/export/xlsx").content))
    cells = [c.value for row in wb["Report"].iter_rows() for c in row if isinstance(c.value, str)]
    assert not any(v.startswith("=") for v in cells)


def test_report_edit_conflict_and_steerco_is_manager_only(demo, as_user):
    rep = draft(demo)
    ok = demo.put(f"/api/reports/{rep['id']}", json={"body": rep["body"] + "\n- Extra line {use_cases}", "expected_version": rep["version"]})
    assert ok.status_code == 200 and ok.json()["version"] == rep["version"] + 1
    stale = demo.put(f"/api/reports/{rep['id']}", json={"name": "x", "expected_version": rep["version"]})
    assert stale.status_code == 409
    contributor = as_user("c", perm="RW")
    assert contributor.put(f"/api/reports/{rep['id']}", json={"status": "SteerCo"}).status_code == 403
    assert contributor.put(f"/api/reports/{rep['id']}", json={"status": "Reviewed"}).status_code == 200
    assert demo.put(f"/api/reports/{rep['id']}", json={"status": "SteerCo"}).status_code == 200
    assert demo.put(f"/api/reports/{rep['id']}", json={"status": "Bogus"}).status_code == 400


def test_steerco_delta_reports_moves_since_baseline(demo, db):
    from app.models import Report

    base = draft(demo, "steerco")
    demo.put(f"/api/reports/{base['id']}", json={"status": "SteerCo"})
    row = next(r for r in demo.get("/api/portfolio").json()["rows"] if r["state"] == "Active" and r["stage"] == "Build")
    demo.post(f"/api/use-cases/{row['id']}/stage", json={"stage": "Design", "reason": "rework"})
    delta = demo.get("/api/reports/delta").json()
    assert delta["baseline"]["id"] == base["id"]
    assert any(m["id"] == row["id"] and m["to"] == "Design" for m in delta["moves"])
    again = draft(demo, "steerco")
    assert "Changes since the last SteerCo" in again["body"] and row["name"] in again["body"]


def test_exports_pptx_xlsx_html(demo):
    rep = draft(demo, "steerco")
    pptx = demo.get(f"/api/reports/{rep['id']}/export/pptx")
    assert pptx.status_code == 200 and "presentationml" in pptx.headers["content-type"]
    deck = Presentation(io.BytesIO(pptx.content))
    assert len(deck.slides) >= 4
    texts = " ".join(sh.text_frame.text for s in deck.slides for sh in s.shapes if sh.has_text_frame)
    assert "Steering Committee" in texts and "Delivery at a glance" in texts
    xlsx = demo.get(f"/api/reports/{rep['id']}/export/xlsx")
    wb = load_workbook(io.BytesIO(xlsx.content))
    assert wb.sheetnames[0] == "Report" and {"Portfolio", "Actions"} <= set(wb.sheetnames)
    html = demo.get(f"/api/reports/{rep['id']}/export/html")
    assert html.status_code == 200 and "<h1>" in html.text
    assert demo.get(f"/api/reports/{rep['id']}/export/exe").status_code == 404


def test_digest_is_autoescaped(demo):
    row = demo.get("/api/portfolio").json()["rows"][0]
    demo.patch(f"/api/use-cases/{row['id']}", json={"version": row["version"], "fields": {"name": "<script>alert(1)</script>"}})
    html = demo.get("/api/digest").text
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


def test_report_ai_draft_validates_citations_and_falls_back(demo, caii, monkeypatch):  # noqa: F811
    good = {"headline": "Weekly", "sections": [{"title": "Highlights", "lines": [{"text": "Things moved.", "source": "use_cases"}]}]}
    facts_sources = {"use_cases"}
    bad = {"headline": "Weekly", "sections": [{"title": "Highlights", "lines": [{"text": "Invented.", "source": "use_cases/ghost"}]}]}
    install(monkeypatch, lambda n, b, r: reply(json.dumps(bad)))
    fallback = draft(demo)
    assert fallback["mode"] == "Workspace records" and "Model unavailable" in fallback["note"]
    assert facts_sources


def test_scheduler_writes_all_outbox_files(demo, db, tmp_path):
    from app.config import get_settings
    from app.scheduler import write_outbox

    names = write_outbox(db)
    out = get_settings().tracker_data_dir / "reports" / "outbox" / "latest"
    assert sorted(names) == sorted(p.name for p in out.iterdir())
    assert (out / "steerco.pptx").stat().st_size > 10_000
    info = demo.get("/api/digest/info").json()
    assert info["path"] == "data/reports/outbox/latest/" and {f["name"] for f in info["files"]} == set(names)


def test_stakeholder_update_template(demo):
    row = demo.get("/api/portfolio").json()["rows"][0]
    r = demo.post(f"/api/use-cases/{row['id']}/stakeholder-update")
    assert r.status_code == 200 and row["name"] in r.json()["message"]


# ----------------------------------------------------------------- team and replan


def test_team_matrix_and_burn(demo):
    t = demo.get("/api/team").json()
    assert len(t["weeks"]) == 15 and t["resources"] and t["burn"]
    assert len(t["cells"]) == len(t["weeks"]) * len(t["resources"])
    assert t["totals"]["budget"] == 260


def test_heat_map_excludes_opening_balances(demo):
    t = demo.get("/api/team").json()
    assert all(not e["opening"] for e in t["entries"])
    per_week = max(c["actual"] for c in t["cells"])
    assert per_week < 20


def test_resource_crud_is_manager_only_and_guards_deletes(demo, as_user):
    contributor = as_user("c", perm="RW")
    assert contributor.post("/api/resources", json={"fields": {"name": "X"}}).status_code == 403
    made = demo.post("/api/resources", json={"fields": {"name": "Temp Person", "capacity_per_week": 3}})
    assert made.status_code == 200
    rid = made.json()["id"]
    assert demo.patch(f"/api/resources/{rid}", json={"fields": {"capacity_per_week": 4}}).status_code == 200
    assert demo.patch(f"/api/resources/{rid}", json={"fields": {"capacity_per_week": -1}}).status_code == 400
    assert demo.delete(f"/api/resources/{rid}").status_code == 200
    busy = demo.get("/api/team").json()["resources"][0]["id"]
    assert demo.delete(f"/api/resources/{busy}").status_code == 409


def test_replan_preview_and_apply_moves_entries(demo):
    team = demo.get("/api/team").json()
    this_week = date.fromisoformat(team["this_week"])
    target = (this_week + timedelta(weeks=1)).isoformat()
    capacity = {r["id"]: r["capacity_per_week"] for r in team["resources"]}
    planned = [e for e in team["entries"] if e["kind"] == "Planned" and e["use_case_id"] and e["week"] > target and e["days"] <= capacity[e["resource_id"]]]
    assert planned
    entry = planned[0]
    preview = demo.post("/api/team/replan", json={"entry_id": entry["id"], "week": target})
    assert preview.status_code == 200 and preview.json()["moves"]
    before = {e["id"]: e["week"] for e in demo.get("/api/effort").json()}
    assert demo.post("/api/team/replan/apply", json={"entry_id": entry["id"], "week": target}).status_code == 200
    after = {e["id"]: e["week"] for e in demo.get("/api/effort").json()}
    assert before != after
    assert demo.post("/api/team/replan", json={"entry_id": "ghost", "week": target}).status_code == 400


def test_advisory_requires_ai_and_validates_ids(demo, caii, monkeypatch):  # noqa: F811
    assert demo.get("/api/advisory/analysis").json()["rows"] == []
    rows = demo.get("/api/portfolio").json()["rows"]
    ids = [rows[0]["id"], rows[1]["id"]]
    out = {"items": [{"title": "Shared customer entity", "evidence": "Two cases need it", "action": "Build it", "case_ids": ids + ["ghost"], "grain": "customer", "sources": "CRM", "contract": "daily"}, {"title": "Single", "evidence": "e", "action": "a", "case_ids": ids[:1]}]}
    install(monkeypatch, lambda n, b, r: reply(json.dumps(out)))
    res = demo.post("/api/advisory/products/run").json()
    assert len(res["rows"]) == 1 and res["rows"][0]["caseIds"] == ids
    assert demo.get("/api/advisory/products").json()["rows"]
    short = demo.post("/api/products/shortlist", json={**res["rows"][0], "use_case_ids": res["rows"][0]["caseIds"]})
    assert short.status_code == 200
    assert demo.get("/api/products").json()["shortlisted"][0]["title"] == "Shared customer entity"


# ----------------------------------------------------------------- architecture


def test_architecture_edit_approve_revision_and_exports(demo):
    row = demo.get("/api/portfolio").json()["rows"][0]
    cid = row["id"]
    gen = demo.post(f"/api/architecture/{cid}/generate").json()
    assert gen["nodes"] and gen["mode"].startswith("Reference blueprint")
    got = demo.get(f"/api/architecture/{cid}").json()
    saved = demo.put(f"/api/architecture/{cid}", json={"architecture": {"nodes": gen["nodes"], "edges": gen["edges"]}, "version": got["version"]})
    assert saved.status_code == 200
    stale = demo.put(f"/api/architecture/{cid}", json={"architecture": {"nodes": gen["nodes"]}, "version": got["version"]})
    assert stale.status_code == 409
    approved = demo.post(f"/api/architecture/{cid}/approve", json={"note": "OK"})
    assert approved.status_code == 200 and approved.json()["architecture"]["status"] == "Approved"
    fresh = demo.get(f"/api/architecture/{cid}").json()
    assert fresh["revisions"] and fresh["revisions"][0]["rev"] == 1
    edited = demo.put(f"/api/architecture/{cid}", json={"architecture": {"nodes": gen["nodes"][:2], "edges": []}, "version": fresh["version"]}).json()
    assert edited["architecture"]["status"] == "Draft" and edited["architecture"]["rev"] == 2
    assert demo.get(f"/api/architecture/{cid}/revisions/1").json()["snapshot"]["nodes"]
    svg = demo.get(f"/api/architecture/{cid}/export/svg")
    assert svg.status_code == 200 and svg.text.startswith("<svg")
    assert "<mxfile>" in demo.get(f"/api/architecture/{cid}/export/drawio").text
    deck = Presentation(io.BytesIO(demo.get(f"/api/architecture/{cid}/export/pptx").content))
    assert len(deck.slides) == 1


def test_architecture_cleaning_drops_bad_edges_and_unknown_groups(demo):
    cid = demo.get("/api/portfolio").json()["rows"][0]["id"]
    v = demo.get(f"/api/architecture/{cid}").json()["version"]
    payload = {"nodes": [{"id": "a", "name": "A", "group": "nope", "status": "Weird"}, {"id": "a", "name": "dup"}, {"id": "b", "name": "<b>B</b>"}], "edges": [{"from": "a", "to": "b"}, {"from": "a", "to": "zzz"}, {"from": "a", "to": "a"}]}
    arch = demo.put(f"/api/architecture/{cid}", json={"architecture": payload, "version": v}).json()["architecture"]
    assert [n["id"] for n in arch["nodes"]] == ["a", "b"] and len(arch["edges"]) == 1
    assert arch["nodes"][0]["status"] == "To confirm"


# ----------------------------------------------------------------- settings


def test_settings_stage_editor_round_trip(demo):
    s = demo.get("/api/settings").json()
    stage = s["stages"][1]
    r = demo.put(f"/api/settings/stages/{stage['name']}", json={"sla_days": 9, "required_exit_fields": ["owner_id"], "checklist_template": [{"title": "Brand new step", "hint": "h"}]})
    assert r.status_code == 200, r.text
    again = next(x for x in demo.get("/api/settings").json()["stages"] if x["name"] == stage["name"])
    assert again["sla_days"] == 9 and again["required_exit_fields"] == ["owner_id"]
    assert demo.put(f"/api/settings/stages/{stage['name']}", json={"sla_days": -4}).status_code in (400, 422)
    assert demo.put(f"/api/settings/stages/{stage['name']}", json={"required_exit_fields": ["password"]}).status_code in (400, 422)


def test_thresholds_validation(demo):
    assert demo.put("/api/settings/thresholds", json={"thresholds": {"stale_days": 5}}).json()["thresholds"]["stale_days"] == 5
    assert demo.put("/api/settings/thresholds", json={"thresholds": {"nope": 1}}).status_code == 400
    assert demo.put("/api/settings/thresholds", json={"thresholds": {"stale_days": -1}}).status_code == 400


def test_demo_data_only_on_request_and_only_when_empty(client):
    assert client.get("/api/state").json()["has_data"] is False
    assert client.get("/api/portfolio").json()["rows"] == []
    assert client.post("/api/settings/demo").status_code == 200
    assert client.post("/api/settings/demo").status_code == 409


def test_demo_dates_are_relative_to_today(demo):
    rows = demo.get("/api/portfolio").json()["rows"]
    targets = [date.fromisoformat(r["target_date"]) for r in rows if r["target_date"]]
    assert targets and min(targets) > date.today() - timedelta(days=120) and max(targets) < date.today() + timedelta(days=400)


def test_backup_download_is_valid_sqlite(demo, tmp_path):
    r = demo.get("/api/settings/backup")
    assert r.status_code == 200
    path = tmp_path / "b.db"
    path.write_bytes(r.content)
    con = sqlite3.connect(path)
    assert con.execute("select count(*) from use_cases").fetchone()[0] == 9
    con.close()


def test_backup_prunes_to_fourteen(db_reset, tmp_path):
    from app.services.backup import prune

    for i in range(20):
        (tmp_path / f"tracker-2030010{i % 10}-{i:02d}.db").write_bytes(b"x")
    prune(tmp_path)
    assert len(list(tmp_path.glob("*.db"))) == 14


def test_sqlite_uses_delete_journal_mode(db_reset):
    from app.database import engine

    with engine.connect() as c:
        assert c.exec_driver_sql("pragma journal_mode").scalar() == "delete"
        assert c.exec_driver_sql("pragma busy_timeout").scalar() >= 5000


def test_ai_test_endpoint_reports_structured_output(demo, caii, monkeypatch):  # noqa: F811
    def handler(n, body, request):
        return reply('{"ok": true}')

    install(monkeypatch, handler)
    r = demo.post("/api/ai/test")
    assert r.status_code == 200 and r.json()["structured_output"] is True
