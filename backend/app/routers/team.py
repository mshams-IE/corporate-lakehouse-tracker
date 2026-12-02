from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.inference import InferenceError
from app.auth import CurrentUser, any_role, contributor, manager
from app.database import get_db
from app.models import AdvisoryCache, DataProduct, EffortEntry, Resource, UseCase, WorkspaceMeta, new_id
from app.services import advisory, records, replan
from app.services.audit import log_change
from app.services.change_sets import ChangeSetError, apply_ops
from app.services.metrics import effort_totals
from app.services.views import effort_dict, iso

router = APIRouter()


def _bad(exc: Exception):
    if isinstance(exc, records.ConflictError):
        raise HTTPException(409, str(exc))
    raise HTTPException(400, str(exc))


@router.get("/team")
def team(past: int = 4, future: int = 10, db: Session = Depends(get_db)):
    this_week = records.monday(date.today())
    weeks = [this_week + timedelta(weeks=i) for i in range(-min(past, 26), min(future, 52) + 1)]
    first, last = weeks[0], weeks[-1]
    resources = db.query(Resource).order_by(Resource.name).all()
    names = {c.id: c.name for c in db.query(UseCase).all()}
    entries = db.query(EffortEntry).all()
    load: dict[tuple[str, date, str], float] = defaultdict(float)
    for e in entries:
        if first <= e.week <= last and not e.opening:
            load[(e.resource_id, e.week, e.kind)] += e.days
    cells = [
        {"resource_id": r.id, "week": w.isoformat(), "planned": load.get((r.id, w, "Planned"), 0), "actual": load.get((r.id, w, "Actual"), 0)}
        for r in resources
        for w in weeks
    ]
    per_case: dict[str, dict[str, float]] = defaultdict(lambda: {"actual": 0.0, "planned": 0.0})
    for e in entries:
        per_case[e.use_case_id or ""]["actual" if e.kind == "Actual" else "planned"] += e.days
    burn_weeks = sorted({e.week for e in entries})
    series, actual, planned = [], 0.0, 0.0
    by_week: dict[date, dict[str, float]] = defaultdict(lambda: {"Actual": 0.0, "Planned": 0.0})
    for e in entries:
        by_week[e.week][e.kind] += e.days
    for w in burn_weeks:
        actual += by_week[w]["Actual"]
        planned += by_week[w]["Planned"]
        series.append({"week": w.isoformat(), "actual": actual, "committed": actual + planned})
    return {
        "this_week": this_week.isoformat(),
        "weeks": [w.isoformat() for w in weeks],
        "resources": [{"id": r.id, "name": r.name, "team": r.team, "role_label": r.role_label, "capacity_per_week": r.capacity_per_week, "version": r.version} for r in resources],
        "cells": cells,
        "entries": [{**effort_dict(e), "use_case_name": names.get(e.use_case_id or "", "General")} for e in entries if e.week >= first and e.week <= last and not e.opening],
        "per_case": [{"use_case_id": k, "name": names.get(k, "General"), **v} for k, v in per_case.items()],
        "burn": series,
        "totals": effort_totals(db),
    }


class ResourceIn(BaseModel):
    fields: dict[str, Any]
    version: int | None = None


@router.post("/resources")
def add_resource(body: ResourceIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    try:
        res, changes = records.create_resource(db, body.fields)
        log_change(db, user.username, f"Added team member {res.name}", changes)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return {"id": res.id}


@router.patch("/resources/{resource_id}")
def patch_resource(resource_id: str, body: ResourceIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    res = db.get(Resource, resource_id)
    if not res:
        raise HTTPException(404, "Team member not found")
    try:
        changes = records.update_record(db, "resource", res, body.fields, expected_version=body.version)
        if changes:
            log_change(db, user.username, f"Updated team member {res.name}", changes)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return {"ok": True}


@router.delete("/resources/{resource_id}")
def delete_resource(resource_id: str, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    res = db.get(Resource, resource_id)
    if not res:
        raise HTTPException(404, "Team member not found")
    in_use = db.query(EffortEntry.id).filter(EffortEntry.resource_id == resource_id).first() or db.query(UseCase.id).filter(UseCase.owner_id == resource_id).first()
    if in_use:
        raise HTTPException(409, f"{res.name} still owns work or has effort entries. Reassign them first.")
    log_change(db, user.username, f"Removed team member {res.name}", [{"path": f"resources/{res.id}", "before": res.name, "after": None}])
    db.delete(res)
    db.commit()
    return {"ok": True}


class ReplanIn(BaseModel):
    entry_id: str
    week: date


@router.post("/team/replan")
def replan_preview(body: ReplanIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    try:
        return replan.plan_for(db, body.entry_id, body.week.isoformat())
    except (ValueError, StopIteration) as exc:
        raise HTTPException(400, str(exc))


@router.post("/team/replan/apply")
def replan_apply(body: ReplanIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    try:
        plan = replan.plan_for(db, body.entry_id, body.week.isoformat())
        ops = replan.plan_to_ops(db, plan)
        changes = apply_ops(db, user, ops, f"Replanned {len(ops)} allocation(s)")
    except (ValueError, ChangeSetError) as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "moved": len(ops), "changes": changes}


# ------------------------------------------------------------------ advisory and products


@router.get("/advisory/{kind}")
def advisory_cached(kind: str, db: Session = Depends(get_db)):
    if kind not in advisory.KINDS:
        raise HTTPException(404, "Unknown analysis type")
    return advisory.cached(db, kind)


@router.post("/advisory/{kind}/run")
async def advisory_run(kind: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    if kind not in advisory.KINDS:
        raise HTTPException(404, "Unknown analysis type")
    return await advisory.run_advisory(db, kind)


class ProductIn(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    evidence: str = ""
    action: str = ""
    grain: str = ""
    sources: str = ""
    contract: str = ""
    use_case_ids: list[str] = Field(default_factory=list)


def _product_dict(p: DataProduct) -> dict:
    return {"id": p.id, "title": p.title, "evidence": p.evidence, "action": p.action, "grain": p.grain, "sources": p.sources, "contract": p.contract, "use_case_ids": p.use_case_ids, "shortlisted": p.shortlisted}


@router.get("/products")
def products(db: Session = Depends(get_db)):
    cache = db.get(AdvisoryCache, "products")
    return {"proposed": cache.rows if cache else [], "shortlisted": [_product_dict(p) for p in db.query(DataProduct).filter(DataProduct.shortlisted.is_(True))]}


@router.post("/products/shortlist")
def shortlist(body: ProductIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    valid = {c.id for c in db.query(UseCase.id)}
    ids = [i for i in body.use_case_ids if i in valid]
    p = DataProduct(id=new_id(), shortlisted=True, **body.model_dump(exclude={"use_case_ids"}), use_case_ids=ids)
    db.add(p)
    log_change(db, user.username, f"Shortlisted data product {p.title}", [{"path": f"data_products/{p.id}", "before": None, "after": p.title}], use_case_ids=ids)
    db.commit()
    return _product_dict(p)


@router.delete("/products/{product_id}")
def remove_product(product_id: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    p = db.get(DataProduct, product_id)
    if not p:
        raise HTTPException(404, "Product not found")
    log_change(db, user.username, f"Removed data product {p.title}", [{"path": f"data_products/{p.id}", "before": p.title, "after": None}])
    db.delete(p)
    db.commit()
    return {"ok": True}
