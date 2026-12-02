from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai import tasks
from app.ai.inference import InferenceError, connection_info
from app.auth import CurrentUser, any_role, contributor
from app.database import get_db
from app.models import AdvisoryCache, AlertSnooze, AuditLog, Resource, UseCase, WorkspaceMeta
from app.services.alerts import compute_alerts
from app.services.audit import log_change
from app.services.lifecycle import aware, now_utc
from app.services.metrics import brief_facts, kpi_trends, local_executive_brief, today_kpis, upcoming

router = APIRouter()
BRIEF_KIND = "brief"


def _cached_brief(db: Session) -> dict | None:
    row = db.get(AdvisoryCache, BRIEF_KIND)
    ws = db.query(WorkspaceMeta).first()
    if not row or not row.rows:
        return None
    brief = dict(row.rows[0])
    brief["at"] = row.at.isoformat() if row.at else None
    brief["stale"] = bool(ws and row.source_version != ws.version) or (row.at is not None and now_utc() - aware(row.at) > timedelta(hours=24))
    brief["model"] = row.model
    return brief


@router.get("/today")
def today(db: Session = Depends(get_db)):
    """Read-only: computes everything on the fly and never writes."""
    brief = _cached_brief(db)
    local = local_executive_brief(db)
    return {
        "today": date.today().isoformat(),
        "kpis": today_kpis(db),
        "trends": kpi_trends(db),
        "alerts": compute_alerts(db),
        "upcoming": upcoming(db, date.today(), 14),
        "brief": brief,
        "local_brief": local,
        "ai": connection_info(),
    }


@router.post("/today/brief")
async def generate_brief(user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    if not connection_info()["configured"]:
        raise InferenceError("Set CAII_BASE_URL and CAII_MODEL to generate an AI brief.", 400)
    facts = brief_facts(db)
    brief = await tasks.write_brief(facts, today_kpis(db))
    ws = db.query(WorkspaceMeta).first()
    row = db.get(AdvisoryCache, BRIEF_KIND) or AdvisoryCache(kind=BRIEF_KIND)
    row.rows = [brief]
    row.model = connection_info()["model"]
    row.at = now_utc()
    row.source_version = ws.version if ws else 0
    db.add(row)
    db.commit()
    return _cached_brief(db)


class SnoozeIn(BaseModel):
    key: str = Field(min_length=1, max_length=256)
    days: int = Field(default=3, ge=1, le=90)
    dismiss: bool = False


@router.post("/alerts/snooze")
def snooze(body: SnoozeIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    row = db.query(AlertSnooze).filter(AlertSnooze.alert_key == body.key).first() or AlertSnooze(alert_key=body.key)
    row.until = now_utc() + timedelta(days=body.days)
    row.dismissed = body.dismiss
    db.add(row)
    log_change(db, user.username, f"{'Dismissed' if body.dismiss else 'Snoozed'} alert", [{"path": f"alerts/{body.key}", "before": None, "after": "dismissed" if body.dismiss else f"{body.days} days"}])
    db.commit()
    return {"ok": True}


class NudgeIn(BaseModel):
    owner_id: str | None = None


@router.post("/today/nudge")
async def nudge(body: NudgeIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    """Draft a reminder message for an owner's overdue work. Nothing is sent."""
    owner = db.get(Resource, body.owner_id) if body.owner_id else None
    alerts = [a for a in compute_alerts(db) if a["rule"] == "overdue_actions" and (a.get("owner_id") == body.owner_id)]
    if not alerts:
        raise HTTPException(404, "No overdue actions for this person")
    items = [a["detail"] for a in alerts if a["detail"]] or [alerts[0]["title"]]
    name = owner.name.split()[0] if owner else "there"
    local = f"Hi {name}, a quick reminder that these items are overdue: {'; '.join(items)}. Could you update their status or give a new date today?"
    if connection_info()["configured"]:
        try:
            return {"message": (await tasks.draft_nudge(name, items)).strip() or local, "mode": "Connected model"}
        except InferenceError:
            pass
    return {"message": local, "mode": "Template"}


@router.get("/audit")
def audit(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.query(AuditLog).order_by(AuditLog.at.desc()).limit(min(limit, 200)).all()
    return [{"id": r.id, "at": r.at.isoformat(), "who": r.who, "what": r.what, "reason": r.reason, "use_case_ids": r.use_case_ids} for r in rows]
