from app.models import AuditLog, ChecklistItem, EffortEntry, UseCase
from app.database import SessionLocal


def case_ids(client):
    return [r["id"] for r in client.get("/api/portfolio").json()["rows"]]


def test_bulk_delete_removes_cases_and_children_and_keeps_effort_unlinked(demo):
    ids = case_ids(demo)[:2]
    names = {r["id"]: r["name"] for r in demo.get("/api/portfolio").json()["rows"]}
    res = demo.post("/api/use-cases/bulk-delete", json={"ids": ids})
    assert res.status_code == 200 and res.json() == {"deleted": 2}
    remaining = case_ids(demo)
    assert not set(ids) & set(remaining)
    with SessionLocal() as db:
        assert db.query(ChecklistItem).filter(ChecklistItem.use_case_id.in_(ids)).count() == 0
        assert db.query(EffortEntry).filter(EffortEntry.use_case_id.in_(ids)).count() == 0
        assert db.query(EffortEntry).count() > 0
    audit = demo.get("/api/audit?limit=5").json()
    assert any(a["what"].startswith("Deleted 2 use case(s)") and names[ids[0]] in a["what"] for a in audit)


def test_bulk_delete_is_all_or_nothing_and_manager_only(demo, as_user):
    before = case_ids(demo)
    assert demo.post("/api/use-cases/bulk-delete", json={"ids": [before[0], "ghost"]}).status_code == 404
    assert case_ids(demo) == before
    assert demo.post("/api/use-cases/bulk-delete", json={"ids": []}).status_code == 422
    contributor = as_user("c", perm="RW")
    assert contributor.post("/api/use-cases/bulk-delete", json={"ids": before[:1]}).status_code == 403
    assert case_ids(demo) == before


def test_single_delete_still_works(demo):
    uid = case_ids(demo)[0]
    assert demo.delete(f"/api/use-cases/{uid}").status_code == 200
    assert uid not in case_ids(demo)


def test_clear_workspace_requires_confirmation_and_manager(demo, as_user):
    contributor = as_user("c", perm="RW")
    assert contributor.post("/api/settings/clear-workspace", json={"confirm": "CLEAR"}).status_code == 403
    assert demo.post("/api/settings/clear-workspace", json={"confirm": "clear"}).status_code == 400
    assert case_ids(demo)


def test_clear_workspace_removes_records_and_keeps_configuration(demo):
    demo.put("/api/settings/members", json={"username": "lead", "role": "Contributor"})
    before = demo.get("/api/settings").json()
    stages_before = [s["name"] for s in before["stages"]]
    assert stages_before
    assert demo.post("/api/settings/clear-workspace", json={"confirm": "CLEAR"}).status_code == 200

    assert case_ids(demo) == []
    state = demo.get("/api/state").json()
    assert state["has_data"] is False
    assert demo.get("/api/report-templates").json() == []
    assert demo.get("/api/reports").json() == []
    with SessionLocal() as db:
        assert db.query(UseCase).count() == 0
        assert db.query(EffortEntry).count() == 0
        assert [a.what for a in db.query(AuditLog).all()] == ["Cleared the workspace: all use cases, team, effort, reports, templates and history removed"]
    after = demo.get("/api/settings").json()
    assert [s["name"] for s in after["stages"]] == stages_before
    assert after["thresholds"] == before["thresholds"]
    assert {"username": "lead", "role": "Contributor", "email": ""} in after["members"]
    assert demo.post("/api/settings/demo").status_code == 200
    assert len(case_ids(demo)) > 0


def test_state_flags_demo_pack(demo):
    state = demo.get("/api/state").json()
    assert state["has_data"] is True and state["is_demo"] is True


def test_clear_demo_removes_pack_and_allows_reload(demo):
    assert demo.post("/api/settings/clear-demo").status_code == 200
    state = demo.get("/api/state").json()
    assert state["has_data"] is False and state["is_demo"] is False
    assert case_ids(demo) == []
    with SessionLocal() as db:
        assert [a.what for a in db.query(AuditLog).all()] == ["Cleared demo data"]
    assert demo.post("/api/settings/demo").status_code == 200
    assert demo.get("/api/state").json()["is_demo"] is True


def test_clear_demo_refused_after_any_change(demo, as_user):
    contributor = as_user("c", perm="RW")
    assert contributor.post("/api/settings/clear-demo").status_code == 403
    assert demo.delete(f"/api/use-cases/{case_ids(demo)[0]}").status_code == 200
    assert demo.get("/api/state").json()["is_demo"] is False
    res = demo.post("/api/settings/clear-demo")
    assert res.status_code == 409 and "unchanged demo pack" in res.json()["detail"]
