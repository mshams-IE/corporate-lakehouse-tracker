from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import CurrentUser, any_role, contributor, manager
from app.database import get_db
from app.models import UseCase, WorkspaceMeta
from app.reports.pptx_export import build_architecture_deck
from app.services import architecture as arch_svc
from app.services.records import ConflictError

router = APIRouter()


def _case(db: Session, case_id: str) -> UseCase:
    uc = db.get(UseCase, case_id)
    if not uc:
        raise HTTPException(404, "Use case not found")
    return uc


@router.get("/architecture/{case_id}")
def get_architecture(case_id: str, db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    return {**arch_svc.get(db, uc), "version": uc.version}


class SaveIn(BaseModel):
    architecture: dict[str, Any]
    version: int | None = None


@router.put("/architecture/{case_id}")
def save_architecture(case_id: str, body: SaveIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    try:
        arch = arch_svc.save(db, uc, body.architecture, user.username, body.version)
    except ConflictError as exc:
        raise HTTPException(409, str(exc))
    return {"architecture": arch, "version": uc.version}


@router.post("/architecture/{case_id}/generate")
async def generate_architecture(case_id: str, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    """Proposes components from the reference blueprint; the editor saves them."""
    return await arch_svc.generate(db, _case(db, case_id))


class ApproveIn(BaseModel):
    note: str = Field(default="", max_length=400)


@router.post("/architecture/{case_id}/approve")
def approve_architecture(case_id: str, body: ApproveIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    try:
        arch = arch_svc.approve(db, uc, user.username, body.note)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"architecture": arch, "version": uc.version}


@router.get("/architecture/{case_id}/revisions/{rev}")
def get_revision(case_id: str, rev: int, db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    found = next((r for r in (uc.architecture_revisions or []) if r.get("rev") == rev), None)
    if not found:
        raise HTTPException(404, "Revision not found")
    return found


@router.get("/architecture/{case_id}/export/{fmt}")
def export_architecture(case_id: str, fmt: str, db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    ws = db.query(WorkspaceMeta).first()
    blueprint = ws.blueprint if ws else {}
    arch = uc.architecture or arch_svc.empty(uc)
    slug = "".join(ch if ch.isalnum() else "-" for ch in uc.name).strip("-").lower()[:50] or "architecture"
    if fmt == "svg":
        return Response(arch_svc.to_svg(arch, blueprint.get("groups", [])), media_type="image/svg+xml", headers={"Content-Disposition": f'attachment; filename="{slug}.svg"'})
    if fmt == "drawio":
        return Response(arch_svc.to_drawio(arch, blueprint.get("groups", [])), media_type="application/xml", headers={"Content-Disposition": f'attachment; filename="{slug}.drawio"'})
    if fmt == "pptx":
        data = build_architecture_deck({**arch, "name": arch.get("name") or uc.name, "blueprint": blueprint})
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation", headers={"Content-Disposition": f'attachment; filename="{slug}.pptx"'})
    raise HTTPException(404, "Unknown export format")
