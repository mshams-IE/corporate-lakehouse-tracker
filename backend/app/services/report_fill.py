"""Fill a stored template from a report: AI plan (or rules), server-side validation, apply to a copy."""

import asyncio
import re

from sqlalchemy.orm import Session

from app.ai import tasks
from app.ai.inference import InferenceError, connection_info
from app.models import Report, ReportTemplate, UseCase
from app.services import template_fill as tf
from app.services.reports_builder import case_detail, collect_facts, parse_body, portfolio_details

CHUNK_SLOTS = 40
MAX_REPEAT_CASES = 15
SECTION_WORDS = {
    "highlight": "Highlights",
    "progress": "Progress",
    "risk": "Risks and dependencies",
    "dependenc": "Risks and dependencies",
    "decision": "Decisions needed",
    "resource": "Resources",
    "effort": "Resources",
    "status": "Use-case status",
    "change": "Changes since the last SteerCo",
}
DATE_WORDS = re.compile(r"\b(date|period|week|as of|reporting)\b", re.I)
TITLE_WORDS = re.compile(r"\b(weekly|status|progress|report|steerco|steering|update|pack)\b", re.I)


_PROBE = {"name": "x", "stage": "x", "state": "x", "health": "x", "owner": "x", "sponsor": "x", "target_date": "x", "next_milestone": "x", "progress_done": 0, "progress_total": 0, "priority": "x", "effort_actual": 0, "effort_planned": 0}


class FillError(ValueError):
    pass


def _case_row(d: dict) -> dict:
    return {
        "id": d["id"],
        "source": f"use_cases/{d['id']}",
        "name": d["name"],
        "stage": d["stage"],
        "state": d["state"],
        "health": d["health"],
        "owner": d["owner"],
        "target": d["target_date"],
        "next_milestone": d["next_milestone"],
        "checklist": f"{d['progress_done']}/{d['progress_total']}",
        "open_actions": len(d["open_actions"]),
        "open_dependencies": len(d["dependencies"]),
    }


def build_context(db: Session, report: Report) -> dict:
    """Everything the model (or the rules) may use, plus the set of citable sources."""
    facts = collect_facts(db, report.start, report.end, report.kind, report.use_case_id if report.scope == "use_case" else None)
    details: list[dict] = []
    if report.scope == "use_case":
        uc = db.get(UseCase, report.use_case_id) if report.use_case_id else None
        details = [case_detail(db, uc, report.start, report.end)] if uc else []
    else:
        details = portfolio_details(db, report.start, report.end)
    allowed = {f["source"] for f in facts} | {"report", "use_cases", "effort"} | {f"use_cases/{d['id']}" for d in details}
    context = {
        "report": {"name": report.name, "scope": report.scope, "kind": report.kind, "period": f"{report.start.isoformat()} to {report.end.isoformat()}", "text": report.body},
        "use_cases": [_case_row(d) for d in details],
        "facts": facts,
    }
    return {"context": context, "allowed": allowed, "details": details, "facts": facts}


def _chunks(info: dict) -> list[list[dict]]:
    """Group slots by slide or sheet so each model call stays small."""
    groups = info["slides"] if info["kind"] == "pptx" else info["sheets"]
    chunks: list[list[dict]] = []
    current: list[dict] = []
    for g in groups:
        if current and len(current) + len(g["slots"]) > CHUNK_SLOTS:
            chunks.append(current)
            current = []
        current += g["slots"]
    if current:
        chunks.append(current)
    return chunks


def _slot_view(slot: dict) -> dict:
    return {k: v for k, v in slot.items() if k in ("id", "kind", "where", "hint", "label", "current", "header", "sample_rows", "font_size", "slide")}


# ---------------------------------------------------------------- rules fallback


def _section_lines(report: Report) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for s in parse_body(report.body)["sections"]:
        out[s["title"].lower()] = [line["text"] for line in s["lines"]]
    return out


def _lines_for(sections: dict[str, list[str]], heading: str) -> list[str]:
    h = heading.lower()
    for key, title in SECTION_WORDS.items():
        if key in h:
            for name, lines in sections.items():
                if title.lower() in name or key in name:
                    return lines
    return []


def _case_value(d: dict, label: str) -> str | None:
    h = label.lower()
    pairs = (
        (("use case", "name", "initiative", "project"), d["name"]),
        (("stage", "phase"), d["stage"]),
        (("health", "rag", "status"), d["health"]),
        (("owner", "lead", "manager"), d["owner"]),
        (("sponsor",), d["sponsor"]),
        (("target", "due", "go-live", "go live", "date"), d["target_date"]),
        (("next", "milestone"), d["next_milestone"]),
        (("progress", "checklist", "complete"), f"{d['progress_done']} of {d['progress_total']} steps" if d["progress_total"] else ""),
        (("priority",), d["priority"]),
        (("effort", "days"), f"{d['effort_actual']:g} used / {d['effort_planned']:g} planned"),
    )
    for words, value in pairs:
        if any(w in h for w in words):
            return str(value or "")
    return None


def rules_plan(info: dict, report: Report, bundle: dict) -> dict:
    sections = _section_lines(report)
    headline = parse_body(report.body)["headline"] or report.name
    period = f"{report.start.isoformat()} to {report.end.isoformat()}"
    details = bundle["details"]
    single = details[0] if report.scope == "use_case" and details else None
    items: list[dict] = []
    for slot in info["slots"]:
        current = slot.get("current", "")
        if slot["kind"] == "text":
            if DATE_WORDS.search(current) and re.search(r"\d{4}|date|period|week", current, re.I) and len(current) < 80:
                items.append({"slot": slot["id"], "text": f"Period: {period}", "sources": ["report"]})
            elif slot.get("hint") in ("title", "center_title", "ctrtitle") and TITLE_WORDS.search(current):
                items.append({"slot": slot["id"], "text": headline[:200], "sources": ["report"]})
            else:
                lines = _lines_for(sections, current) if len(current) < 60 else []
                if lines:
                    heading = current.split("\n")[0]
                    items.append({"slot": slot["id"], "text": "\n".join([heading, *[ln[:200] for ln in lines[: tf.MAX_PARAGRAPH_LINES - 1]]]), "sources": ["report"]})
        elif slot["kind"] == "cell":
            label = slot.get("label", "").rstrip(": ")
            if DATE_WORDS.search(label) and not re.search(r"target|due|go.?live|milestone", label, re.I):
                items.append({"slot": slot["id"], "text": period, "sources": ["report"]})
            elif re.search(r"\b(title|headline|report)\b", label, re.I):
                items.append({"slot": slot["id"], "text": headline[:300], "sources": ["report"]})
            elif single and (value := _case_value(single, label)) is not None:
                items.append({"slot": slot["id"], "text": value[:300], "sources": [f"use_cases/{single['id']}"]})
            else:
                lines = _lines_for(sections, label)
                if lines:
                    items.append({"slot": slot["id"], "text": " ".join(lines[:2])[:300], "sources": ["report"]})
        elif slot["kind"] == "table":
            header = slot["header"]
            known = [_case_value(_PROBE, h) for h in header]
            if sum(1 for k in known if k is not None) >= 2 and details:
                rows = [[(_case_value(d, h) or "") for h in header] for d in details[: tf.MAX_TABLE_ROWS[info["kind"]]]]
                items.append({"slot": slot["id"], "rows": rows, "sources": ["use_cases"]})
    return {"items": items, "repeat": []}


# ---------------------------------------------------------------- AI plan


async def ai_plan(info: dict, report: Report, bundle: dict) -> dict:
    allow_repeat = info["kind"] == "pptx" and report.scope == "portfolio" and len(bundle["details"]) > 1
    items: list[dict] = []
    repeat_slides: list[int] = []
    for chunk in _chunks(info):
        out = await tasks.fill_template(
            info["kind"],
            [_slot_view(s) for s in chunk],
            bundle["context"],
            bundle["allowed"],
            lambda raw, chunk=chunk: tf.validate_items({"kind": info["kind"], "slots": chunk}, [i for i in raw if i.get("text") is not None or i.get("rows") is not None]),
            allow_repeat,
            one_case=report.scope == "use_case",
        )
        repeating = set(out.repeat_slides) if allow_repeat else set()
        repeat_slides += sorted(repeating)
        for item in out.items:
            if item.text is None and item.rows is None:
                continue
            if repeating and int(item.slot.split(":")[0][1:]) in repeating:
                continue
            items.append({"slot": item.slot, "text": item.text, "rows": item.rows, "sources": item.sources})
    repeat = await _case_plans(info, bundle, sorted(set(repeat_slides))) if repeat_slides else []
    return {"items": items, "repeat": repeat}


async def _case_plans(info: dict, bundle: dict, slides: list[int]) -> list[dict]:
    sem = asyncio.Semaphore(3)
    cases = bundle["details"][:MAX_REPEAT_CASES]
    out: list[dict] = []
    for n in slides:
        slots = [s for s in info["slots"] if s.get("slide") == n]
        ids = {s["id"] for s in slots}
        sub = {"kind": "pptx", "slots": slots}

        async def one(d: dict, slots=slots, sub=sub):
            facts = [f for f in bundle["facts"] if f["source"] == f"use_cases/{d['id']}" or not f["source"].startswith("use_cases/")]
            context = {"use_case": _case_row(d), "report": bundle["context"]["report"]["period"], "facts": facts}
            allowed = {f["source"] for f in facts} | {"report", f"use_cases/{d['id']}"}
            async with sem:
                plan = await tasks.fill_template("pptx", [_slot_view(s) for s in slots], context, allowed, lambda raw, sub=sub: tf.validate_items(sub, raw), False, one_case=True)
            return {"use_case_id": d["id"], "name": d["name"], "items": [{"slot": i.slot, "text": i.text, "rows": i.rows, "sources": i.sources} for i in plan.items if i.slot in ids and (i.text is not None or i.rows is not None)]}

        out.append({"slide": n, "cases": list(await asyncio.gather(*[one(d) for d in cases]))})
    return out


# ---------------------------------------------------------------- public API


async def preview(db: Session, report: Report, template: ReportTemplate) -> dict:
    info = tf.inspect(template.kind, template.content)
    bundle = build_context(db, report)
    mode, note = "Workspace records", ""
    plan = None
    if connection_info()["configured"]:
        try:
            plan = await ai_plan(info, report, bundle)
            mode = "Connected model"
        except InferenceError as exc:
            note = f"Model unavailable ({exc}). Filled from workspace records instead."
    else:
        note = "No model is connected. Matching headings, dates and use-case tables were filled from workspace records; review everything."
    if plan is None:
        plan = rules_plan(info, report, bundle)
    slots = {s["id"]: s for s in info["slots"]}
    return {
        "template": {"id": template.id, "name": template.name, "kind": template.kind},
        "mode": mode,
        "note": note,
        "slots": [_slot_view(s) | {"slide": s.get("slide")} for s in info["slots"]],
        "items": [{"slot": i["slot"], "text": i.get("text"), "rows": i.get("rows"), "sources": i.get("sources", [])} for i in plan["items"] if i["slot"] in slots],
        "repeat": plan["repeat"],
        "sources": sorted(bundle["allowed"]),
    }


def build_file(db: Session, report: Report, template: ReportTemplate, items_in: list[dict], repeat_in: list[dict]) -> bytes:
    """Re-validate whatever the client sends, then write it into a copy of the template."""
    info = tf.inspect(template.kind, template.content)
    bundle = build_context(db, report)
    allowed = bundle["allowed"]
    try:
        for item in [*items_in, *[i for r in repeat_in for c in r.get("cases", []) for i in c.get("items", [])]]:
            bad = [s for s in item.get("sources", []) if s not in allowed]
            if bad:
                raise FillError(f"Source '{bad[0]}' is not a record of this report.")
        items = tf.validate_items(info, [{"slot": i.get("slot", ""), "text": i.get("text"), "rows": i.get("rows")} for i in items_in])
        known_cases = {d["id"] for d in bundle["details"]}
        repeat: list[dict] = []
        if repeat_in and (template.kind != "pptx" or report.scope != "portfolio"):
            raise FillError("Repeating slides is only available for PowerPoint templates on a whole-portfolio report.")
        for r in repeat_in:
            n = int(r.get("slide", 0))
            slide_slots = [s for s in info["slots"] if s.get("slide") == n]
            if not slide_slots:
                raise FillError(f"Slide {n} has nothing to fill.")
            cases = []
            for c in r.get("cases", [])[:MAX_REPEAT_CASES]:
                if c.get("use_case_id") not in known_cases:
                    raise FillError("A repeated slide refers to an unknown use case.")
                cases.append(tf.validate_items({"kind": "pptx", "slots": slide_slots}, [{"slot": i.get("slot", ""), "text": i.get("text"), "rows": i.get("rows")} for i in c.get("items", [])]))
            repeat.append({"slide": n, "cases": cases})
        items = [i for i in items if int(i["slot"].split(":")[0][1:]) not in {r["slide"] for r in repeat}] if template.kind == "pptx" else items
        return tf.apply(template.kind, template.content, items, info, repeat)
    except tf.TemplateError as exc:
        raise FillError(str(exc)) from exc
