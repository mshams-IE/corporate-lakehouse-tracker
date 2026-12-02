"""Local standup rules ported from model.mjs ruleReview."""

import re
import uuid

CLUES = [
    ("Source Inventory", re.compile(r"access|metadata|source|connection", re.I)),
    ("Ingestion Jobs", re.compile(r"ingest|extract|pipeline|prototype", re.I)),
    ("Data Quality Tests", re.compile(r"reconcil|validat|test", re.I)),
    ("Architecture Diagram", re.compile(r"architect|design", re.I)),
    ("Business Context", re.compile(r"scope|sponsor|budget", re.I)),
    ("CI/CD Pipeline", re.compile(r"deploy|release", re.I)),
    ("Data Contracts", re.compile(r"contract|schema", re.I)),
]


def source_lines(text: str) -> list[dict]:
    out = []
    time = ""
    for raw in text.splitlines():
        v = raw.strip()
        if not v or v == "WEBVTT" or re.fullmatch(r"\d+", v):
            continue
        if "-->" in v:
            time = v.split("-->")[0].strip()
            continue
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", v):
            if sentence.strip():
                out.append({"text": sentence.strip(), "time": time})
    return out


def rule_review(cases: list[dict], text: str) -> list[dict]:
    items = []
    for line in source_lines(text)[:120]:
        terms = re.findall(r"[a-z0-9]+", line["text"].lower())
        scored = []
        for c in cases:
            parts = re.split(r"[^a-z0-9]+", c["name"].lower())
            parts = [p for p in parts if len(p) > 2]
            score = sum(1 for t in terms if t in parts)
            scored.append((c, score))
        scored.sort(key=lambda x: -x[1])
        c = scored[0][0] if scored and scored[0][1] > (scored[1][1] if len(scored) > 1 else 0) else None
        step = next((name for name, rx in CLUES if rx.search(line["text"])), "Business Context")
        state = ""
        t = line["text"]
        if re.search(r"block|waiting|pending|await", t, re.I):
            state = "Blocked"
        elif re.search(r"under review|in review", t, re.I):
            state = "In review"
        elif re.search(r"start|in progress|working", t, re.I):
            state = "In progress"
        elif re.search(r"completed|finished|passed", t, re.I):
            state = "Done"
        uncertain = (
            not c
            or not state
            or re.search(
                r"if |assuming|aiming|prototype|sample|but |might|still|not |cannot|could|expect|plan to",
                t,
                re.I,
            )
        )
        field = "notes" if uncertain else "state"
        before = ""
        if c:
            for st in c.get("steps", []):
                if st.get("title") == step:
                    before = st.get(field, "")
                    break
        items.append(
            {
                "id": str(uuid.uuid4()),
                "caseId": c["id"] if c else "",
                "step": step,
                "field": field,
                "before": before,
                "after": t if uncertain else state,
                "quote": line["text"],
                "time": line.get("time", ""),
                "decision": "Clarify" if uncertain else "Pending",
            }
        )
    return items