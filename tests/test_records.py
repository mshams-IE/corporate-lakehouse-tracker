from datetime import date

import pytest

from app.models import AuditLog, ChecklistItem, UseCase


def case_by_name(client, name):
    return next(r for r in client.get("/api/portfolio").json()["rows"] if r["name"] == name)


def first_case(client, stage):
    return next(r for r in client.get("/api/portfolio").json()["rows"] if r["stage"] == stage and r["state"] == "Active")


def test_patch_uses_allow_list_and_version(demo):
    row = first_case(demo, "Build")
    ok = demo.patch(f"/api/use-cases/{row['id']}", json={"version": row["version"], "fields": {"sponsor": "Layla"}})
    assert ok.status_code == 200
    stale = demo.patch(f"/api/use-cases/{row['id']}", json={"version": row["version"], "fields": {"sponsor": "Other"}})
    assert stale.status_code == 409
    for field in ("stage", "state", "id", "version", "created_at", "stage_entered_at", "bogus"):
        r = demo.patch(f"/api/use-cases/{row['id']}", json={"version": ok.json()["version"], "fields": {field: "x"}})
        assert r.status_code == 400, field


def test_field_validation(demo):
    row = first_case(demo, "Build")
    v = row["version"]
    for fields in ({"priority": "Urgent"}, {"target_date": "not-a-date"}, {"owner_id": "missing"}, {"health": "Great"}, {"name": ""}):
        r = demo.patch(f"/api/use-cases/{row['id']}", json={"version": v, "fields": fields})
        assert r.status_code == 400, fields


def test_audit_is_json_safe_for_dates(demo, db):
    row = first_case(demo, "Build")
    r = demo.patch(f"/api/use-cases/{row['id']}", json={"version": row["version"], "fields": {"target_date": "2031-01-02"}})
    assert r.status_code == 200
    log = db.query(AuditLog).order_by(AuditLog.at.desc()).first()
    assert log.changes[0]["after"] == "2031-01-02"


def test_gate_blocks_without_reason_and_override_is_audited(demo, db):
    row = next(r for r in demo.get("/api/portfolio").json()["rows"] if r["state"] == "Active" and r["stage"] == "Scope")
    detail = demo.get(f"/api/use-cases/{row['id']}").json()
    bare = demo.post(f"/api/use-cases/{row['id']}/advance", json={})
    if detail["gate_errors"]:
        assert bare.status_code == 409
        body = bare.json()["detail"]
        assert body["gate_errors"]
        forced = demo.post(f"/api/use-cases/{row['id']}/advance", json={"override_reason": "SteerCo approved"})
        assert forced.status_code == 200
        log = db.query(AuditLog).filter(AuditLog.reason == "SteerCo approved").first()
        assert log and log.use_case_ids == [row["id"]]
        assert any(c.get("path", "").endswith("overridden_gate") or "gate" in str(c) for c in log.changes)
    else:
        assert bare.status_code == 200


def test_moving_back_and_skipping_need_reason(demo):
    row = first_case(demo, "Build")
    assert demo.post(f"/api/use-cases/{row['id']}/stage", json={"stage": "Design"}).status_code in (400, 409)
    assert demo.post(f"/api/use-cases/{row['id']}/stage", json={"stage": "Design", "reason": "Rework"}).status_code == 200
    assert demo.post(f"/api/use-cases/{row['id']}/stage", json={"stage": "Live"}).status_code in (400, 409)


def test_pause_and_reject_need_reason_and_resume_works(demo):
    row = first_case(demo, "Build")
    assert demo.post(f"/api/use-cases/{row['id']}/state", json={"state": "On hold"}).status_code == 400
    assert demo.post(f"/api/use-cases/{row['id']}/state", json={"state": "On hold", "reason": "Waiting for data"}).status_code == 200
    detail = demo.get(f"/api/use-cases/{row['id']}").json()
    assert detail["use_case"]["state"] == "On hold" or detail.get("state") == "On hold"
    assert demo.post(f"/api/use-cases/{row['id']}/state", json={"state": "Active"}).status_code == 200
    assert demo.post(f"/api/use-cases/{row['id']}/state", json={"state": "Rejected"}).status_code == 400


def test_checklist_has_no_duplicates_and_startup_dedupes(demo, db):
    from app.services.lifecycle import dedupe_checklists, seed_checklist_for_use_case

    uc = db.query(UseCase).first()
    seed_checklist_for_use_case(db, uc)
    seed_checklist_for_use_case(db, uc)
    db.commit()
    seen = {(i.stage, i.title) for i in uc.checklist_items}
    assert len(seen) == len(uc.checklist_items)
    assert dedupe_checklists(db) == 0


def test_dedupe_removes_existing_duplicates(db_reset):
    from sqlalchemy import text

    from app.database import SessionLocal, engine
    from app.models import UseCase as UC
    from app.services.lifecycle import dedupe_checklists

    with engine.begin() as conn:
        conn.execute(text("DROP INDEX IF EXISTS uq_checklist_stage_title"))
    db = SessionLocal()
    try:
        uc = UC(name="Dup")
        db.add(uc)
        db.flush()
        try:
            db.add_all([ChecklistItem(use_case_id=uc.id, stage="Scope", title="Business Context", status="Open"), ChecklistItem(use_case_id=uc.id, stage="Scope", title="Business Context", status="Done")])
            db.commit()
        except Exception:
            db.rollback()
            pytest.skip("unique constraint is enforced at the table level")
        removed = dedupe_checklists(db)
        assert removed == 1
        remaining = db.query(ChecklistItem).filter_by(use_case_id=uc.id).all()
        assert len(remaining) == 1 and remaining[0].status == "Done"
    finally:
        db.close()


def test_create_use_case_seeds_checklist_once(client):
    r = client.post("/api/use-cases", json={"fields": {"name": "Fresh idea", "priority": "High"}})
    assert r.status_code == 200
    detail = client.get(f"/api/use-cases/{r.json()['id']}").json()
    titles = [(i["stage"], i["title"]) for i in detail["checklist"]]
    assert len(titles) == len(set(titles)) and titles


def test_checklist_action_dependency_effort_crud(demo):
    row = first_case(demo, "Build")
    cid = row["id"]
    item = demo.post(f"/api/use-cases/{cid}/checklist", json={"stage": "Build", "title": "Custom step"})
    assert item.status_code == 200, item.text
    item_id = item.json()["id"]
    assert demo.post(f"/api/use-cases/{cid}/checklist", json={"stage": "Build", "title": "Custom step"}).status_code in (400, 409)
    detail = demo.get(f"/api/use-cases/{cid}").json()
    version = next(i["version"] for i in detail["checklist"] if i["id"] == item_id) if "version" in detail["checklist"][0] else None
    patch = demo.patch(f"/api/checklist/{item_id}", json={"fields": {"status": "Done", "notes": "ok"}, **({"version": version} if version else {})})
    assert patch.status_code == 200, patch.text
    action = demo.post(f"/api/use-cases/{cid}/actions", json={"fields": {"name": "Call sponsor", "due": "2030-01-01"}})
    assert action.status_code == 200, action.text
    aid = action.json()["id"]
    assert demo.patch(f"/api/actions/{aid}", json={"fields": {"state": "Done"}}).status_code == 200
    assert demo.patch(f"/api/actions/{aid}", json={"fields": {"state": "Weird"}}).status_code == 400
    assert demo.delete(f"/api/actions/{aid}").status_code == 200
    dep = demo.post("/api/dependencies", json={"fields": {"name": "Network ticket", "use_case_ids": [cid]}})
    assert dep.status_code == 200, dep.text
    assert demo.patch(f"/api/dependencies/{dep.json()['id']}", json={"fields": {"status": "Closed"}}).status_code == 200
    res = demo.get("/api/portfolio").json()["people"][0]["id"]
    eff = demo.post("/api/effort", json={"fields": {"resource_id": res, "use_case_id": cid, "week": "2030-01-07", "kind": "Planned", "days": 2}})
    assert eff.status_code == 200, eff.text
    assert demo.post("/api/effort", json={"fields": {"resource_id": res, "week": "2030-01-07", "kind": "Planned", "days": -1}}).status_code == 400
    assert demo.delete(f"/api/effort/{eff.json()['id']}").status_code == 200


def test_bulk_edit_is_atomic_and_allow_listed(demo):
    rows = demo.get("/api/portfolio").json()["rows"][:3]
    ids = [r["id"] for r in rows]
    ok = demo.post("/api/use-cases/bulk", json={"ids": ids, "fields": {"priority": "Low"}})
    assert ok.status_code == 200, ok.text
    assert all(r["priority"] == "Low" for r in demo.get("/api/portfolio").json()["rows"] if r["id"] in ids)
    bad = demo.post("/api/use-cases/bulk", json={"ids": ids, "fields": {"priority": "Nope"}})
    assert bad.status_code == 400
    assert demo.post("/api/use-cases/bulk", json={"ids": ids, "fields": {"stage": "Live"}}).status_code == 400
    assert all(r["priority"] == "Low" for r in demo.get("/api/portfolio").json()["rows"] if r["id"] in ids)


def test_health_suggestion_is_computed_and_acceptable(demo):
    rows = demo.get("/api/portfolio").json()["rows"]
    row = rows[0]
    detail = demo.get(f"/api/use-cases/{row['id']}").json()
    assert "health_suggestion" in detail
    assert demo.post(f"/api/use-cases/{row['id']}/health/accept").status_code == 200


def test_saved_views_and_custom_fields(demo):
    assert demo.post("/api/custom-fields", json={"key": "region", "label": "Region", "field_type": "text"}).status_code == 200
    row = demo.get("/api/portfolio").json()["rows"][0]
    assert demo.patch(f"/api/use-cases/{row['id']}", json={"version": row["version"], "fields": {"cf.region": "EMEA"}}).status_code == 200
    again = next(r for r in demo.get("/api/portfolio").json()["rows"] if r["id"] == row["id"])
    assert again["custom_fields"]["region"] == "EMEA"
    assert demo.post("/api/views", json={"name": "Mine", "config": {"filters": {"stage": "Build"}}}).status_code == 200
    assert any(v["name"] == "Mine" for v in demo.get("/api/views").json())
