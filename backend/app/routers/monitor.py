"""Live monitoring add-on (optional): /api/monitor/*. Every route is read-only except saving links.

While it is off (TRACKER_LIVE_MONITORING, or a Manager's switch in Settings, which wins), /api/monitor/status
answers {"enabled": false} and every other route answers 404, so the app behaves exactly as without this add-on.
"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import CurrentUser, contributor, manager
from app.database import get_db
from app.models import UseCase
from app.monitor import service as mon
from app.monitor.vendor.dataflow_map.portal.settings import SettingsError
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


# ---------------- Live cluster: Cluster Monitor's own pages (read-only) ----------------
def _args(request: Request) -> dict:
    return {k: v for k, v in request.query_params.items() if k in ("q", "status", "sort", "page", "size", "kind", "pipeline", "source", "service", "severity")}


@router.get("/overview")
def overview(m: mon.Monitor = Depends(_monitor)):
    return m.overview()


@router.get("/pipelines")
def pipelines(request: Request, m: mon.Monitor = Depends(_monitor)):
    return m.pipelines(_args(request))


@router.get("/pipeline")
def pipeline(id: str = Query(min_length=1, max_length=300), db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    v = m.pipeline_view(id, _cases(db))
    if v is None:
        raise HTTPException(404, "Pipeline not found. It may have been regrouped; open it again from the list.")
    return {**v, "link_kinds": mon.LINK_KINDS}


@router.get("/jobs")
def jobs(request: Request, m: mon.Monitor = Depends(_monitor)):
    return m.jobs(_args(request))


@router.get("/asset")
def asset(id: str = Query(min_length=1, max_length=300), m: mon.Monitor = Depends(_monitor)):
    a = m.asset(id)
    if a is None:
        raise HTTPException(404, "Asset not found")
    return a


@router.get("/events")
def events(request: Request, m: mon.Monitor = Depends(_monitor)):
    return m.events(_args(request))


# ---------------- Data sources (Managers change them; secrets never leave the server) ----------------
@router.get("/sources")
def sources(m: mon.Monitor = Depends(_monitor)):
    return m.sources_view()


class ConnectionIn(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    service: str = Field(max_length=20)
    name: str = Field(max_length=60)
    url: str = Field(max_length=500)
    auth: str = Field(default="basic", max_length=20)
    user: str | None = Field(default=None, max_length=120)
    secret: str | None = Field(default=None, max_length=8000)
    smm_url: str | None = Field(default=None, max_length=500)
    ca_file: str | None = Field(default=None, max_length=500)
    enabled: bool = True


class HubIn(BaseModel):
    base: str = Field(max_length=500)
    name: str | None = Field(default=None, max_length=60)
    topology: str | None = Field(default=None, max_length=60)
    services: list[str] = Field(max_length=10)
    auth: str = Field(default="basic", max_length=20)
    user: str | None = Field(default=None, max_length=120)
    secret: str | None = Field(default=None, max_length=8000)
    ca_file: str | None = Field(default=None, max_length=500)
    smm: bool = True


class DemoIn(BaseModel):
    action: Literal["load", "remove"]
    size: Literal["small", "medium", "telecom"] = "small"


def _settings_call(fn, *args) -> Any:
    try:
        return fn(*args)
    except (SettingsError, ValueError) as e:
        raise HTTPException(400, str(e)) from e


def _audit(db: Session, user: CurrentUser, what: str, after: Any) -> None:
    log_change(db, user.username, what, [{"path": "monitor/sources", "before": None, "after": after}])
    db.commit()


@router.put("/sources")
def save_source(body: ConnectionIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    saved = _settings_call(m.save_connection, body.model_dump(exclude_none=True))
    _audit(db, user, f"Saved live monitoring connection {saved['collector']}", saved)
    return {"saved": saved, **m.sources_view()}


@router.post("/sources/hub")
def add_hub(body: HubIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    saved = _settings_call(m.add_hub, body.model_dump())
    _audit(db, user, f"Added Data Hub {saved[0]['name'] if saved else ''} to live monitoring", saved)
    return {"saved": saved, **m.sources_view()}


@router.delete("/sources/{sid}")
def delete_source(sid: str, user: CurrentUser = Depends(manager), db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    _settings_call(m.delete_connection, sid)
    _audit(db, user, "Deleted a live monitoring connection", {"id": sid})
    return m.sources_view()


@router.post("/sources/test")
def test_source(body: ConnectionIn, _: CurrentUser = Depends(manager), m: mon.Monitor = Depends(_monitor)):
    return _settings_call(m.test_connection, body.model_dump(exclude_none=True))


@router.post("/demo")
def demo(body: DemoIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db), m: mon.Monitor = Depends(_monitor)):
    out = m.demo_action(body.action, body.size)
    _audit(db, user, f"{'Loaded' if body.action == 'load' else 'Removed'} Cluster Monitor demo data", out)
    return {**out, **m.sources_view()}
