from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import CurrentUser, manager
from app.database import get_db
from app.models import ReportTemplate, new_id
from app.services.audit import log_change
from app.services.template_fill import MAX_TEMPLATE_BYTES, MEDIA, TemplateError, validate_upload

router = APIRouter()
MAX_TEMPLATES = 50


def template_dict(t: ReportTemplate) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "kind": t.kind,
        "filename": t.filename,
        "size": t.size,
        "slot_count": t.slot_count,
        "uploaded_by": t.uploaded_by,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


@router.get("/report-templates")
def list_templates(db: Session = Depends(get_db)):
    return [template_dict(t) for t in db.query(ReportTemplate).order_by(ReportTemplate.name)]


@router.post("/report-templates")
async def upload_template(
    file: UploadFile = File(...),
    name: str = Form(""),
    description: str = Form(""),
    user: CurrentUser = Depends(manager),
    db: Session = Depends(get_db),
):
    raw = await file.read(MAX_TEMPLATE_BYTES + 1)
    try:
        kind, info = validate_upload(file.filename or "", raw)
    except TemplateError as exc:
        raise HTTPException(400, str(exc)) from exc
    if db.query(ReportTemplate).count() >= MAX_TEMPLATES:
        raise HTTPException(400, f"The library is full ({MAX_TEMPLATES} templates). Delete one first.")
    label = (name.strip() or (file.filename or "Template").rsplit(".", 1)[0])[:128]
    if db.query(ReportTemplate).filter(ReportTemplate.name == label).first():
        raise HTTPException(409, f"A template named '{label}' already exists.")
    t = ReportTemplate(
        id=new_id(),
        name=label,
        description=description.strip()[:400],
        kind=kind,
        filename=(file.filename or label)[:256],
        content=raw,
        size=len(raw),
        slot_count=info["slot_count"],
        uploaded_by=user.username,
    )
    db.add(t)
    log_change(db, user.username, f"Uploaded report template '{label}'", [{"path": f"report_templates/{t.id}", "before": None, "after": f"{kind}, {len(raw)} bytes"}])
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, f"A template named '{label}' already exists.") from exc
    return template_dict(t)


@router.get("/report-templates/{template_id}/download")
def download_template(template_id: str, db: Session = Depends(get_db)):
    t = db.get(ReportTemplate, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in t.filename)
    return Response(t.content, media_type=MEDIA[t.kind], headers={"Content-Disposition": f'attachment; filename="{safe}"'})


@router.delete("/report-templates/{template_id}")
def delete_template(template_id: str, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    t = db.get(ReportTemplate, template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    log_change(db, user.username, f"Deleted report template '{t.name}'", [{"path": f"report_templates/{t.id}", "before": t.name, "after": None}])
    db.delete(t)
    db.commit()
    return {"ok": True}
