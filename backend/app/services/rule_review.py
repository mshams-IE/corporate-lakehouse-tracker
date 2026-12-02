"""Local rules for turning free text into update proposals (the no-AI fallback)."""

import re

CLUES = [
    ("Source Inventory", re.compile(r"access|metadata|source|connection", re.I)),
    ("Ingestion Jobs", re.compile(r"ingest|extract|pipeline|prototype", re.I)),
    ("Data Quality Tests", re.compile(r"reconcil|validat|test", re.I)),
    ("Architecture Diagram", re.compile(r"architect|design", re.I)),
    ("Business Context", re.compile(r"scope|sponsor|budget", re.I)),
    ("CI/CD Pipeline", re.compile(r"deploy|release", re.I)),
    ("Data Contracts", re.compile(r"contract|schema", re.I)),
]
UNCERTAIN = re.compile(r"if |assuming|aiming|prototype|sample|but |might|still|not |cannot|could|expect|plan to|hasn.t", re.I)


def source_lines(text: str) -> list[dict]:
    """Sentences from plain text, Zoom/Teams VTT or an email thread, with timestamps when present."""
    out = []
    time = ""
    for raw in text.splitlines():
        v = raw.strip()
        if not v or v == "WEBVTT" or re.fullmatch(r"\d+", v) or re.match(r"^(from|to|cc|subject|date|sent):", v, re.I):
            continue
        v = re.sub(r"^>+\s*", "", v)
        if "-->" in v:
            time = v.split("-->")[0].strip()
            continue
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", v):
            if sentence.strip():
                out.append({"text": sentence.strip(), "time": time})
    return out


def rule_review(cases: list[dict], text: str) -> list[dict]:
    """cases: [{id, name}]. Returns proposal-shaped dicts (see ai.tasks.NoteItem)."""
    items = []
    for line in source_lines(text)[:120]:
        terms = re.findall(r"[a-z0-9]+", line["text"].lower())
        scored = []
        for c in cases:
            parts = [p for p in re.split(r"[^a-z0-9]+", c["name"].lower()) if len(p) > 2]
            scored.append((c, sum(1 for t in terms if t in parts)))
        scored.sort(key=lambda x: -x[1])
        match = scored[0][0] if scored and scored[0][1] > (scored[1][1] if len(scored) > 1 else 0) else None
        step = next((name for name, rx in CLUES if rx.search(line["text"])), "Business Context")
        t = line["text"]
        if re.search(r"completed|finished|passed|done\b", t, re.I):
            state = "Done"
        elif re.search(r"block|waiting|pending|await", t, re.I):
            state = "Blocked"
        elif re.search(r"under review|in review", t, re.I):
            state = "In review"
        elif re.search(r"start|in progress|working", t, re.I):
            state = "In progress"
        else:
            state = ""
        uncertain = bool(not match or not state or UNCERTAIN.search(t))
        items.append(
            {
                "use_case_id": match["id"] if match else None,
                "kind": "checklist",
                "checklist_title": step,
                "after": "Done" if (state == "Done" and not uncertain) else (f"{state}: {t}" if state else t),
                "quote": t,
                "time": line.get("time", ""),
                "clarify": uncertain,
            }
        )
    return items
