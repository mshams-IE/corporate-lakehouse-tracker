import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import legacy_import
from app.ai import tasks
from app.ai.inference import InferenceError, connection_info
from app.auth import CurrentUser, any_role, manager
from app.database import get_db
from app.services import excel_io
from app.services.audit import log_change
from app.services.change_sets import ChangeSetError, apply_ops
from app.services.lifecycle import stage_names

router = APIRouter()
MAX_UPLOAD = 20 * 1024 * 1024


async def _read(file: UploadFile) -> bytes:
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(400, "Files can be at most 20 MB")
    return raw


# ------------------------------------------------------------------ legacy workspace file


def _payload(raw: bytes) -> dict:
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(400, "This is not a valid JSON file")
    if not isinstance(data, dict):
        raise HTTPException(400, "This does not look like a tracker workspace")
    return data


@router.post("/import/legacy/preview")
async def legacy_preview(file: UploadFile = File(...), user: CurrentUser = Depends(manager)):
    try:
        return legacy_import.preview_workspace(_payload(await _read(file)))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/import/legacy")
async def legacy_commit(file: UploadFile = File(...), member_map: str = Form("{}"), user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    try:
        mapping = json.loads(member_map)
        if not isinstance(mapping, dict):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(400, "member_map must be a JSON object of email to username")
    try:
        result = legacy_import.import_workspace(db, _payload(await _read(file)), {str(k): str(v) for k, v in mapping.items()})
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    log_change(db, user.username, f"Imported workspace file ({result['imported']} use cases)", [])
    db.commit()
    return result


# ------------------------------------------------------------------ Excel / CSV wizard


@router.post("/import/excel/upload")
async def excel_upload(file: UploadFile = File(...), user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    """Step 1: parse the file and propose a column mapping and value normalization."""
    try:
        headers, rows = excel_io.parse_upload(file.filename or "", await _read(file))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not rows:
        raise HTTPException(400, "The file has no data rows")
    mapping = excel_io.deterministic_map(headers, db)
    value_maps: dict[str, dict[str, str]] = {}
    mode, note = "Header matching", ""
    fields = excel_io.target_fields(db)
    if connection_info()["configured"]:
        try:
            guess = {h: "stage" for h in headers if h.lower() in ("stage", "status", "phase")} | {h: "priority" for h in headers if h.lower() == "priority"} | {h: "health" for h in headers if h.lower() in ("health", "rag")}
            distinct = excel_io.distinct_values(rows, guess | mapping)
            mapping, value_maps = await tasks.map_columns(headers, rows[:5], fields, distinct, stage_names(db))
            mode = "Connected model"
        except InferenceError as exc:
            note = f"Model unavailable ({exc}). Matched columns by header name."
    return {
        "headers": headers,
        "row_count": len(rows),
        "rows": rows,
        "sample": rows[:5],
        "mapping": mapping,
        "value_maps": value_maps,
        "distinct": excel_io.distinct_values(rows, mapping),
        "targets": fields,
        "stages": [*stage_names(db), "On hold", "Rejected"],
        "mode": mode,
        "note": note,
    }


class PlanIn(BaseModel):
    mapping: dict[str, str]
    value_maps: dict[str, dict[str, str]] = Field(default_factory=dict)
    rows: list[dict[str, Any]] = Field(max_length=excel_io.MAX_ROWS)


def _plan(db: Session, body: PlanIn) -> dict:
    fields = excel_io.target_fields(db)
    bad = [f for f in body.mapping.values() if f and f not in fields and f != "id"]
    if bad:
        raise HTTPException(400, f"Unknown target fields: {', '.join(sorted(set(bad)))}")
    return excel_io.plan_import(db, {h: f for h, f in body.mapping.items() if f}, body.value_maps, body.rows)


@router.post("/import/excel/preview")
def excel_preview(body: PlanIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    return _plan(db, body)


@router.post("/import/excel/commit")
def excel_commit(body: PlanIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    """The plan is recomputed from the submitted rows; invalid rows are skipped only if the user opted in."""
    plan = _plan(db, body)
    ops = excel_io.plan_to_ops(db, plan)
    if not ops:
        return {"ok": True, "applied": 0, "summary": plan["summary"]}
    try:
        changes = apply_ops(db, user, ops, f"Imported spreadsheet: {plan['summary']['create']} created, {plan['summary']['update']} updated")
    except (ChangeSetError, ValueError, PermissionError) as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "applied": len(ops), "changes": len(changes), "summary": plan["summary"]}


# ------------------------------------------------------------------ export


class ExportIn(BaseModel):
    ids: list[str] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)


@router.post("/export/excel")
def export_excel(body: ExportIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    data = excel_io.export_xlsx(db, body.ids or None, body.columns or None)
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="portfolio.xlsx"'})
