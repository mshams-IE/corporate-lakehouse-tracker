"""Read PowerPoint and Excel templates as-is: find the places that can hold content, then write content into a copy.

Template text is data. Nothing in a template is ever executed, and formulas are never touched.
"""

import copy
import io
import re
import zipfile

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn
from pptx.text.text import _Paragraph

from app.services.excel_io import safe_cell

MAX_TEMPLATE_BYTES = 10 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
MAX_UNCOMPRESSED = 200 * 1024 * 1024
MAX_SLOTS = 150
MAX_SLIDES = 60
MAX_SHEETS = 20
MAX_TEXT = 1200
MAX_CELL_TEXT = 300
MAX_PARAGRAPH_LINES = 12
MAX_TABLE_ROWS = {"pptx": 25, "xlsx": 300}
MAX_SCAN_ROWS, MAX_SCAN_COLS = 400, 40
CURRENT_PREVIEW = 300
KINDS = {".pptx": "pptx", ".xlsx": "xlsx"}
MEDIA = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
_FORMULA_START = ("=", "+", "-", "@")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


class TemplateError(ValueError):
    """The uploaded file is not an acceptable template."""


def validate_upload(filename: str, raw: bytes) -> tuple[str, dict]:
    """Return (kind, inspection) for an acceptable template, or raise TemplateError."""
    name = (filename or "").lower()
    ext = next((e for e in (".pptm", ".xlsm", ".xltm", ".potm", ".ppt", ".xls") if name.endswith(e)), None)
    if ext in (".pptm", ".xlsm", ".xltm", ".potm"):
        raise TemplateError("Macro-enabled files are not accepted. Save the template as .pptx or .xlsx without macros.")
    if ext:
        raise TemplateError("Old Office formats are not supported. Save the file as .pptx or .xlsx.")
    kind = next((k for e, k in KINDS.items() if name.endswith(e)), None)
    if not kind:
        raise TemplateError("Upload a PowerPoint (.pptx) or Excel (.xlsx) template.")
    if not raw:
        raise TemplateError("The file is empty.")
    if len(raw) > MAX_TEMPLATE_BYTES:
        raise TemplateError(f"The template is larger than {MAX_TEMPLATE_BYTES // (1024 * 1024)} MB.")
    if not raw.startswith(b"PK\x03\x04"):
        raise TemplateError("The file content is not an Office document, whatever its extension says.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos = z.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise TemplateError("The template contains too many parts.")
            if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
                raise TemplateError("The template expands to an unreasonable size.")
            names = [i.filename for i in infos]
            if any(n.startswith("/") or ".." in n.split("/") for n in names):
                raise TemplateError("The template contains unsafe file paths.")
            if any("vbaproject" in n.lower() for n in names):
                raise TemplateError("Templates containing macros are not accepted.")
            if b"macroEnabled" in z.read("[Content_Types].xml"):
                raise TemplateError("Macro-enabled templates are not accepted.")
    except zipfile.BadZipFile as exc:
        raise TemplateError("The file is not a valid Office document.") from exc
    except KeyError as exc:
        raise TemplateError("The file is not a valid Office document.") from exc
    try:
        info = inspect(kind, raw)
    except TemplateError:
        raise
    except Exception as exc:  # noqa: BLE001 - any parser failure means the file is unusable
        raise TemplateError(f"The file could not be opened as a {kind.upper()} document.") from exc
    if not info["slots"]:
        raise TemplateError("No fillable text, table or labelled cell was found in this template.")
    return kind, info


def inspect(kind: str, raw: bytes) -> dict:
    return inspect_pptx(raw) if kind == "pptx" else inspect_xlsx(raw)


def _clip(text: str, limit: int = CURRENT_PREVIEW) -> str:
    text = text.replace("\r", " ").replace("\v", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _walk(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk(shape.shapes)
        else:
            yield shape


def _para_has_field(par) -> bool:
    return par._p.find(qn("a:fld")) is not None


def _para_text(par) -> str:
    return "".join(t.text or "" for t in par._p.iter(qn("a:t")))


def _font_size(par) -> int | None:
    for run in par.runs:
        if run.font.size:
            return round(run.font.size.pt)
    return None


# ---------------------------------------------------------------- PowerPoint inspection


def inspect_pptx(raw: bytes) -> dict:
    prs = Presentation(io.BytesIO(raw))
    slides, slots = [], []
    for n, slide in enumerate(prs.slides, start=1):
        if n > MAX_SLIDES:
            break
        notes = slide.notes_slide.notes_text_frame.text.strip() if slide.has_notes_slide and slide.notes_slide.notes_text_frame else ""
        entry = {"index": n, "layout": slide.slide_layout.name, "notes": _clip(notes, 400), "slots": []}
        for shape in _walk(slide.shapes):
            if len(slots) >= MAX_SLOTS:
                break
            if shape.has_text_frame:
                role = "placeholder" if shape.is_placeholder else "text box"
                if shape.is_placeholder:
                    try:
                        role = str(shape.placeholder_format.type).split(".")[-1].split(" ")[0].lower()
                    except Exception:  # noqa: BLE001
                        role = "placeholder"
                pars = shape.text_frame.paragraphs
                for p_i, par in enumerate(pars):
                    text = _para_text(par)
                    if _para_has_field(par) or (not text.strip() and not (shape.is_placeholder and p_i == 0)):
                        continue
                    if len(slots) >= MAX_SLOTS:
                        break
                    slot = {
                        "id": f"s{n}:sh{shape.shape_id}:p{p_i}",
                        "kind": "text",
                        "where": f"Slide {n}, {shape.name}",
                        "hint": role,
                        "current": _clip(text),
                        "font_size": _font_size(par),
                        "slide": n,
                    }
                    entry["slots"].append(slot)
                    slots.append(slot)
            elif getattr(shape, "has_table", False) and shape.has_table:
                table = shape.table
                rows = list(table.rows)
                header = [_clip(c.text, 80) for c in rows[0].cells] if rows else []
                data = [[_clip(c.text, 80) for c in r.cells] for r in rows[1:4]]
                slot = {
                    "id": f"s{n}:sh{shape.shape_id}:table",
                    "kind": "table",
                    "where": f"Slide {n}, {shape.name}",
                    "hint": "table",
                    "header": header,
                    "current": f"{max(0, len(rows) - 1)} data rows",
                    "sample_rows": data,
                    "columns": len(table.columns),
                    "slide": n,
                }
                entry["slots"].append(slot)
                slots.append(slot)
        slides.append(entry)
    return {"kind": "pptx", "slides": slides, "slots": slots, "slot_count": len(slots)}


# ---------------------------------------------------------------- Excel inspection


def _is_text(cell) -> bool:
    return not isinstance(cell, MergedCell) and cell.data_type == "s" and isinstance(cell.value, str) and bool(cell.value.strip())


def _is_formula(cell) -> bool:
    return not isinstance(cell, MergedCell) and cell.data_type == "f"


def _writable(cell) -> bool:
    return not isinstance(cell, MergedCell) and not _is_formula(cell)


def inspect_xlsx(raw: bytes) -> dict:
    wb = load_workbook(io.BytesIO(raw), keep_vba=False)
    sheets, slots = [], []
    for ws in wb.worksheets[:MAX_SHEETS]:
        entry = {"name": ws.title, "slots": [], "merged": [str(r) for r in list(ws.merged_cells.ranges)[:20]]}
        max_row, max_col = min(ws.max_row or 1, MAX_SCAN_ROWS), min(ws.max_column or 1, MAX_SCAN_COLS)
        claimed: set[tuple[int, int]] = set()
        for r in range(1, max_row + 1):
            c = 1
            while c <= max_col:
                cell = ws.cell(r, c)
                if (r, c) in claimed or not _is_text(cell):
                    c += 1
                    continue
                run = [c]
                while c + len(run) <= max_col and _is_text(ws.cell(r, c + len(run))) and (r, c + len(run)) not in claimed:
                    run.append(c + len(run))
                texts = [str(ws.cell(r, k).value).strip() for k in run]
                if len(run) >= 2 and not any(t.endswith(":") for t in texts):
                    data_rows = 0
                    rr = r + 1
                    while rr <= max_row and any(ws.cell(rr, k).value not in (None, "") for k in run):
                        data_rows += 1
                        rr += 1
                    for row in range(r, r + data_rows + 1):
                        for k in run:
                            claimed.add((row, k))
                    sample = [[_clip(str(ws.cell(r + 1 + i, k).value or ""), 80) for k in run] for i in range(min(3, data_rows))]
                    slot = {
                        "id": f"{ws.title}!{ws.cell(r, run[0]).coordinate}:table",
                        "kind": "table",
                        "where": f"Sheet {ws.title}, row {r}",
                        "hint": "table",
                        "header": [_clip(t, 80) for t in texts],
                        "current": f"{data_rows} data rows",
                        "sample_rows": sample,
                        "columns": len(run),
                        "sheet": ws.title,
                    }
                    if len(slots) < MAX_SLOTS:
                        entry["slots"].append(slot)
                        slots.append(slot)
                    c += len(run)
                    continue
                c += 1
        for r in range(1, max_row + 1):
            for c in range(1, min(max_col + 1, MAX_SCAN_COLS + 1)):
                label = ws.cell(r, c)
                target = ws.cell(r, c + 1)
                if (r, c) in claimed or (r, c + 1) in claimed or not _is_text(label) or len(str(label.value)) > 120:
                    continue
                if not _writable(target) or (target.value is not None and not isinstance(target.value, (str, int, float))):
                    continue
                if len(slots) >= MAX_SLOTS:
                    break
                slot = {
                    "id": f"{ws.title}!{target.coordinate}",
                    "kind": "cell",
                    "where": f"Sheet {ws.title}, {target.coordinate}",
                    "hint": "value cell",
                    "label": _clip(str(label.value), 120),
                    "current": _clip("" if target.value is None else str(target.value)),
                    "sheet": ws.title,
                }
                entry["slots"].append(slot)
                slots.append(slot)
        sheets.append(entry)
    return {"kind": "xlsx", "sheets": sheets, "slots": slots, "slot_count": len(slots)}


# ---------------------------------------------------------------- plan validation


def validate_items(info: dict, items: list[dict]) -> list[dict]:
    """Return a cleaned list of {slot, text|rows}, or raise TemplateError on unknown slots or oversize content."""
    by_id = {s["id"]: s for s in info["slots"]}
    kind = info["kind"]
    cleaned: list[dict] = []
    seen: set[str] = set()
    for item in items:
        slot = by_id.get(item.get("slot", ""))
        if not slot:
            raise TemplateError(f"Unknown template slot '{item.get('slot', '')}'.")
        if slot["id"] in seen:
            raise TemplateError(f"Slot '{slot['id']}' is filled twice.")
        seen.add(slot["id"])
        if slot["kind"] == "table":
            rows = item.get("rows")
            if not isinstance(rows, list):
                raise TemplateError(f"Table '{slot['id']}' needs rows.")
            if len(rows) > MAX_TABLE_ROWS[kind]:
                raise TemplateError(f"Table '{slot['id']}' has more than {MAX_TABLE_ROWS[kind]} rows.")
            fixed = []
            for row in rows:
                if not isinstance(row, list) or any(not isinstance(v, str) or len(v) > MAX_CELL_TEXT for v in row):
                    raise TemplateError(f"Table '{slot['id']}' has an invalid or over-long cell.")
                fixed.append((row + [""] * slot["columns"])[: slot["columns"]])
            cleaned.append({"slot": slot["id"], "rows": fixed})
        else:
            text = item.get("text")
            limit = MAX_TEXT if slot["kind"] == "text" else MAX_CELL_TEXT
            if not isinstance(text, str) or len(text) > limit:
                raise TemplateError(f"Text for '{slot['id']}' is missing or longer than {limit} characters.")
            cleaned.append({"slot": slot["id"], "text": text})
    return cleaned


# ---------------------------------------------------------------- PowerPoint apply


def _set_paragraph_text(par, text: str) -> None:
    """Replace the text but keep the first run's formatting."""
    p = par._p
    runs = p.findall(qn("a:r"))
    for extra in p.findall(qn("a:br")):
        p.remove(extra)
    for extra in runs[1:]:
        p.remove(extra)
    if runs:
        runs[0].find(qn("a:t")).text = text
    else:
        par.add_run().text = text


def _fill_text(shape, par_index: int, text: str) -> None:
    pars = shape.text_frame.paragraphs
    if par_index >= len(pars):
        return
    lines = [ln for ln in text.split("\n")][:MAX_PARAGRAPH_LINES] or [""]
    par = pars[par_index]
    _set_paragraph_text(par, lines[0])
    anchor = par._p
    for line in lines[1:]:
        clone = copy.deepcopy(par._p)
        anchor.addnext(clone)
        anchor = clone
        _set_paragraph_text(_Paragraph(clone, par._parent), line)


def _fill_table(shape, rows: list[list[str]]) -> None:
    tbl = shape.table._tbl
    trs = tbl.findall(qn("a:tr"))
    if len(trs) < 2 and not rows:
        return
    want = len(rows)
    have = len(trs) - 1
    while have < want:
        tbl.append(copy.deepcopy(trs[-1]))
        trs = tbl.findall(qn("a:tr"))
        have += 1
    while have > max(want, 1):
        tbl.remove(trs[-1])
        trs = tbl.findall(qn("a:tr"))
        have -= 1
    table = shape.table
    for r_i, row in enumerate(rows, start=1):
        cells = list(table.rows[r_i].cells)
        for c_i, value in enumerate(row[: len(cells)]):
            if cells[c_i].is_spanned:
                continue
            tf = cells[c_i].text_frame
            for extra in tf.paragraphs[1:]:
                extra._p.getparent().remove(extra._p)
            _set_paragraph_text(tf.paragraphs[0], value)
    if want == 0 and len(trs) > 1:
        for c in table.rows[1].cells:
            if not c.is_spanned:
                _set_paragraph_text(c.text_frame.paragraphs[0], "")


def _find_shape(slide, shape_id: int):
    return next((s for s in _walk(slide.shapes) if s.shape_id == shape_id), None)


def _apply_to_slide(slide, items: list[dict]) -> None:
    for item in items:
        _, shape_part, tail = (item["slot"].split(":", 2) + ["", ""])[:3]
        shape = _find_shape(slide, int(shape_part[2:]))
        if shape is None:
            continue
        if tail == "table" and getattr(shape, "has_table", False) and shape.has_table:
            _fill_table(shape, item["rows"])
        elif tail.startswith("p") and shape.has_text_frame and "text" in item:
            _fill_text(shape, int(tail[1:]), item["text"])


def _clone_slide(prs, source):
    new = prs.slides.add_slide(source.slide_layout)
    for shape in list(new.shapes):
        shape._element.getparent().remove(shape._element)
    rid_map: dict[str, str] = {}
    for rel in source.part.rels.values():
        if "notesSlide" in rel.reltype or "slideLayout" in rel.reltype or rel.is_external:
            continue
        rid_map[rel.rId] = new.part.rels.get_or_add(rel.reltype, rel._target)
    for element in source.shapes._spTree:
        if element.tag.endswith("}nvGrpSpPr") or element.tag.endswith("}grpSpPr"):
            continue
        clone = copy.deepcopy(element)
        for node in clone.iter():
            for attr, value in list(node.attrib.items()):
                if attr.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}") and value in rid_map:
                    node.set(attr, rid_map[value])
        new.shapes._spTree.append(clone)
    return new


def _move_slide(prs, slide, new_index: int) -> None:
    lst = prs.slides._sldIdLst
    ids = list(lst)
    element = next(e for e in ids if prs.part.related_part(e.rId) is slide.part)
    lst.remove(element)
    lst.insert(new_index, element)


def _drop_slide(prs, slide) -> None:
    lst = prs.slides._sldIdLst
    element = next(e for e in list(lst) if prs.part.related_part(e.rId) is slide.part)
    prs.part.drop_rel(element.rId)
    lst.remove(element)


def apply_pptx(raw: bytes, items: list[dict], repeat: list[dict] | None = None) -> bytes:
    """repeat: [{"slide": n, "cases": [items, items, ...]}], one cloned slide per entry in cases."""
    prs = Presentation(io.BytesIO(raw))
    slides = list(prs.slides)
    by_slide: dict[int, list[dict]] = {}
    for item in items:
        by_slide.setdefault(int(item["slot"].split(":")[0][1:]), []).append(item)
    repeating = {int(r["slide"]) for r in repeat or []}
    for n, group in by_slide.items():
        if 1 <= n <= len(slides) and n not in repeating:
            _apply_to_slide(slides[n - 1], group)
    for entry in sorted(repeat or [], key=lambda r: -int(r["slide"])):
        n = int(entry["slide"])
        if not (1 <= n <= len(slides)) or not entry["cases"]:
            continue
        source = slides[n - 1]
        position = n
        for case_items in entry["cases"]:
            clone = _clone_slide(prs, source)
            _apply_to_slide(clone, case_items)
            _move_slide(prs, clone, position)
            position += 1
        _drop_slide(prs, source)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- Excel apply


def _cell_value(text: str):
    if _NUMBER.match(text.strip()):
        number = float(text)
        return int(number) if number.is_integer() and "." not in text else number
    return safe_cell(text) if text[:1] in _FORMULA_START else text


def _split_slot(slot: str) -> tuple[str, str, bool]:
    table = slot.endswith(":table")
    ref = slot[: -len(":table")] if table else slot
    sheet, addr = ref.rsplit("!", 1)
    return sheet, addr, table


def _fill_xlsx_table(ws, addr: str, columns: int, rows: list[list[str]]) -> None:
    head = ws[addr]
    r0, c0 = head.row, head.column
    last = r0
    max_row = min(ws.max_row or r0, r0 + MAX_SCAN_ROWS)
    while last + 1 <= max_row and any(ws.cell(last + 1, c0 + k).value not in (None, "") for k in range(columns)):
        last += 1
    style_row = last if last > r0 else None
    for i, row in enumerate(rows, start=1):
        r = r0 + i
        for k in range(columns):
            cell = ws.cell(r, c0 + k)
            if not _writable(cell):
                continue
            if r > last and style_row:
                src = ws.cell(style_row, c0 + k)
                if src.has_style:
                    cell._style = copy.copy(src._style)
            cell.value = _cell_value(row[k]) if k < len(row) and row[k] != "" else None
    for r in range(r0 + len(rows) + 1, last + 1):
        for k in range(columns):
            cell = ws.cell(r, c0 + k)
            if _writable(cell):
                cell.value = None


def apply_xlsx(raw: bytes, items: list[dict], info: dict) -> bytes:
    wb = load_workbook(io.BytesIO(raw), keep_vba=False)
    columns = {s["id"]: s.get("columns", 1) for s in info["slots"]}
    for item in items:
        sheet, addr, table = _split_slot(item["slot"])
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        if table:
            _fill_xlsx_table(ws, addr, columns.get(item["slot"], 1), item["rows"])
            continue
        cell = ws[addr]
        if not _writable(cell):
            continue
        cell.value = _cell_value(item["text"]) if item["text"] != "" else None
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def apply(kind: str, raw: bytes, items: list[dict], info: dict, repeat: list[dict] | None = None) -> bytes:
    return apply_pptx(raw, items, repeat) if kind == "pptx" else apply_xlsx(raw, items, info)


def sample_pptx() -> bytes:
    """A small deck used by tests and the demo seed: title, a bulleted body and a table."""
    from pptx.util import Inches

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Weekly progress"
    s.placeholders[1].text = "Highlights"
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Use-case status"
    table = s2.shapes.add_table(2, 3, Inches(0.5), Inches(1.8), Inches(9), Inches(1.2)).table
    for i, h in enumerate(("Use case", "Stage", "Health")):
        table.cell(0, i).text = h
    for i, v in enumerate(("Example", "Build", "Green")):
        table.cell(1, i).text = v
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def sample_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Status"
    ws["A1"] = "Period:"
    ws["A2"] = "Headline:"
    ws["A4"] = "Use case"
    ws["B4"] = "Stage"
    ws["C4"] = "Health"
    ws["A5"] = "Example"
    ws["B5"] = "Build"
    ws["C5"] = "Green"
    ws["E1"] = "=1+1"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

