import json
import math
import re
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai import tasks
from app.ai.inference import InferenceError, connection_info, embed
from app.auth import CurrentUser, any_role, contributor
from app.database import get_db
from app.models import MeetingReview, UseCase, UseCaseState, new_id
from app.services import copilot as co
from app.services.audit import log_change
from app.services.change_sets import ChangeSetError, apply_ops, preview_ops
from app.services.extract_text import UnsupportedFile, extract_text
from app.services.lifecycle import stage_names
from app.services.rule_review import rule_review

router = APIRouter()


def _need_ai(feature: str) -> None:
    if not connection_info()["configured"]:
        raise InferenceError(f"Set CAII_BASE_URL and CAII_MODEL to use {feature}.", 400)


# ------------------------------------------------------------------ chat


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    history: list[dict[str, Any]] = Field(default_factory=list, max_length=20)


@router.post("/chat")
async def chat(body: ChatIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    _need_ai("chat")
    answer = await tasks.chat_once(body.question, body.history, co.context_snapshot(db, body.question))
    return {"answer": answer}


@router.post("/chat/stream")
async def chat_stream(body: ChatIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    _need_ai("chat")
    context = co.context_snapshot(db, body.question)
    stream = tasks.chat_stream(body.question, body.history, context)
    # Pull the first part before responding so configuration errors still return a JSON error.
    first = await anext(stream, None)

    def line(kind: str, text: str) -> str:
        return json.dumps({"r" if kind == "reasoning" else "a": text}, ensure_ascii=False) + "\n"

    async def body_iter():
        if first:
            yield line(*first)
        try:
            async for kind, text in stream:
                yield line(kind, text)
        except InferenceError as exc:
            yield json.dumps({"e": f"The model stopped responding: {exc}"}) + "\n"

    return StreamingResponse(body_iter(), media_type="application/x-ndjson; charset=utf-8", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ act (typed change sets)


class ActIn(BaseModel):
    request: str = Field(min_length=3, max_length=2000)


def _local_act(db: Session, text: str) -> dict:
    """Minimal no-AI fallback: 'move <use case> to <stage>' and 'set <use case> priority to <High|Medium|Low>'."""
    lowered = text.lower()
    cases = [c for c in db.query(UseCase).all() if c.name.lower() in lowered]
    cases.sort(key=lambda c: -len(c.name))
    stages = stage_names(db)
    ops: list[dict] = []
    summary = ""
    if cases:
        uc = cases[0]
        stage = next((s for s in stages if re.search(rf"\b(to|into)\s+{re.escape(s.lower())}\b", lowered)), None)
        priority = re.search(r"priority\s+(?:to\s+)?(high|medium|low)", lowered)
        if stage and re.search(r"\b(move|advance|promote|push)\b", lowered):
            ops.append({"op": "set_stage", "id": uc.id, "stage": stage, "reason": "Requested in Copilot"})
            summary = f"Move {uc.name} to {stage}."
        elif priority:
            value = priority.group(1).capitalize()
            ops.append({"op": "update_use_case", "id": uc.id, "fields": {"priority": value}, "before": {"priority": uc.priority}, "expected_version": uc.version})
            summary = f"Set {uc.name} priority to {value}."
    clarification = "" if ops else "Without a connected model I can handle 'move <use case> to <stage>' and 'set <use case> priority to <High|Medium|Low>'. Try one of those, or configure CAII."
    return {"summary": summary, "ops": ops, "warnings": [], "clarification": clarification, "mode": "Local rules"}


@router.post("/copilot/act")
async def act(body: ActIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    """Turn a request into a reviewable change set. Nothing is saved until /change-sets/apply."""
    if connection_info()["configured"]:
        out = await tasks.plan_changes(body.request, co.context_snapshot(db, body.request))
        ops, warnings = co.build_ops(db, out)
        result = {"summary": out.summary, "ops": ops, "warnings": warnings, "clarification": out.clarification, "mode": "Connected model"}
    else:
        result = _local_act(db, body.request)
    result["preview"] = preview_ops(db, user, result["ops"]) if result["ops"] else {"ok": False, "errors": [], "changes": []}
    return result


class OpsIn(BaseModel):
    ops: list[dict[str, Any]] = Field(max_length=200)
    description: str = Field(default="Change set applied", max_length=300)


@router.post("/change-sets/preview")
def preview(body: OpsIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    return preview_ops(db, user, body.ops)


@router.post("/change-sets/apply")
def apply(body: OpsIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    try:
        changes = apply_ops(db, user, body.ops, body.description)
    except PermissionError as exc:
        raise HTTPException(403, str(exc))
    except ChangeSetError as exc:
        raise HTTPException(409 if "changed" in str(exc) else 400, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "changes": changes}


# ------------------------------------------------------------------ files


@router.post("/files/extract")
async def extract_file(file: UploadFile = File(...), user: CurrentUser = Depends(any_role)):
    raw = await file.read(5 * 1024 * 1024 + 1)
    try:
        text = extract_text(file.filename or "", raw)
    except UnsupportedFile as exc:
        raise HTTPException(400, str(exc))
    return {"name": file.filename, "text": text[:200_000], "truncated": len(text) > 200_000}


# ------------------------------------------------------------------ update from notes


class ExtractIn(BaseModel):
    title: str = Field(default="Update from notes", max_length=200)
    text: str = Field(min_length=3, max_length=200_000)
    use_ai: bool = True


def _review_dict(m: MeetingReview, with_text: bool = False) -> dict:
    items = m.items or []
    out = {
        "id": m.id,
        "name": m.name,
        "mode": m.mode,
        "at": m.at.isoformat(),
        "pending": sum(1 for i in items if i.get("decision") in ("Pending", "Clarify")),
        "total": len(items),
        "items": items,
    }
    if with_text:
        out["source_text"] = m.source_text
    return out


@router.post("/reviews")
async def create_review(body: ExtractIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    cases = [{"id": c.id, "name": c.name} for c in db.query(UseCase).filter(UseCase.state != UseCaseState.Rejected.value)]
    mode, note = "Local rules", ""
    raw_items: list[dict] = []
    if body.use_ai and connection_info()["configured"]:
        try:
            out = await tasks.extract_updates(body.text, co.context_snapshot(db)["use_cases"], {c["id"] for c in cases})
            raw_items = [i.model_dump() for i in out.items]
            mode = "Connected model"
        except InferenceError as exc:
            note = f"Model unavailable ({exc}). Used local rules instead."
    if mode == "Local rules":
        raw_items = rule_review(cases, body.text)
    proposals = co.proposals_from_items(db, raw_items)
    for proposal, raw in zip(proposals, raw_items):
        proposal["raw"] = raw
    review = MeetingReview(id=new_id(), name=body.title, source_text=body.text, mode=mode, items=proposals)
    db.add(review)
    log_change(db, user.username, f"Created review '{body.title}' with {len(proposals)} proposed updates", [])
    db.commit()
    return {**_review_dict(review), "note": note}


@router.get("/reviews")
def list_reviews(db: Session = Depends(get_db)):
    return [_review_dict(m) for m in db.query(MeetingReview).order_by(MeetingReview.at.desc()).limit(50)]


@router.get("/reviews/{review_id}")
def get_review(review_id: str, db: Session = Depends(get_db)):
    review = db.get(MeetingReview, review_id)
    if not review:
        raise HTTPException(404, "Review not found")
    return _review_dict(review, with_text=True)


class ApplyReviewIn(BaseModel):
    accept: list[str] = Field(default_factory=list)
    reject: list[str] = Field(default_factory=list)
    assign: dict[str, str] = Field(default_factory=dict)


@router.post("/reviews/{review_id}/apply")
def apply_review(review_id: str, body: ApplyReviewIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    review = db.get(MeetingReview, review_id)
    if not review:
        raise HTTPException(404, "Review not found")
    items = [dict(i) for i in (review.items or [])]
    for item in items:
        target = body.assign.get(item["id"])
        if target and item.get("decision") in ("Pending", "Clarify") and db.get(UseCase, target):
            raw = {**(item.get("raw") or {}), "use_case_id": target, "clarify": False}
            rebuilt = co.proposals_from_items(db, [raw])[0]
            item.update({k: v for k, v in rebuilt.items() if k not in ("id", "decision")}, raw=raw, decision="Pending")
    chosen = [i for i in items if i["id"] in body.accept and i.get("op") and i.get("decision") in ("Pending", "Clarify")]
    ops = [i["op"] for i in chosen]
    changes: list[dict] = []
    if ops:
        try:
            changes = apply_ops(db, user, ops, f"Applied {len(ops)} update(s) from review '{review.name}'", commit=False)
        except PermissionError as exc:
            raise HTTPException(403, str(exc))
        except ChangeSetError as exc:
            raise HTTPException(409 if "changed" in str(exc) else 400, str(exc))
    applied = {i["id"] for i in chosen}
    for item in items:
        if item["id"] in applied:
            item["decision"] = "Applied"
        elif item["id"] in body.reject:
            item["decision"] = "Rejected"
    review.items = items
    db.commit()
    return {"review": _review_dict(review), "changes": changes}


# ------------------------------------------------------------------ smart intake


class IntakeIn(BaseModel):
    text: str = Field(min_length=3, max_length=50_000)


def _cosine(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


async def _duplicates(db: Session, name: str, summary: str) -> list[dict]:
    found = {d["id"]: d for d in co.duplicate_candidates(db, name, summary)}
    if connection_info()["embed_configured"]:
        cases = db.query(UseCase).all()
        try:
            vectors = await embed([f"{name}. {summary}"] + [f"{c.name}. {c.summary}" for c in cases])
            for case, vec in zip(cases, vectors[1:]):
                score = _cosine(vectors[0], vec)
                if score >= 0.8:
                    found[case.id] = {"id": case.id, "name": case.name, "stage": case.stage, "score": max(round(score, 2), found.get(case.id, {}).get("score", 0))}
        except (InferenceError, KeyError, IndexError):
            pass
    return sorted(found.values(), key=lambda d: -d["score"])[:5]


@router.post("/intake/draft")
async def intake_draft(body: IntakeIn, user: CurrentUser = Depends(any_role), db: Session = Depends(get_db)):
    mode, note = "Local rules", ""
    draft: dict | None = None
    if connection_info()["configured"]:
        try:
            draft = (await tasks.draft_intake(body.text)).model_dump()
            mode = "Connected model"
        except InferenceError as exc:
            note = f"Model unavailable ({exc}). Drafted from the text directly."
    if draft is None:
        lines = [l.strip() for l in body.text.splitlines() if l.strip() and not re.match(r"^(from|to|cc|date|sent):", l.strip(), re.I)]
        subject = next((re.sub(r"^subject:\s*", "", l, flags=re.I) for l in lines if l.lower().startswith("subject:")), None)
        first = subject or (lines[0] if lines else "New use case")
        draft = {"name": first[:120], "summary": " ".join(lines[:3])[:600], "requested": body.text.strip()[:1500], "sponsor": "", "conditions": "", "next_milestone": "Triage with the sponsor", "priority": "Medium"}
    duplicates = await _duplicates(db, draft["name"], draft.get("summary", ""))
    return {"draft": draft, "duplicates": duplicates, "mode": mode, "note": note}
