import json
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.ai.inference import InferenceError, complete, connection_info, stream_complete
from app.auth import CurrentUser, check_write_origin, get_current_user, require_role
from app.database import get_db
from app.legacy_import import import_workspace
from app.models import (
    ActionItem,
    AdvisoryCache,
    AlertSnooze,
    ChecklistItem,
    CustomFieldDef,
    DataProduct,
    Dependency,
    EffortEntry,
    MeetingReview,
    PortfolioView,
    Report,
    Resource,
    UseCase,
    UserRole,
    WorkspaceMeta,
    new_id,
)
from app.reports.pptx_export import build_steerco_pptx
from app.schemas import ChangeSetApply, ChatIn, ImportLegacyIn, ReviewIn, SnoozeIn, UseCasePatch
from app.services.advisory import run_advisory
from app.services.alerts import compute_alerts
from app.services.audit import log_change
from app.services.change_sets import apply_ops
from app.services.excel_io import ai_map_columns, deterministic_map, export_xlsx, parse_upload, preview_import
from app.services.lifecycle import advance_stage, gate_errors, seed_checklist_for_use_case, suggest_health
from app.services.metrics import changes_since_steerco, local_executive_brief, today_kpis
from app.services.reports_builder import draft_report, digest_html
from app.services.rule_review import rule_review

router = APIRouter(prefix="/api")


@router.get("/state")
def get_state(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = db.query(WorkspaceMeta).first()
    return {
        "user": user.username,
        "role": user.role,
        "ai": connection_info(),
        "budget": ws.budget_person_days if ws else 260,
        "as_of": ws.as_of.isoformat() if ws and ws.as_of else date.today().isoformat(),
    }


@router.get("/portfolio")
def portfolio(db: Session = Depends(get_db)):
    resources = {r.id: r.name for r in db.query(Resource).all()}
    rows = []
    for c in db.query(UseCase).order_by(UseCase.rank.nulls_last(), UseCase.name).all():
        rows.append(
            {
                **{k: getattr(c, k) for k in ["id", "name", "summary", "stage", "state", "priority", "health", "sponsor", "next_milestone", "rank", "version", "custom_fields"]},
                "owner_id": c.owner_id,
                "owner_name": resources.get(c.owner_id or "", "Unassigned"),
                "target_date": c.target_date.isoformat() if c.target_date else None,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None,
                "health_suggested": c.health_suggested,
            }
        )
    return {"rows": rows}


@router.get("/use-cases/{case_id}")
def use_case_detail(case_id: str, db: Session = Depends(get_db)):
    c = db.query(UseCase).filter(UseCase.id == case_id).first()
    if not c:
        raise HTTPException(404, "Use case not found")
    checklist = sorted(c.checklist_items, key=lambda x: (x.stage, x.sort_order))
    actions = db.query(ActionItem).filter(ActionItem.use_case_id == case_id).all()
    deps = [d for d in db.query(Dependency).all() if case_id in (d.use_case_ids or [])]
    return {
        "use_case": {
            "id": c.id,
            "name": c.name,
            "summary": c.summary,
            "stage": c.stage,
            "state": c.state,
            "priority": c.priority,
            "health": c.health,
            "health_suggested": c.health_suggested,
            "owner_id": c.owner_id,
            "sponsor": c.sponsor,
            "target_date": c.target_date.isoformat() if c.target_date else None,
            "next_milestone": c.next_milestone,
            "requested": c.requested,
            "offered": c.offered,
            "agreed": c.agreed,
            "conditions": c.conditions,
            "architecture": c.architecture,
            "commission": c.commission,
            "version": c.version,
        },
        "checklist": [
            {
                "id": i.id,
                "stage": i.stage,
                "title": i.title,
                "status": i.status,
                "notes": i.notes,
                "evidence": i.evidence,
                "due": i.due.isoformat() if i.due else None,
            }
            for i in checklist
        ],
        "actions": [
            {"id": a.id, "name": a.name, "state": a.state, "owner_id": a.owner_id, "due": a.due.isoformat() if a.due else None, "evidence": a.evidence}
            for a in actions
        ],
        "dependencies": [
            {"id": d.id, "name": d.name, "status": d.status, "next_action": d.next_action, "use_case_ids": d.use_case_ids}
            for d in deps
        ],
        "gate_errors": gate_errors(c, None),
        "health_suggested": suggest_health(c),
    }


@router.post("/use-cases")
def create_use_case(
    request: Request,
    body: dict,
    user: CurrentUser = Depends(require_role("Manager", "Contributor")),
    db: Session = Depends(get_db),
):
    check_write_origin(request)
    uc = UseCase(
        id=new_id(),
        name=body.get("name", "New use case"),
        summary=body.get("summary", ""),
        stage=body.get("stage", "Intake"),
    )
    db.add(uc)
    db.flush()
    seed_checklist_for_use_case(db, uc)
    log_change(db, user.username, "Use case created", [{"path": f"use_cases/{uc.id}", "before": None, "after": uc.name}])
    db.commit()
    return {"id": uc.id}


@router.patch("/use-cases/{case_id}")
def patch_use_case(
    case_id: str,
    request: Request,
    body: UseCasePatch,
    user: CurrentUser = Depends(require_role("Manager", "Contributor")),
    db: Session = Depends(get_db),
):
    check_write_origin(request)
    uc = db.query(UseCase).filter(UseCase.id == case_id).first()
    if not uc:
        raise HTTPException(404)
    if uc.version != body.version:
        raise HTTPException(409, "Version conflict")
    changes = []
    for k, v in body.fields.items():
        if not hasattr(uc, k):
            continue
        before = getattr(uc, k)
        if k == "target_date" and v:
            v = date.fromisoformat(v[:10])
        setattr(uc, k, v)
        changes.append({"path": f"use_cases/{uc.id}/{k}", "before": before, "after": v})
    uc.version += 1
    uc.updated_at = datetime.now(timezone.utc)
    log_change(db, user.username, "Use case updated", changes)
    db.commit()
    return {"version": uc.version}


@router.post("/use-cases/{case_id}/advance")
def advance(
    case_id: str,
    request: Request,
    body: dict,
    user: CurrentUser = Depends(require_role("Manager")),
    db: Session = Depends(get_db),
):
    check_write_origin(request)
    uc = db.query(UseCase).filter(UseCase.id == case_id).first()
    if not uc:
        raise HTTPException(404)
    try:
        nxt = advance_stage(db, uc, body.get("override_reason"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    log_change(db, user.username, f"Advanced to {nxt}", [{"path": f"use_cases/{uc.id}/stage", "after": nxt}])
    db.commit()
    return {"stage": nxt}


@router.get("/today")
def today_page(db: Session = Depends(get_db)):
    alerts = compute_alerts(db)
    kpis = today_kpis(db)
    brief = local_executive_brief(db)
    db.commit()
    return {"alerts": alerts, "kpis": kpis, "brief": brief}


@router.post("/today/brief/generate")
async def generate_brief(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    sources = today_kpis(db)
    try:
        raw = await complete(
            [
                {
                    "role": "system",
                    "content": "Write a JSON object with headline and lines (3 items with text and source keys). Factual only.",
                },
                {"role": "user", "content": json.dumps(sources)},
            ]
        )
        data = json.loads(raw.replace("```json", "").replace("```", ""))
        return {"mode": "Connected model", **data}
    except (InferenceError, json.JSONDecodeError):
        return local_executive_brief(db)


@router.post("/alerts/snooze")
def snooze_alert(
    request: Request,
    body: SnoozeIn,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_write_origin(request)
    row = db.query(AlertSnooze).filter(AlertSnooze.alert_key == body.alert_key).first()
    if not row:
        row = AlertSnooze(alert_key=body.alert_key)
        db.add(row)
    row.dismissed = body.dismiss
    row.until = datetime.now(timezone.utc) + timedelta(days=body.days)
    db.commit()
    return {"ok": True}


@router.post("/change-sets/apply")
def apply_change_set(
    request: Request,
    body: ChangeSetApply,
    user: CurrentUser = Depends(require_role("Manager", "Contributor")),
    db: Session = Depends(get_db),
):
    check_write_origin(request)
    try:
        apply_ops(db, user.username, body.ops)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/chat")
async def chat(body: ChatIn, db: Session = Depends(get_db)):
    if len(body.question) > 4000:
        raise HTTPException(400, "Question too long")
    if not connection_info()["configured"]:
        kpis = today_kpis(db)
        return {"mode": "Workspace lookup", "text": f"Active: {kpis['active']}, budget balance: {kpis['effort']['balance']:.0f}"}
    cases = db.query(UseCase).limit(40).all()
    snapshot = {"use_cases": [{"name": c.name, "stage": c.stage, "health": c.health} for c in cases]}
    text = await complete(
        [
            {"role": "system", "content": "Corporate Lakehouse assistant. Answer from snapshot only. JSON workspace in user message."},
            *body.history[-8:],
            {"role": "user", "content": json.dumps({"workspace": snapshot, "question": body.question})},
        ]
    )
    return {"mode": "Connected model", "text": text[:22000]}


@router.post("/chat/stream")
async def chat_stream(body: ChatIn):
    async def gen():
        async for chunk in stream_complete([{"role": "user", "content": body.question}]):
            yield chunk

    return StreamingResponse(gen(), media_type="text/plain")


@router.post("/review")
async def review_notes(body: ReviewIn, db: Session = Depends(get_db)):
    cases = []
    for c in db.query(UseCase).all():
        steps = [{"title": i.title, "state": i.status, "notes": i.notes} for i in c.checklist_items]
        cases.append({"id": c.id, "name": c.name, "steps": steps})
    if body.local or not connection_info()["configured"]:
        items = rule_review(cases, body.text)
        return {"mode": "Local rules", "items": items}
    raw = await complete(
        [
            {"role": "system", "content": "Extract updates as JSON array with caseId, step, field, after, sourceIndex, clarify."},
            {"role": "user", "content": json.dumps({"projects": cases, "passages": body.text[:50000]})},
        ]
    )
    try:
        items = json.loads(raw.replace("```json", "").replace("```", ""))
    except json.JSONDecodeError:
        raise HTTPException(502, "Invalid model review")
    return {"mode": "Connected model", "items": items if isinstance(items, list) else items.get("items", [])}


@router.post("/advisory/{kind}")
async def advisory(kind: str, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return await run_advisory(db, kind)
    except InferenceError as e:
        raise HTTPException(e.status, str(e))


@router.get("/advisory/{kind}")
def get_advisory(kind: str, db: Session = Depends(get_db)):
    cache = db.query(AdvisoryCache).filter(AdvisoryCache.kind == kind).first()
    return cache.rows if cache else []


@router.get("/team")
def team(db: Session = Depends(get_db)):
    ws = db.query(WorkspaceMeta).first()
    entries = db.query(EffortEntry).all()
    used = sum(e.days for e in entries if e.kind == "Actual")
    planned = sum(e.days for e in entries if e.kind == "Planned")
    budget = ws.budget_person_days if ws else 260
    return {
        "budget": budget,
        "used": used,
        "planned": planned,
        "balance": budget - used,
        "headroom": budget - used - planned,
        "resources": db.query(Resource).all(),
        "entries": [
            {
                "id": e.id,
                "resource_id": e.resource_id,
                "use_case_id": e.use_case_id,
                "week": e.week.isoformat(),
                "kind": e.kind,
                "days": e.days,
                "step": e.step,
                "note": e.note,
            }
            for e in entries
        ],
    }


@router.post("/replan/simulate")
def replan_simulate(body: dict, db: Session = Depends(get_db)):
    from app.services.replan import simulate

    entries = body.get("entries") or [
        {"id": e.id, "caseId": e.use_case_id, "resource": e.resource_id, "week": e.week.isoformat(), "days": e.days, "kind": e.kind}
        for e in db.query(EffortEntry).all()
    ]
    cases = [{"id": c.id, "priority": c.priority, "rank": c.rank} for c in db.query(UseCase).all()]
    resources = [{"id": r.id, "name": r.name, "capacity": r.capacity_per_week} for r in db.query(Resource).all()]
    try:
        return simulate(entries, cases, resources, body["entry_id"], body["week"])
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/reports")
def list_reports(db: Session = Depends(get_db)):
    return db.query(Report).order_by(Report.created_at.desc()).all()


@router.post("/reports/draft")
def create_report(body: dict, user: CurrentUser = Depends(require_role("Manager")), db: Session = Depends(get_db)):
    start = date.fromisoformat(body["start"][:10])
    end = date.fromisoformat(body["end"][:10])
    return draft_report(db, start, end)


@router.get("/reports/{report_id}/export/pptx")
def export_pptx(report_id: str, db: Session = Depends(get_db)):
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(404)
    slides = [{"title": "Executive summary", "body": r.body[:8000]}]
    data = build_steerco_pptx(r.name, f"{r.start} – {r.end}", slides)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")


@router.get("/reports/digest/html")
def digest(db: Session = Depends(get_db)):
    return Response(digest_html(db), media_type="text/html")


@router.get("/steerco/delta")
def steerco_delta(db: Session = Depends(get_db)):
    return {"changes": changes_since_steerco(db)}


@router.post("/import/legacy")
def import_legacy(
    request: Request,
    body: ImportLegacyIn,
    user: CurrentUser = Depends(require_role("Manager")),
    db: Session = Depends(get_db),
):
    check_write_origin(request)
    count = import_workspace(db, body.workspace, body.member_map)
    return {"imported": count}


@router.post("/import/excel/map")
async def excel_map(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw = await file.read()
    headers, rows = parse_upload(file.filename or "upload.xlsx", raw)
    mapping = await ai_map_columns(headers)
    if not mapping:
        mapping = deterministic_map(headers)
    return {"headers": headers, "mapping": mapping, "row_count": len(rows)}


@router.post("/import/excel/preview")
async def excel_preview(body: dict, db: Session = Depends(get_db)):
    return preview_import(db, body["mapping"], body["rows"])


@router.get("/export/excel")
def excel_export(db: Session = Depends(get_db)):
    data = export_xlsx(db)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": "attachment; filename=portfolio.xlsx"})


@router.get("/ai/status")
def ai_status():
    return connection_info()


@router.post("/ai/test")
async def ai_test():
    try:
        text = await complete([{"role": "user", "content": "Reply with OK."}], max_tokens=16)
        return {"ok": True, "text": text}
    except InferenceError as e:
        raise HTTPException(e.status, str(e))


@router.get("/settings")
def settings(db: Session = Depends(get_db)):
    ws = db.query(WorkspaceMeta).first()
    return {
        "blueprint": ws.blueprint if ws else {},
        "members": db.query(UserRole).all(),
        "custom_fields": db.query(CustomFieldDef).all(),
        "views": db.query(PortfolioView).all(),
        "ai": connection_info(),
    }


@router.post("/settings/members")
def set_member(request: Request, body: dict, user: CurrentUser = Depends(require_role("Manager")), db: Session = Depends(get_db)):
    check_write_origin(request)
    row = db.query(UserRole).filter(UserRole.username == body["username"]).first()
    if not row:
        row = UserRole(username=body["username"])
        db.add(row)
    row.role = body["role"]
    row.email = body.get("email", "")
    db.commit()
    return {"ok": True}


@router.post("/meetings")
def save_meeting(request: Request, body: dict, user: CurrentUser = Depends(require_role("Manager", "Contributor")), db: Session = Depends(get_db)):
    check_write_origin(request)
    m = MeetingReview(
        id=new_id(),
        name=body.get("title", "Standup"),
        source_text=body.get("text", ""),
        mode=body.get("mode", "Local rules"),
        items=body.get("items", []),
    )
    db.add(m)
    db.commit()
    return {"id": m.id}


@router.get("/meetings")
def list_meetings(db: Session = Depends(get_db)):
    return db.query(MeetingReview).order_by(MeetingReview.at.desc()).all()


@router.get("/architecture/{case_id}")
def architecture(case_id: str, db: Session = Depends(get_db)):
    c = db.query(UseCase).filter(UseCase.id == case_id).first()
    if not c:
        raise HTTPException(404)
    return c.architecture or {"status": "Draft", "nodes": [], "edges": []}


@router.put("/architecture/{case_id}")
def save_architecture(
    case_id: str,
    request: Request,
    body: dict,
    user: CurrentUser = Depends(require_role("Manager", "Contributor")),
    db: Session = Depends(get_db),
):
    check_write_origin(request)
    c = db.query(UseCase).filter(UseCase.id == case_id).first()
    if not c:
        raise HTTPException(404)
    c.architecture = body
    c.version += 1
    log_change(db, user.username, "Architecture updated", [{"path": f"use_cases/{case_id}/architecture"}])
    db.commit()
    return {"ok": True}


@router.get("/products")
def products(db: Session = Depends(get_db)):
    cache = db.query(AdvisoryCache).filter(AdvisoryCache.kind == "products").first()
    shortlisted = db.query(DataProduct).filter(DataProduct.shortlisted == True).all()  # noqa: E712
    return {"proposed": cache.rows if cache else [], "shortlisted": shortlisted}


@router.post("/products/shortlist")
def shortlist(body: dict, user: CurrentUser = Depends(require_role("Manager")), db: Session = Depends(get_db)):
    p = DataProduct(
        id=body.get("id", new_id()),
        title=body.get("title", ""),
        evidence=body.get("evidence", ""),
        action=body.get("action", ""),
        grain=body.get("grain", ""),
        sources=body.get("sources", ""),
        contract=body.get("contract", ""),
        use_case_ids=body.get("caseIds", []),
        shortlisted=True,
    )
    db.add(p)
    db.commit()
    return {"ok": True}


@router.post("/intake/smart")
async def smart_intake(body: dict, db: Session = Depends(get_db)):
    text = body.get("notes", "")[:50000]
    if connection_info()["configured"]:
        raw = await complete(
            [
                {"role": "system", "content": "Draft use case JSON: name, summary, sponsor, requested, conditions, next_milestone."},
                {"role": "user", "content": text},
            ]
        )
        draft = json.loads(raw.replace("```json", "").replace("```", ""))
    else:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        draft = {"name": lines[0][:90] if lines else "New use case", "summary": text[:500], "next_milestone": "Confirm sponsor and scope"}
    names = [c.name.lower() for c in db.query(UseCase).all()]
    draft["possible_duplicates"] = [n for n in names if draft.get("name", "").lower() in n or n in draft.get("name", "").lower()]
    return draft