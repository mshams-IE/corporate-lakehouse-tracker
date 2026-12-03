"""Branded SteerCo / weekly deck (python-pptx), in the colours of the active brand theme."""

import io
import threading

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from app.services import brand_style

DK1, DK2, LT2, A1, A2, A3 = "102F38", "07574E", "EDF5F2", "087563", "007AA1", "FF6500"
MUTED, TINT, WARM = "466763", "EDF6F2", "FBF4E7"
# Set from the active brand at the start of each build (see _use_brand).
BAR, PAGE, LINE, ON_DEEP, ON_DEEP_SOFT, LABEL = "238E79", "F1F7F5", "CBDDD7", "A9E2CC", "DCFAEE", "AI USE CASE PORTFOLIO"
BRAND_LOGO = None
PARTNER: dict | None = None
_build_lock = threading.Lock()


def _use_brand() -> None:
    """Point the module palette at the active brand. Callers hold _build_lock."""
    global DK2, A1, A2, A3, TINT, BAR, PAGE, LINE, ON_DEEP, ON_DEEP_SOFT, LABEL, BRAND_LOGO, PARTNER
    theme = brand_style.active_theme()
    p = brand_style.palette(theme)
    DK2, A1, A2, A3, TINT, BAR = p["deep"], p["brand"], p["accent"], p["accent_text"], p["tint"], p["brand"]
    PAGE, LINE, ON_DEEP, ON_DEEP_SOFT = p["page"], p["line"], p["on_deep"], p["on_deep_soft"]
    LABEL = brand_style.label(theme)
    BRAND_LOGO = theme.get("logo")
    PARTNER = theme.get("powered_by")


def _picture(slide, src, x, y, width=None, height=None) -> bool:
    data = brand_style.image_bytes(src)
    if not data:
        return False
    try:
        slide.shapes.add_picture(data, Inches(x), Inches(y), width=Inches(width) if width else None, height=Inches(height) if height else None)
        return True
    except Exception:  # noqa: BLE001 - an unsupported image format just leaves the logo out
        return False
BULLETS_PER_SLIDE = 5


def _rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(hex_color)


def _rect(slide, x, y, w, h, fill: str):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = _rgb(fill)
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _text(slide, text: str, x, y, w, h, size: int, color: str = DK1, bold: bool = False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    lines = str(text).split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        run = p.add_run()
        run.text = line
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = _rgb(color)
        run.font.name = "Aptos"
    return box


def _footer(slide, meta: str, index: int, count: int):
    _rect(slide, 0.45, 6.95, 12.43, 0.01, LINE)
    _text(slide, meta, 0.45, 7.0, 10, 0.3, 11, MUTED)
    _text(slide, f"{index} / {count}", 11.9, 7.0, 1, 0.3, 11, MUTED, align=PP_ALIGN.RIGHT)


def _header(slide, section: str, title: str):
    _rect(slide, 0, 0, 13.333, 0.08, A1)
    _rect(slide, 10.9, 0, 2.433, 0.08, A2)
    _text(slide, f"{LABEL}  /  {section.upper()}", 0.45, 0.3, 10.5, 0.35, 13, A1, True)
    if not _picture(slide, BRAND_LOGO, 11.35, 0.3, height=0.32) and PARTNER:
        _picture(slide, PARTNER.get("logo"), 11.35, 0.33, width=1.5)
    _text(slide, title, 0.45, 0.72, 12.4, 0.9, 30, DK1, True)


def _new_slide(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def cover(prs, title: str, period: str):
    s = _new_slide(prs)
    _rect(s, 0, 0, 13.333, 7.5, PAGE)
    _rect(s, 0, 0, 13.333, 4.85, DK2)
    _rect(s, 0, 0, 7.6, 0.08, A1)
    _rect(s, 7.6, 0, 5.733, 0.08, A2)
    _text(s, LABEL, 0.6, 0.6, 12, 0.4, 16, ON_DEEP, True)
    _text(s, "Steering Committee", 0.6, 1.4, 12, 1.2, 54, "FFFFFF", True)
    _text(s, title, 0.6, 2.75, 12, 1, 26, ON_DEEP_SOFT)
    _text(s, period, 0.6, 5.2, 12, 0.8, 22, "103C3C")
    if PARTNER:
        _text(s, "Powered by", 0.6, 6.1, 1.5, 0.3, 13, MUTED)
        if not _picture(s, PARTNER.get("logo"), 1.75, 6.18, width=1.4):
            _text(s, PARTNER["name"], 1.75, 6.06, 4, 0.4, 16, A3, True)
    else:
        _picture(s, BRAND_LOGO, 0.6, 6.1, height=0.4)


def glance_slide(prs, ctx: dict, meta: str):
    s = _new_slide(prs)
    _header(s, "Delivery progress", "Delivery at a glance")
    k = ctx["kpis"]
    tiles = [
        (str(k["active"]), "Active use cases"),
        (str(k["at_risk"]), "At risk or blocked"),
        (f"{k['effort']['balance']:.0f}", "Person-days remaining"),
        (str(k["open_dependencies"]), "Open dependencies"),
    ]
    for i, (value, label) in enumerate(tiles):
        x = 0.45 + i * 3.14
        _rect(s, x, 1.75, 2.95, 1.35, TINT)
        _rect(s, x, 1.75, 0.07, 1.35, BAR)
        _text(s, value, x + 0.25, 1.82, 2.5, 0.7, 36, DK1, True)
        _text(s, label, x + 0.25, 2.55, 2.6, 0.4, 14, MUTED)
    _text(s, "Pipeline", 0.45, 3.35, 5, 0.4, 16, A1, True)
    pipeline = ctx["pipeline"]
    peak = max(pipeline.values()) if pipeline and max(pipeline.values()) else 1
    for i, (stage, count) in enumerate(pipeline.items()):
        y = 3.85 + i * 0.31
        _text(s, stage, 0.45, y - 0.03, 1.8, 0.3, 12, DK1)
        width = max(0.05, 8.5 * count / peak)
        _rect(s, 2.3, y, width, 0.22, BAR if stage not in ("On hold", "Rejected") else "A8B7B2")
        _text(s, str(count), 2.4 + width, y - 0.04, 0.8, 0.3, 12, MUTED)
    return s


def bullet_slides(prs, section: str, lines: list[dict], meta: str, warm: bool = False):
    chunks = [lines[i : i + BULLETS_PER_SLIDE] for i in range(0, len(lines), BULLETS_PER_SLIDE)] or [[]]
    for n, chunk in enumerate(chunks):
        s = _new_slide(prs)
        _header(s, section, section if len(chunks) == 1 else f"{section} ({n + 1}/{len(chunks)})")
        for i, line in enumerate(chunk):
            y = 1.85 + i * 0.98
            _rect(s, 0.45, y, 12.43, 0.88, WARM if warm else TINT)
            _rect(s, 0.45, y, 0.06, 0.88, A3 if warm else BAR)
            _text(s, line["text"], 0.7, y + 0.04, 12, 0.8, 15, "183E39", anchor=MSO_ANCHOR.MIDDLE)
        if not chunk:
            _text(s, "Nothing to report.", 0.7, 2.0, 8, 0.5, 16, MUTED)


HEALTH_COLOR = {"Green": "238E79", "Amber": "C08B32", "Red": "C0392B"}


def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def case_slide(prs, d: dict, meta: str):
    s = _new_slide(prs)
    _header(s, "Use case", _clip(d["name"], 60))
    _rect(s, 0.45, 1.75, 4.1, 4.95, TINT)
    health = d["health"]
    _rect(s, 0.45, 1.75, 0.07, 4.95, HEALTH_COLOR.get(health, BAR))
    rows = [
        ("Stage", d["stage"] + ("" if d["state"] == "Active" else f" ({d['state']})")),
        ("Health", health),
        ("Owner", d["owner"] or "Not set"),
        ("Sponsor", d["sponsor"] or "Not set"),
        ("Target", (d["target_date"] + (f" ({d['date_type']})" if d["date_type"] else "")) if d["target_date"] else "Not set"),
        ("Checklist", f"{d['progress_done']} of {d['progress_total']} steps" if d["progress_total"] else "No checklist"),
        ("Effort", f"{d['effort_actual']:g} used / {d['effort_planned']:g} planned days"),
    ]
    for i, (label, value) in enumerate(rows):
        y = 1.9 + i * 0.66
        _text(s, label.upper(), 0.7, y, 3.7, 0.25, 10, MUTED, True)
        _text(s, _clip(value, 38), 0.7, y + 0.22, 3.7, 0.35, 15, DK1, True)
    x = 4.9
    y = 1.75
    _text(s, "Next milestone", x, y, 7.9, 0.3, 13, A1, True)
    _text(s, _clip(d["next_milestone"] or "None recorded", 150), x, y + 0.3, 7.9, 0.4, 14, "183E39")
    y += 0.95
    _text(s, "This period", x, y, 7.9, 0.3, 13, A1, True)
    highlights = d["highlights"][:2] or ["No stage changes in this period"]
    _text(s, "\n".join("•  " + _clip(h, 120) for h in highlights), x, y + 0.3, 7.9, 0.7, 13, "183E39")
    y += 1.2
    _text(s, "Open actions", x, y, 7.9, 0.3, 13, A1, True)
    actions = d["open_actions"]
    lines = []
    for a in actions[:4]:
        who = f", {a['owner']}" if a["owner"] else ""
        due = f", due {a['due']}" if a["due"] else ""
        lines.append(f"•  {_clip(a['name'], 70)} ({a['state'].lower()}{who}{due}){' OVERDUE' if a['overdue'] else ''}")
    if len(actions) > 4:
        lines.append(f"•  and {len(actions) - 4} more")
    _text(s, "\n".join(lines) or "None open", x, y + 0.3, 7.9, 1.1, 13, "183E39")
    y += 1.5
    _text(s, "Risks and dependencies", x, y, 7.9, 0.3, 13, A3, True)
    deps = [f"•  {_clip(dep['name'], 70)} ({dep['status'].lower()}, {dep['owner'] or 'no owner'})" for dep in d["dependencies"][:3]]
    if d["health_reasons"] and d["suggested_health"] != d["health"]:
        deps.append("•  " + _clip(f"Health looks {d['suggested_health'].lower()}: {'; '.join(d['health_reasons'][:2])}", 120))
    _text(s, "\n".join(deps) or "None open", x, y + 0.3, 7.9, 0.9, 13, "183E39")
    return s


def architecture_slide(prs, arch: dict, meta: str):
    s = _new_slide(prs)
    _header(s, "Design", f"Architecture: {arch.get('name', '')}")
    groups = arch["blueprint"]["groups"]
    col_w = 12.4 / max(1, len(groups))
    pos = {}
    for i, g in enumerate(groups):
        _text(s, g["name"], 0.45 + i * col_w, 1.6, col_w - 0.1, 0.35, 12, A1, True)
    counters: dict[str, int] = {}
    for n in arch["nodes"]:
        gi = next((i for i, g in enumerate(groups) if g["id"] == n.get("group")), 0)
        j = counters.get(n.get("group", ""), 0)
        counters[n.get("group", "")] = j + 1
        x, y = 0.45 + gi * col_w, 2.05 + j * 0.95
        pos[n["id"]] = (x, y, col_w - 0.3, 0.7)
    for e in arch["edges"]:
        if e["from"] in pos and e["to"] in pos:
            x1, y1, w1, h1 = pos[e["from"]]
            x2, y2, _, h2 = pos[e["to"]]
            conn = s.shapes.add_connector(1, Inches(x1 + w1), Inches(y1 + h1 / 2), Inches(x2), Inches(y2 + h2 / 2))
            conn.line.color.rgb = _rgb("548F83")
            conn.line.width = Pt(1.5)
    for n in arch["nodes"]:
        x, y, w, h = pos[n["id"]]
        box = _rect(s, x, y, w, h, "DDF1E8" if n.get("status") == "Confirmed" else "FFFFFF")
        box.line.color.rgb = _rgb("C08B32" if n.get("status") == "To confirm" else "6EA898")
        box.line.width = Pt(1.2)
        _text(s, f"{n['name']}\n{n.get('status', '')}", x + 0.05, y + 0.03, w - 0.1, h - 0.06, 11, DK1, anchor=MSO_ANCHOR.MIDDLE)
    _text(s, f"Revision {arch.get('rev', 1)}  ·  {arch.get('status', 'Draft')}  ·  {arch.get('environment', 'Design')}", 0.45, 6.55, 12, 0.3, 11, MUTED)


def build_deck(title: str, period: str, structure: dict, ctx: dict | None = None, architectures: list[dict] | None = None, details: list[dict] | None = None) -> bytes:
    with _build_lock:
        _use_brand()
        return _build_deck(title, period, structure, ctx, architectures, details)


def _build_deck(title: str, period: str, structure: dict, ctx: dict | None, architectures: list[dict] | None, details: list[dict] | None) -> bytes:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    meta = f"{title}  ·  {period}"
    cover(prs, structure.get("headline") or title, period)
    if ctx:
        glance_slide(prs, ctx, meta)
    for section in structure.get("sections", []):
        warm = section["title"].lower().startswith(("decision", "risk"))
        bullet_slides(prs, section["title"], section["lines"], meta, warm=warm)
    for detail in details or []:
        case_slide(prs, detail, meta)
    for arch in architectures or []:
        architecture_slide(prs, arch, meta)
    total = len(prs.slides)
    for i, slide in enumerate(prs.slides, start=1):
        if i > 1:
            _footer(slide, meta, i, total)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def build_architecture_deck(arch: dict) -> bytes:
    with _build_lock:
        _use_brand()
        return _build_architecture_deck(arch)


def _build_architecture_deck(arch: dict) -> bytes:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    architecture_slide(prs, arch, arch.get("name", ""))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
