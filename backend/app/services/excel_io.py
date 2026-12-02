import csv
import io
import json
from typing import Any

from openpyxl import Workbook, load_workbook
from sqlalchemy.orm import Session

from app.models import UseCase


STANDARD_COLUMNS = {
    "name": "name",
    "use case": "name",
    "stage": "stage",
    "priority": "priority",
    "health": "health",
    "sponsor": "sponsor",
    "target": "target_date",
    "target date": "target_date",
    "owner": "owner_id",
    "next": "next_milestone",
    "summary": "summary",
    "state": "state",
}


def deterministic_map(headers: list[str]) -> dict[str, str]:
    mapping = {}
    for h in headers:
        key = STANDARD_COLUMNS.get(h.strip().lower())
        if key:
            mapping[h] = key
    return mapping


def parse_upload(filename: str, raw: bytes) -> tuple[list[str], list[dict[str, Any]]]:
    if filename.lower().endswith(".csv"):
        text = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        headers = reader.fieldnames or []
        rows = list(reader)
        return headers, rows
    wb = load_workbook(io.BytesIO(raw), read_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    headers = [str(c or "").strip() for c in next(rows_iter, [])]
    rows = []
    for r in rows_iter:
        if not any(r):
            continue
        rows.append({headers[i]: ("" if r[i] is None else str(r[i])) for i in range(len(headers))})
    return headers, rows


def preview_import(db: Session, mapping: dict[str, str], rows: list[dict]) -> dict:
    by_name = {c.name.lower(): c for c in db.query(UseCase).all()}
    preview = []
    errors = []
    for i, row in enumerate(rows[:500]):
        mapped = {}
        for src, field in mapping.items():
            val = row.get(src, "").strip()
            if field == "target_date" and val:
                mapped[field] = val[:10]
            else:
                mapped[field] = val
        if not mapped.get("name"):
            errors.append(f"Row {i+2}: missing name")
            continue
        match = by_name.get(mapped["name"].lower())
        preview.append({"row": i + 2, "mapped": mapped, "match_id": match.id if match else None, "create": match is None})
    return {"preview": preview, "errors": errors, "valid": len(errors) == 0}


def export_xlsx(db: Session) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Portfolio"
    headers = ["name", "stage", "state", "priority", "health", "sponsor", "target_date", "next_milestone"]
    ws.append(headers)
    for c in db.query(UseCase).order_by(UseCase.name).all():
        ws.append(
            [
                c.name,
                c.stage,
                c.state,
                c.priority,
                c.health,
                c.sponsor,
                c.target_date.isoformat() if c.target_date else "",
                c.next_milestone,
            ]
        )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def ai_map_columns(headers: list[str]) -> dict[str, str]:
    from app.ai.inference import complete, connection_info

    if not connection_info()["configured"]:
        return deterministic_map(headers)
    raw = await complete(
        [
            {
                "role": "system",
                "content": "Map spreadsheet column headers to fields: name, stage, state, priority, health, sponsor, target_date, next_milestone, summary. Map delivery stages WIP->Build, UAT->Deploy, etc. Return JSON object header->field.",
            },
            {"role": "user", "content": json.dumps(headers)},
        ]
    )
    text = raw.strip().replace("```json", "").replace("```", "")
    data = json.loads(text)
    if isinstance(data, dict):
        return data
    return deterministic_map(headers)