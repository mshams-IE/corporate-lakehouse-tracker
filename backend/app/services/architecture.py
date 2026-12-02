"""Per-use-case architecture: editable nodes and edges against the reference blueprint, with revisions and exports."""

import html
import uuid
from datetime import datetime, timezone
from xml.sax.saxutils import quoteattr

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.inference import complete_json, connection_info, InferenceError
from app.models import UseCase, WorkspaceMeta
from app.services import records
from app.services.audit import log_change
from app.services.lifecycle import touch

NODE_STATUS = ("Confirmed", "To confirm", "Planned")
MAX_NODES = 80


def empty(uc: UseCase | None = None) -> dict:
    return {"name": uc.name if uc else "", "status": "Draft", "rev": 1, "environment": "Design", "nodes": [], "edges": []}


def clean(raw: dict, blueprint: dict, previous: dict | None = None) -> dict:
    groups = {g["id"] for g in blueprint.get("groups", [])}
    nodes, seen = [], set()
    for n in raw.get("nodes", [])[:MAX_NODES]:
        nid = str(n.get("id") or uuid.uuid4())[:64]
        name = str(n.get("name", "")).strip()[:120]
        if not name or nid in seen:
            continue
        seen.add(nid)
        group = n.get("group") if n.get("group") in groups else (next(iter(groups), ""))
        node = {"id": nid, "name": name, "group": group, "status": n.get("status") if n.get("status") in NODE_STATUS else "To confirm"}
        if isinstance(n.get("x"), (int, float)) and isinstance(n.get("y"), (int, float)):
            node["x"], node["y"] = float(n["x"]), float(n["y"])
        if n.get("note"):
            node["note"] = str(n["note"])[:400]
        nodes.append(node)
    edges, edge_seen = [], set()
    for e in raw.get("edges", [])[:300]:
        a, b = e.get("from"), e.get("to")
        if a in seen and b in seen and a != b and (a, b) not in edge_seen:
            edge_seen.add((a, b))
            edges.append({"id": str(e.get("id") or f"{a}->{b}")[:140], "from": a, "to": b, "label": str(e.get("label", ""))[:80]})
    base = previous or {}
    return {
        "name": str(raw.get("name") or base.get("name") or "")[:200],
        "status": base.get("status", "Draft"),
        "rev": base.get("rev", 1),
        "environment": str(raw.get("environment") or base.get("environment") or "Design")[:40],
        "nodes": nodes,
        "edges": edges,
        "approved_by": base.get("approved_by"),
        "approved_at": base.get("approved_at"),
    }


def get(db: Session, uc: UseCase) -> dict:
    ws = db.query(WorkspaceMeta).first()
    arch = uc.architecture or empty(uc)
    return {"architecture": arch, "blueprint": ws.blueprint if ws else {}, "revisions": [{k: v for k, v in r.items() if k != "snapshot"} for r in (uc.architecture_revisions or [])]}


def save(db: Session, uc: UseCase, raw: dict, user: str, expected_version: int | None) -> dict:
    if expected_version is not None and expected_version != uc.version:
        raise records.ConflictError("This use case changed since you opened it. Reload and try again.")
    ws = db.query(WorkspaceMeta).first()
    before = uc.architecture
    arch = clean(raw, ws.blueprint if ws else {}, before)
    if before and before.get("status") == "Approved":
        arch["status"] = "Draft"
        arch["rev"] = int(before.get("rev", 1)) + 1
        arch["approved_by"] = arch["approved_at"] = None
    uc.architecture = arch
    uc.version += 1
    touch(uc)
    log_change(db, user, f"Updated architecture for {uc.name}", [{"path": f"use_cases/{uc.id}/architecture", "before": f"{len((before or {}).get('nodes', []))} components", "after": f"{len(arch['nodes'])} components"}], use_case_ids=[uc.id])
    db.commit()
    return arch


def approve(db: Session, uc: UseCase, user: str, note: str = "") -> dict:
    if not uc.architecture or not uc.architecture.get("nodes"):
        raise ValueError("Add components before approving the architecture")
    arch = dict(uc.architecture)
    arch["status"] = "Approved"
    arch["approved_by"] = user
    arch["approved_at"] = datetime.now(timezone.utc).isoformat()
    revisions = list(uc.architecture_revisions or [])
    revisions.append({"rev": arch.get("rev", 1), "at": arch["approved_at"], "by": user, "note": note[:400], "snapshot": {k: arch[k] for k in ("nodes", "edges", "name")}})
    uc.architecture = arch
    uc.architecture_revisions = revisions
    uc.version += 1
    touch(uc)
    log_change(db, user, f"Approved architecture revision {arch.get('rev', 1)} for {uc.name}", [{"path": f"use_cases/{uc.id}/architecture/status", "before": "Draft", "after": "Approved"}], use_case_ids=[uc.id])
    db.commit()
    return arch


class Picked(BaseModel):
    components: list[str] = Field(default_factory=list, max_length=40)


def local_generate(blueprint: dict) -> dict:
    nodes = []
    for g in blueprint.get("groups", []):
        for item in (g.get("items") or [])[:1]:
            name = item if isinstance(item, str) else item.get("name", "")
            nodes.append({"id": f"{g['id']}-{len(nodes)}", "name": name, "group": g["id"], "status": "To confirm"})
    return {"nodes": nodes, "edges": [{"from": a["id"], "to": b["id"]} for a, b in zip(nodes, nodes[1:])]}


async def generate(db: Session, uc: UseCase) -> dict:
    ws = db.query(WorkspaceMeta).first()
    blueprint = ws.blueprint if ws else {}
    catalog = {}
    for g in blueprint.get("groups", []):
        for item in g.get("items", []):
            name = item if isinstance(item, str) else item.get("name", "")
            catalog[name] = g["id"]
    mode = "Reference blueprint"
    if connection_info()["configured"] and catalog:
        try:
            def check(out: Picked) -> None:
                bad = [c for c in out.components if c not in catalog]
                if bad:
                    raise ValueError(f"not in the blueprint: {bad}")

            out = await complete_json(
                [
                    {"role": "system", "content": "Pick the reference-architecture components this use case needs. Use component names exactly as listed. Return JSON only."},
                    {"role": "user", "content": f"Use case: {uc.name}\nSummary: {uc.summary}\nScope: {uc.agreed or uc.requested}\nComponents: {sorted(catalog)}"},
                ],
                Picked,
                validate=check,
                max_tokens=600,
            )
            nodes = [{"id": f"n{i}", "name": c, "group": catalog[c], "status": "To confirm"} for i, c in enumerate(dict.fromkeys(out.components))]
            if nodes:
                order = {g["id"]: i for i, g in enumerate(blueprint.get("groups", []))}
                nodes.sort(key=lambda n: order.get(n["group"], 99))
                return {"nodes": nodes, "edges": [{"from": a["id"], "to": b["id"]} for a, b in zip(nodes, nodes[1:])], "mode": "Connected model"}
        except InferenceError:
            mode = "Reference blueprint (model unavailable)"
    return {**local_generate(blueprint), "mode": mode}


def _layout(arch: dict, groups: list[dict]) -> dict[str, tuple[float, float]]:
    order = {g["id"]: i for i, g in enumerate(groups)}
    rows: dict[str, int] = {}
    pos = {}
    for n in arch["nodes"]:
        col = order.get(n["group"], 0)
        row = rows.get(n["group"], 0)
        rows[n["group"]] = row + 1
        pos[n["id"]] = (n["x"], n["y"]) if "x" in n else (40 + col * 240, 70 + row * 90)
    return pos


def to_svg(arch: dict, groups: list[dict]) -> str:
    pos = _layout(arch, groups)
    width = max([x for x, _ in pos.values()] + [0]) + 240
    height = max([y for _, y in pos.values()] + [0]) + 110
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" font-family="Segoe UI,Arial" font-size="13">', f'<rect width="100%" height="100%" fill="#ffffff"/>']
    out.append('<defs><marker id="a" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#548f83"/></marker></defs>')
    for e in arch["edges"]:
        if e["from"] in pos and e["to"] in pos:
            (x1, y1), (x2, y2) = pos[e["from"]], pos[e["to"]]
            out.append(f'<line x1="{x1 + 190:.0f}" y1="{y1 + 25:.0f}" x2="{x2:.0f}" y2="{y2 + 25:.0f}" stroke="#548f83" stroke-width="1.5" marker-end="url(#a)"/>')
    for n in arch["nodes"]:
        x, y = pos[n["id"]]
        fill = "#ddf1e8" if n["status"] == "Confirmed" else "#ffffff"
        stroke = "#c08b32" if n["status"] == "To confirm" else "#6ea898"
        out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="190" height="50" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
        out.append(f'<text x="{x + 10:.0f}" y="{y + 22:.0f}" fill="#102f38" font-weight="600">{html.escape(n["name"][:28])}</text>')
        out.append(f'<text x="{x + 10:.0f}" y="{y + 40:.0f}" fill="#466763" font-size="11">{html.escape(n["status"])}</text>')
    out.append("</svg>")
    return "\n".join(out)


def to_drawio(arch: dict, groups: list[dict]) -> str:
    pos = _layout(arch, groups)
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    for n in arch["nodes"]:
        x, y = pos[n["id"]]
        fill = "#ddf1e8" if n["status"] == "Confirmed" else "#ffffff"
        label = f'{n["name"]}\n({n["status"]})'
        cells.append(f'<mxCell id={quoteattr("n-" + n["id"])} value={quoteattr(label)} style="rounded=1;whiteSpace=wrap;html=0;fillColor={fill};strokeColor=#6ea898;" vertex="1" parent="1"><mxGeometry x="{x:.0f}" y="{y:.0f}" width="190" height="50" as="geometry"/></mxCell>')
    for i, e in enumerate(arch["edges"]):
        cells.append(f'<mxCell id="e{i}" style="endArrow=block;strokeColor=#548f83;" edge="1" parent="1" source={quoteattr("n-" + e["from"])} target={quoteattr("n-" + e["to"])}><mxGeometry relative="1" as="geometry"/></mxCell>')
    return '<mxfile><diagram name="Architecture"><mxGraphModel><root>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>"
