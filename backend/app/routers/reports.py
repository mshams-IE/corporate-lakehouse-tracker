import html as html_lib
import io
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from openpyxl import load_workbook
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai import tasks
from app.ai.inference import InferenceError, complete, connection_info
from app.auth import CurrentUser, contributor, get_current_user, manager
from app.config import get_settings
from app.database import get_db
from app.models import Report, Role, UseCase
from app.reports.pptx_export import build_deck
from app.services.audit import log_change
from app.services.excel_io import _style_header, export_xlsx
from app.services.metrics import record_snapshot, steerco_delta
from app.services.records import ConflictError
from app.services.reports_builder import (
    collect_facts,
    create_report,
    digest_context,
    digest_html,
    local_structure,
    parse_body,
    references,
)

router = APIRouter()
STATUSES = ("Draft", "Reviewed", "SteerCo")


def report_dict(r: Report, full: bool = True) -> dict:
    out = {
        "id": r.id,
        "name": r.name,
        "kind": r.kind,
        "scope": r.scope,
        "use_case_id": r.use_case_id,
        "start": r.start.isoformat(),
        "end": r.end.isoformat(),
        "status": r.status,
        "version": r.version,
        "created_at": r.created_at.isoformat(),
    }
    if full:
        out.update(body=r.body, refs=r.refs, data=r.data)
    return out


@router.get("/reports")
def list_reports(db: Session = Depends(get_db)):
    return [report_dict(r, full=False) for r in db.query(Report).order_by(Report.end.desc(), Report.created_at.desc())]


@router.get("/reports/delta")
def delta(db: Session = Depends(get_db)):
    return steerco_delta(db)


@router.get("/reports/{report_id}")
def get_report(report_id: str, db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found")
    return report_dict(r)


class DraftIn(BaseModel):
    kind: str = Field(default="weekly", pattern="^(weekly|steerco)$")
    start: date | None = None
    end: date | None = None
    use_ai: bool = True
    use_case_id: str | None = None


@router.post("/reports/draft")
async def draft(body: DraftIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    end = body.end or date.today()
    start = body.start or end - timedelta(days=7 if body.kind == "weekly" else 28)
    if start > end:
        raise HTTPException(400, "The start date is after the end date")
    subject = None
    if body.use_case_id:
        uc = db.get(UseCase, body.use_case_id)
        if not uc:
            raise HTTPException(404, "Use case not found")
        subject = uc.name
    facts = collect_facts(db, start, end, body.kind, body.use_case_id)
    label = "SteerCo pack" if body.kind == "steerco" else "Weekly status"
    headline = f"{label}: {subject + ', ' if subject else ''}{start.isoformat()} to {end.isoformat()}"
    structure = local_structure(facts, headline)
    mode, note = "Workspace records", ""
    if body.use_ai and connection_info()["configured"]:
        try:
            out = await tasks.write_report(body.kind, facts, f"{start.isoformat()} to {end.isoformat()}", subject)
            structure = {"headline": out.headline or headline, "sections": [{"title": s.title, "lines": [{"text": l.text, "source": l.source} for l in s.lines]} for s in out.sections]}
            mode = "Connected model"
        except InferenceError as exc:
            note = f"Model unavailable ({exc}). Drafted from workspace records instead."
    report = create_report(db, start, end, body.kind, structure, use_case_id=body.use_case_id)
    log_change(db, user.username, f"Drafted {label.lower()} '{report.name}'", [], use_case_ids=[])
    db.commit()
    return {**report_dict(report), "mode": mode, "note": note}


class UpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=256)
    body: str | None = None
    status: str | None = None
    expected_version: int | None = None


@router.put("/reports/{report_id}")
def update_report(report_id: str, body: UpdateIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found")
    if body.expected_version is not None and body.expected_version != r.version:
        raise HTTPException(409, "This report changed since you opened it. Reload and try again.")
    changes = []
    if body.name is not None and body.name != r.name:
        changes.append({"path": f"reports/{r.id}/name", "before": r.name, "after": body.name})
        r.name = body.name.strip() or r.name
    if body.body is not None and body.body != r.body:
        changes.append({"path": f"reports/{r.id}/body", "before": "text", "after": "edited"})
        r.body = body.body
        r.refs = references(body.body)
    if body.status is not None and body.status != r.status:
        if body.status not in STATUSES:
            raise HTTPException(400, f"Status must be one of {', '.join(STATUSES)}")
        if body.status == "SteerCo" and user.role != Role.Manager.value:
            raise HTTPException(403, "Only a Manager can mark a report as the SteerCo baseline")
        changes.append({"path": f"reports/{r.id}/status", "before": r.status, "after": body.status})
        r.status = body.status
        if body.status == "SteerCo":
            record_snapshot(db, date.today())
    if changes:
        r.version += 1
        log_change(db, user.username, f"Updated report {r.name}", changes)
    db.commit()
    return report_dict(r)


@router.delete("/reports/{report_id}")
def delete_report(report_id: str, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found")
    log_change(db, user.username, f"Deleted report {r.name}", [])
    db.delete(r)
    db.commit()
    return {"ok": True}


def _report_html(r: Report) -> str:
    parts = ["<!doctype html><html><head><meta charset='utf-8'><title>", html_lib.escape(r.name), "</title></head><body style='font-family:Segoe UI,Arial,sans-serif;max-width:760px;margin:24px auto;color:#102f38'>"]
    structure = parse_body(r.body)
    parts.append(f"<h1>{html_lib.escape(structure['headline'] or r.name)}</h1>")
    for section in structure["sections"]:
        parts.append(f"<h2>{html_lib.escape(section['title'])}</h2><ul>")
        parts += [f"<li>{html_lib.escape(l['text'])}</li>" for l in section["lines"]]
        parts.append("</ul>")
    parts.append("</body></html>")
    return "".join(parts)


def _report_xlsx(db: Session, r: Report) -> bytes:
    wb = load_workbook(io.BytesIO(export_xlsx(db)))
    ws = wb.create_sheet("Report", 0)
    ws.append(["Section", "Statement"])
    for section in parse_body(r.body)["sections"]:
        for line in section["lines"]:
            ws.append([section["title"], line["text"]])
    _style_header(ws, [28, 120])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@router.get("/reports/{report_id}/export/{fmt}")
def export_report(report_id: str, fmt: str, db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found")
    slug = "".join(ch if ch.isalnum() else "-" for ch in r.name).strip("-").lower()[:60] or "report"
    if fmt == "pptx":
        data = build_deck(r.name, f"{r.start.isoformat()} to {r.end.isoformat()}", parse_body(r.body), digest_context(db))
        media = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif fmt == "xlsx":
        data = _report_xlsx(db, r)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "html":
        data = _report_html(r).encode()
        media = "text/html; charset=utf-8"
    else:
        raise HTTPException(404, "Unknown export format")
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{slug}.{fmt}"'})


@router.get("/digest")
def digest_preview(db: Session = Depends(get_db)):
    return Response(digest_html(db), media_type="text/html; charset=utf-8")


@router.get("/digest/info")
def digest_info():
    out = get_settings().tracker_data_dir / "reports" / "outbox" / "latest"
    files = []
    if out.exists():
        from datetime import datetime, timezone

        files = [{"name": f.name, "size": f.stat().st_size, "modified": datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat()} for f in sorted(out.iterdir()) if f.is_file()]
    return {"path": "data/reports/outbox/latest/", "files": files}


@router.post("/use-cases/{case_id}/stakeholder-update")
async def stakeholder_update(case_id: str, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Draft a short stakeholder message for one use case. Nothing is sent."""
    uc = db.get(UseCase, case_id)
    if not uc:
        raise HTTPException(404, "Use case not found")
    done = [i.title for i in uc.checklist_items if i.status == "Done"]
    open_items = [i.title for i in uc.checklist_items if i.status == "Open" and i.stage == uc.stage]
    facts = {"use_case": uc.name, "stage": uc.stage, "health": uc.health, "next": uc.next_milestone, "target": uc.target_date.isoformat() if uc.target_date else None, "completed_steps": done[-5:], "open_steps_this_stage": open_items[:5]}
    local = f"{uc.name} is in {uc.stage} and {uc.health.lower()}." + (f" Next: {uc.next_milestone.rstrip('.')}." if uc.next_milestone else "") + (f" Target: {uc.target_date.isoformat()}." if uc.target_date else "") + (f" Still open this stage: {', '.join(open_items[:3])}." if open_items else "")
    if connection_info()["configured"]:
        try:
            import json

            text = await complete([{"role": "system", "content": "Write a concise, factual stakeholder update (4 sentences at most) from these facts only. Do not invent dates or commitments."}, {"role": "user", "content": json.dumps(facts)}], max_tokens=300, temperature=0.3)
            return {"message": text.strip() or local, "mode": "Connected model"}
        except InferenceError:
            pass
    return {"message": local, "mode": "Workspace records"}
