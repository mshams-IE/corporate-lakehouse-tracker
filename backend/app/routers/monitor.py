"""Live monitoring add-on (optional): /api/monitor/*. Every route is read-only except saving links.

While it is off (TRACKER_LIVE_MONITORING, or a Manager's switch in Settings, which wins), /api/monitor/status
answers {"enabled": false} and every other route answers 404, so the app behaves exactly as without this add-on.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import CurrentUser, contributor, manager
from app.database import get_db
from app.models import UseCase
from app.monitor import service as mon
from app.services.audit import log_change

router = APIRouter(prefix="/monitor")


def _monitor() -> mon.Monitor:
    m = mon.get_monitor()
    if m is None:
        raise HTTPException(404, "Live monitoring is not switched on.")
    return m


def _cases(db: Session) -> list[dict]:
    return [{"id": c.id, "name": c.name, "stage": c.stage, "state": c.state} for c in db.query(UseCase).order_by(UseCase.name)]


@router.get("/status")
def status():
    m = mon.get_monitor()
    return {**mon.switch_info(), "enabled": m is not None, "mode": m.mode() if m else None}


class SwitchIn(BaseModel):
    enabled: bool


@router.put("/switch")
def set_switch(body: SwitchIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    before = mon.enabled()
    info = mon.set_switch(body.enabled)
    log_change(db, user.username, f"Switched live monitoring {'on' if body.enabled else 'off'}", [{"path": "monitor/enabled", "before": before, "after": body.enabled}])
    db.commit()
    m = mon.get_monitor()
    return {**info, "mode": m.mode() if m else None}


@router.get("/summary")
def summary(db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    return m.summary(_cases(db))


@router.get("/use-cases/{case_id}")
def case_view(case_id: str, db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    uc = db.get(UseCase, case_id)
    if not uc:
        raise HTTPException(404, "Use case not found")
    return {**m.case_view(uc.id, uc.name), "link_kinds": mon.LINK_KINDS}


@router.get("/search")
def search(q: str = Query("", max_length=100), m: mon.Monitor = Depends(_monitor)):
    return {"items": m.search(q) if q.strip() else []}


class LinkIn(BaseModel):
    kind: str = Field(max_length=40)
    pattern: str = Field(min_length=1, max_length=200)


class LinksIn(BaseModel):
    links: list[LinkIn] = Field(max_length=mon.MAX_LINKS)


@router.put("/use-cases/{case_id}/links")
def save_links(case_id: str, body: LinksIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    uc = db.get(UseCase, case_id)
    if not uc:
        raise HTTPException(404, "Use case not found")
    bad = [link.kind for link in body.links if link.kind not in mon.LINK_KINDS]
    if bad:
        raise HTTPException(422, f"Unknown link kind: {', '.join(bad)}")
    before, _ = m.links_for(uc.id, uc.name)
    after = m.save_links(uc.id, [link.model_dump() for link in body.links])
    log_change(db, user.username, f"Updated live pipeline links of {uc.name}", [{"path": f"monitor/links/{uc.id}", "before": before, "after": after}])
    db.commit()
    return m.case_view(uc.id, uc.name)
