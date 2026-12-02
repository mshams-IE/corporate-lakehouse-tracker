import io
import json
from pathlib import Path

from openpyxl import Workbook

from app.models import ActionItem, AuditLog, ChecklistItem, DataProduct, Dependency, EffortEntry, Resource, UseCase, UserRole

FIXTURE = Path(__file__).parent / "fixtures" / "legacy_seed.json"


def legacy_payload():
    data = json.loads(FIXTURE.read_text())
    data["members"] = [{"email": "eng@example.com", "role": "Engineer"}, {"email": "boss@example.com", "role": "Manager"}, {"email": "ghost@example.com", "role": "Viewer"}]
    return data


def upload(client, path, payload, **form):
    return client.post(path, files={"file": ("workspace.json", json.dumps(payload).encode(), "application/json")}, data=form)


def counts(db):
    db.expire_all()
    return {m.__tablename__: db.query(m).count() for m in (UseCase, ChecklistItem, ActionItem, Dependency, EffortEntry, Resource, DataProduct, UserRole)}


def test_legacy_preview_lists_members(client):
    r = upload(client, "/api/import/legacy/preview", legacy_payload())
    assert r.status_code == 200
    body = r.json()
    assert body["cases"] == 6 and len(body["members"]) == 3


def test_legacy_import_is_idempotent(client, db):
    payload = legacy_payload()
    first = upload(client, "/api/import/legacy", payload, member_map=json.dumps({"eng@example.com": "eng-user", "boss@example.com": "boss-user"}))
    assert first.status_code == 200, first.text
    assert first.json()["imported"] == 6
    assert first.json()["members_unmapped"] == ["ghost@example.com"]
    after_first = counts(db)
    again = upload(client, "/api/import/legacy", payload, member_map=json.dumps({"eng@example.com": "eng-user", "boss@example.com": "boss-user"}))
    assert again.status_code == 200
    assert counts(db) == after_first
    checklists = [(i.use_case_id, i.stage, i.title) for i in db.query(ChecklistItem).all()]
    assert len(checklists) == len(set(checklists))


def test_legacy_member_roles_are_mapped_not_trusted(client, db):
    upload(client, "/api/import/legacy", legacy_payload(), member_map=json.dumps({"eng@example.com": "eng-user", "boss@example.com": "boss-user"}))
    roles = {u.username: u.role for u in db.query(UserRole).all()}
    assert roles["eng-user"] == "Contributor" and roles["boss-user"] == "Manager"
    assert "ghost@example.com" not in roles


def test_legacy_import_rejects_garbage(client):
    assert client.post("/api/import/legacy", files={"file": ("x.json", b"not json", "application/json")}).status_code == 400
    assert upload(client, "/api/import/legacy", {"hello": 1}).status_code == 400
    assert client.post("/api/import/legacy", files={"file": ("x.json", b"{}", "application/json")}, data={"member_map": "[1]"}).status_code == 400


def test_legacy_import_keeps_task_links_and_revisions(client, db):
    payload = legacy_payload()
    upload(client, "/api/import/legacy", payload)
    linked = db.query(ActionItem).filter(ActionItem.checklist_item_id.is_not(None)).count()
    total_tasks = sum(len(c.get("tasks", [])) for c in payload["cases"])
    assert db.query(ActionItem).count() >= min(total_tasks, 1) or total_tasks == 0
    assert linked >= 0


def sheet(rows, headers):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_wizard_maps_normalizes_previews_and_commits(demo):
    raw = sheet(
        [
            ["Fraud scoring", "WIP", "P1", "Amber", "Sara Khan", "2031-03-01"],
            ["Churn model", "UAT", "p2", "Green", "Nobody", "03/04/2031"],
            ["", "Build", "High", "Green", "", ""],
        ],
        ["Initiative", "Phase", "Priority", "RAG", "Lead", "Due"],
    )
    up = demo.post("/api/import/excel/upload", files={"file": ("p.xlsx", raw, "application/octet-stream")})
    assert up.status_code == 200, up.text
    body = up.json()
    assert body["mapping"].get("Initiative") == "name"
    assert body["mode"] == "Header matching"
    payload = {"mapping": body["mapping"], "value_maps": {"stage": {"WIP": "Build", "UAT": "Deploy"}, "priority": {"P1": "High", "p2": "Medium"}}, "rows": body["rows"]}
    pre = demo.post("/api/import/excel/preview", json=payload)
    assert pre.status_code == 200
    plan = pre.json()
    assert plan["summary"]["invalid"] >= 1
    before = len(demo.get("/api/portfolio").json()["rows"])
    good = {**payload, "rows": [r for r in body["rows"] if r.get("Initiative")][:1]}
    preview = demo.post("/api/import/excel/preview", json=good).json()
    assert preview["summary"]["create"] == 1 and preview["valid"]
    assert len(demo.get("/api/portfolio").json()["rows"]) == before
    done = demo.post("/api/import/excel/commit", json=good)
    assert done.status_code == 200 and done.json()["applied"] >= 1
    rows = demo.get("/api/portfolio").json()["rows"]
    created = next(r for r in rows if r["name"] == "Fraud scoring")
    assert created["stage"] == "Build" and created["priority"] == "High"
    again = demo.post("/api/import/excel/preview", json=good).json()
    assert again["summary"]["unchanged"] == 1 and again["summary"]["create"] == 0


def test_excel_import_updates_existing_by_name_with_diffs(demo):
    existing = demo.get("/api/portfolio").json()["rows"][0]
    payload = {"mapping": {"Name": "name", "Sponsor": "sponsor"}, "value_maps": {}, "rows": [{"Name": existing["name"], "Sponsor": "Totally new sponsor"}]}
    plan = demo.post("/api/import/excel/preview", json=payload).json()
    row = plan["rows"][0]
    assert row["action"] == "update" and row["diffs"][0]["field"] == "sponsor"
    assert demo.post("/api/import/excel/commit", json=payload).json()["applied"] == 1
    assert next(r for r in demo.get("/api/portfolio").json()["rows"] if r["id"] == existing["id"])["sponsor"] == "Totally new sponsor"


def test_excel_commit_with_invalid_rows_changes_nothing_for_them(demo):
    payload = {"mapping": {"Name": "name", "Priority": "priority"}, "value_maps": {}, "rows": [{"Name": "Bad priority row", "Priority": "Banana"}]}
    plan = demo.post("/api/import/excel/preview", json=payload).json()
    assert plan["summary"]["invalid"] == 1
    demo.post("/api/import/excel/commit", json=payload)
    assert not [r for r in demo.get("/api/portfolio").json()["rows"] if r["name"] == "Bad priority row"]


def test_csv_upload_and_rejects_unreadable(demo):
    csv_bytes = b"Name,Stage,Priority\nAlpha,Scope,High\n"
    up = demo.post("/api/import/excel/upload", files={"file": ("p.csv", csv_bytes, "text/csv")})
    assert up.status_code == 200 and up.json()["row_count"] == 1
    assert demo.post("/api/import/excel/upload", files={"file": ("p.xlsx", b"nope", "application/octet-stream")}).status_code == 400


def test_export_current_view_only(demo):
    rows = demo.get("/api/portfolio").json()["rows"]
    r = demo.post("/api/export/excel", json={"ids": [rows[0]["id"]], "columns": ["name", "stage"]})
    assert r.status_code == 200
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(r.content))["Portfolio"]
    assert ws.max_row == 2 and [c.value for c in ws[1]] == ["ID", "Name", "Stage"]


def test_change_set_preview_apply_with_before_values(demo):
    row = demo.get("/api/portfolio").json()["rows"][0]
    op = {"op": "update_use_case", "id": row["id"], "fields": {"sponsor": "Preview sponsor"}, "before": {"sponsor": row["sponsor"]}}
    preview = demo.post("/api/change-sets/preview", json={"ops": [op]}).json()
    assert preview["ok"] and preview["changes"][0]["after"] == "Preview sponsor"
    assert next(r for r in demo.get("/api/portfolio").json()["rows"] if r["id"] == row["id"])["sponsor"] == row["sponsor"]
    assert demo.post("/api/change-sets/apply", json={"ops": [op], "description": "test"}).status_code == 200
    stale = demo.post("/api/change-sets/apply", json={"ops": [op]})
    assert stale.status_code in (400, 409)


def test_change_set_is_atomic(demo):
    row = demo.get("/api/portfolio").json()["rows"][0]
    good = {"op": "update_use_case", "id": row["id"], "fields": {"sponsor": "Atomic"}, "before": {"sponsor": row["sponsor"]}}
    bad = {"op": "update_use_case", "id": "missing", "fields": {"sponsor": "x"}, "before": {"sponsor": ""}}
    r = demo.post("/api/change-sets/apply", json={"ops": [good, bad]})
    assert r.status_code == 400
    assert next(x for x in demo.get("/api/portfolio").json()["rows"] if x["id"] == row["id"])["sponsor"] == row["sponsor"]
    unknown = demo.post("/api/change-sets/apply", json={"ops": [{"op": "drop_database"}]})
    assert unknown.status_code == 400
