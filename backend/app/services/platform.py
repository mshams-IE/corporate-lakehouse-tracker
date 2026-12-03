"""The Corporate Data Lakehouse as one live diagram: which use cases rely on each platform block.

Each use case's architecture components are matched to a block by name, then by group, so the
diagram stays meaningful when teams add components that are not in the reference blueprint.
"""

import re

from sqlalchemy.orm import Session

from app.models import UseCase, UseCaseState, WorkspaceMeta

CAPABILITY_STATUS = ("In place", "Add", "Upcoming")

DEFAULT_CAPABILITIES = [
    {"name": "Time travel", "status": "In place"},
    {"name": "Data marts", "status": "In place"},
    {"name": "Stream processing", "status": "In place"},
    {"name": "Semantic search", "status": "Add"},
    {"name": "Vectorization", "status": "Add"},
    {"name": "Unified Data Fabric", "status": "Upcoming"},
    {"name": "Harmony Catalog", "status": "Upcoming"},
    {"name": "Agentic AI", "status": "Upcoming"},
]
DEFAULT_MORE_SOURCES = 52

# (layer id, layer label, layer note, blocks). Each block: (id, label, note, name pattern, fallback group).
# Patterns are tried in this order across all layers, so the MCP servers come before search and storage.
LAYERS = [
    ("sources", "Sources", "", [
        ("sap", "SAP", "Structured", r"\bsap\b", None),
        ("crm", "CRM", "Structured", r"\bcrm\b", None),
        ("pi", "PI", "Plant historian", r"\bpi\b|historian", None),
        ("estandard", "eStandard", "Documents", r"e-?standard", None),
        ("other-sources", "Other sources", "SharePoint, planners, streams", r"source|sharepoint|planner", "source"),
    ]),
    ("ingest", "Ingest", "", [
        ("nifi", "Data flow", "NiFi", r"nifi|dataflow|data flow", "ingest"),
        ("streaming", "Streaming", "Kafka · Flink", r"kafka|flink|stream", None),
    ]),
    ("storage", "Storage", "Apache Iceberg", [
        ("iceberg", "Medallion tables", "Bronze · Silver · Gold", r"iceberg|ozone|\bs3\b|medallion|bronze|silver|gold", "store"),
        ("spark", "Transformation", "Spark", r"spark", None),
        ("embeddings", "Vector embeddings", "Indexing", r"embedding|vector", None),
    ]),
    ("serving", "Serving", "", [
        ("impala", "SQL access", "Impala", r"impala|\bsql\b|hive", None),
        ("search", "Search", "Semantic search", r"search", None),
    ]),
    ("mcp", "MCP layer", "Governed tool access for agents", [
        ("data-mcp", "Data MCP", "Governed SQL on gold", r"\b(iceberg|data|sql)\s*mcp", None),
        ("catalog-mcp", "Catalog MCP", "Schema & lineage", r"(metadata|catalog)\s*mcp", None),
        ("search-mcp", "Search MCP", "Documents by meaning", r"search\s*mcp", None),
    ]),
    ("apps", "Applications", "", [
        ("agents", "AI agents", "Through MCP", r"agent|arthur|copilot|assistant|cloudera ai", None),
        ("dashboards", "Dashboards", "Direct from serving", r"\bbi\b|analytics|dashboard|power ?bi|tableau|report", None),
        ("business-apps", "Business apps", "Direct from serving", None, "serve"),
    ]),
]
GOVERNANCE = ("governance", "Access control and governance across all layers", r"ranger|atlas|governance|security|access control|keys?", "access")

# Global matching order: MCP servers before search and storage, so "Search MCP" is not read as search.
_ORDER = ["mcp", "governance", "sources", "ingest", "serving", "storage", "apps"]
# A component's own group is searched first, so "Streaming source" stays a source.
_GROUP_LAYERS = {"source": ["sources"], "ingest": ["ingest"], "store": ["storage", "serving"], "access": ["mcp", "governance"], "serve": ["apps"]}


def _compiled():
    by_layer: dict[str, list[tuple[str, re.Pattern]]] = {}
    fallback: dict[str, str] = {}
    for lid, _, _, bl in LAYERS:
        by_layer[lid] = [(bid, re.compile(pattern, re.I)) for bid, _, _, pattern, _ in bl if pattern]
        for bid, _, _, _, group in bl:
            if group:
                fallback.setdefault(group, bid)
    by_layer["governance"] = [(GOVERNANCE[0], re.compile(GOVERNANCE[2], re.I))]
    fallback.setdefault(GOVERNANCE[3], GOVERNANCE[0])
    return by_layer, fallback


_BY_LAYER, _FALLBACK = _compiled()


def block_for(name: str, group: str | None) -> str | None:
    """The diagram block a component belongs to, or None when it fits nowhere."""
    for lid in _GROUP_LAYERS.get(group or "", []) + _ORDER:
        for bid, rx in _BY_LAYER[lid]:
            if rx.search(name or ""):
                return bid
    return _FALLBACK.get(group or "")


def settings(db: Session) -> dict:
    ws = db.query(WorkspaceMeta).first()
    raw = ((ws.settings or {}) if ws else {}).get("platform", {})
    return {
        "capabilities": raw.get("capabilities") or DEFAULT_CAPABILITIES,
        "more_sources": raw.get("more_sources", DEFAULT_MORE_SOURCES),
    }


def save_settings(db: Session, capabilities: list[dict], more_sources: int) -> dict:
    ws = db.query(WorkspaceMeta).first()
    if ws is None:
        ws = WorkspaceMeta()
        db.add(ws)
    clean = []
    for c in capabilities[:16]:
        name = str(c.get("name", "")).strip()[:60]
        if name:
            clean.append({"name": name, "status": c.get("status") if c.get("status") in CAPABILITY_STATUS else "Upcoming"})
    data = dict(ws.settings or {})
    data["platform"] = {"capabilities": clean, "more_sources": max(0, min(int(more_sources), 9999))}
    ws.settings = data
    return settings(db)


def view(db: Session) -> dict:
    """The diagram's layers with the use cases behind each block, plus every case's own blocks."""
    usage: dict[str, list[str]] = {}
    components: dict[str, dict[str, list[str]]] = {}
    cases = []
    for uc in db.query(UseCase).filter(UseCase.state != UseCaseState.Rejected.value).order_by(UseCase.name):
        nodes = (uc.architecture or {}).get("nodes", [])
        mine: dict[str, list[str]] = {}
        for n in nodes:
            bid = block_for(n.get("name", ""), n.get("group"))
            if bid:
                mine.setdefault(bid, []).append(n.get("name", ""))
        for bid, names in mine.items():
            usage.setdefault(bid, []).append(uc.id)
            comp = components.setdefault(bid, {})
            for name in names:
                comp.setdefault(name, [])
                if uc.id not in comp[name]:
                    comp[name].append(uc.id)
        cases.append({
            "id": uc.id,
            "name": uc.name,
            "stage": uc.stage,
            "state": uc.state,
            "health": uc.health,
            "architecture_status": (uc.architecture or {}).get("status") if nodes else None,
            "blocks": sorted(mine),
        })

    def block(bid, label, note):
        comp = components.get(bid, {})
        return {"id": bid, "label": label, "note": note, "cases": usage.get(bid, []), "components": [{"name": k, "cases": v} for k, v in sorted(comp.items(), key=lambda kv: (-len(kv[1]), kv[0]))]}

    layers = [{"id": lid, "label": label, "note": note, "blocks": [block(b[0], b[1], b[2]) for b in bl]} for lid, label, note, bl in LAYERS]
    return {
        "layers": layers,
        "governance": block(GOVERNANCE[0], GOVERNANCE[1], ""),
        "cases": cases,
        "mapped": sum(1 for c in cases if c["blocks"]),
        **settings(db),
    }
