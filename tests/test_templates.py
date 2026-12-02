import io
import zipfile

from openpyxl import load_workbook
from pptx import Presentation

from app.services import template_fill as tf

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def upload(client, filename, raw, name="", mime=PPTX):
    return client.post("/api/report-templates", files={"file": (filename, raw, mime)}, data={"name": name})


def zipped(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
    return buf.getvalue()


def test_manager_uploads_lists_downloads_and_deletes(demo):
    res = upload(demo, "weekly.pptx", tf.sample_pptx(), "Weekly deck")
    assert res.status_code == 200, res.text
    t = res.json()
    assert t["kind"] == "pptx" and t["slot_count"] >= 3 and t["name"] == "Weekly deck"
    assert "content" not in t
    assert upload(demo, "x.xlsx", tf.sample_xlsx(), "Weekly sheet", XLSX).status_code == 200
    listed = demo.get("/api/report-templates").json()
    assert [x["name"] for x in listed] == ["Weekly deck", "Weekly sheet"]
    dl = demo.get(f"/api/report-templates/{t['id']}/download")
    assert dl.status_code == 200 and Presentation(io.BytesIO(dl.content)).slides
    assert upload(demo, "again.pptx", tf.sample_pptx(), "Weekly deck").status_code == 409
    assert any("Uploaded report template 'Weekly deck'" in a["what"] for a in demo.get("/api/audit").json())
    assert demo.delete(f"/api/report-templates/{t['id']}").status_code == 200
    assert len(demo.get("/api/report-templates").json()) == 1
    assert demo.delete(f"/api/report-templates/{t['id']}").status_code == 404
    assert any("Deleted report template" in a["what"] for a in demo.get("/api/audit").json())


def test_template_roles(demo, as_user):
    t = upload(demo, "w.pptx", tf.sample_pptx(), "Deck").json()
    for perm in ("R", "RW"):
        c = as_user("someone", perm=perm)
        assert c.get("/api/report-templates").status_code == 200
        assert upload(c, "n.pptx", tf.sample_pptx(), "Mine").status_code == 403
        assert c.delete(f"/api/report-templates/{t['id']}").status_code == 403


def test_upload_rejections(demo):
    cases = {
        "macro.pptm": tf.sample_pptx(),
        "legacy.xls": b"\xd0\xcf\x11\xe0 old",
        "notes.txt": b"hello",
        "fake.pptx": b"MZ not a zip at all",
        "empty.pptx": b"",
        "broken.xlsx": b"PK\x03\x04 truncated",
    }
    for filename, raw in cases.items():
        res = upload(demo, filename, raw, filename)
        assert res.status_code == 400, (filename, res.text)
    macro = zipped({"[Content_Types].xml": b"<Types/>", "ppt/vbaProject.bin": b"x"})
    assert upload(demo, "m.pptx", macro, "m").status_code == 400
    flagged = zipped({"[Content_Types].xml": b'<Types><Override ContentType="application/vnd.ms-excel.sheet.macroEnabled.main+xml"/></Types>'})
    assert upload(demo, "f.xlsx", flagged, "f").status_code == 400
    traversal = zipped({"[Content_Types].xml": b"<Types/>", "../evil.xml": b"x"})
    assert "unsafe" in upload(demo, "t.pptx", traversal, "t").json()["detail"]


def test_oversize_and_zip_bomb_are_rejected(demo, monkeypatch):
    assert "larger" in upload(demo, "big.pptx", b"PK\x03\x04" + b"0" * (tf.MAX_TEMPLATE_BYTES + 10), "big").json()["detail"]
    bomb = zipped({"[Content_Types].xml": b"<Types/>", "ppt/big.xml": b"0" * 50_000})
    monkeypatch.setattr(tf, "MAX_UNCOMPRESSED", 10_000)
    assert "unreasonable" in upload(demo, "bomb.pptx", bomb, "bomb").json()["detail"]
    monkeypatch.setattr(tf, "MAX_ZIP_ENTRIES", 1)
    many = zipped({"[Content_Types].xml": b"<Types/>", "a.xml": b"1"})
    assert "too many" in upload(demo, "many.pptx", many, "many").json()["detail"]


def test_template_without_fillable_slots_is_rejected(demo):
    from pptx import Presentation as P

    prs = P()
    prs.slides.add_slide(prs.slide_layouts[6])
    buf = io.BytesIO()
    prs.save(buf)
    assert "No fillable" in upload(demo, "blank.pptx", buf.getvalue(), "blank").json()["detail"]


def test_pptx_inspect_and_apply_keeps_formatting_and_grows_tables():
    raw = tf.sample_pptx()
    info = tf.inspect_pptx(raw)
    title = next(s for s in info["slots"] if s["current"] == "Weekly progress")
    body = next(s for s in info["slots"] if s["current"] == "Highlights")
    table = next(s for s in info["slots"] if s["kind"] == "table")
    assert table["header"] == ["Use case", "Stage", "Health"]
    items = tf.validate_items(info, [{"slot": title["id"], "text": "Weekly progress: CRM"}, {"slot": body["id"], "text": "One\nTwo\nThree"}, {"slot": table["id"], "rows": [["A", "Build", "Green"], ["B", "Design", "Amber"], ["C", "Live"]]}])
    out = tf.apply_pptx(raw, items)
    deck = Presentation(io.BytesIO(out))
    first, second = deck.slides
    assert first.shapes.title.text == "Weekly progress: CRM"
    body_shape = next(s for s in first.shapes if s.shape_id == int(body["id"].split(":")[1][2:]))
    assert [p.text for p in body_shape.text_frame.paragraphs] == ["One", "Two", "Three"]
    grid = next(s for s in second.shapes if getattr(s, "has_table", False) and s.has_table).table
    assert [[c.text for c in r.cells] for r in grid.rows] == [["Use case", "Stage", "Health"], ["A", "Build", "Green"], ["B", "Design", "Amber"], ["C", "Live", ""]]
    assert tf.inspect_pptx(raw)["slot_count"] == info["slot_count"]


def test_pptx_repeat_slide_clones_per_case():
    raw = tf.sample_pptx()
    info = tf.inspect_pptx(raw)
    title = next(s for s in info["slots"] if s["slide"] == 2 and s["kind"] == "text")
    out = tf.apply_pptx(raw, [], [{"slide": 2, "cases": [[{"slot": title["id"], "text": "Case one"}], [{"slot": title["id"], "text": "Case two"}], [{"slot": title["id"], "text": "Case three"}]]}])
    titles = [s.shapes.title.text for s in Presentation(io.BytesIO(out)).slides]
    assert titles == ["Weekly progress", "Case one", "Case two", "Case three"]


def test_xlsx_inspect_and_apply_never_touch_formulas_and_escape_text():
    raw = tf.sample_xlsx()
    info = tf.inspect_xlsx(raw)
    ids = {s["id"] for s in info["slots"]}
    assert {"Status!B1", "Status!B2", "Status!A4:table"} <= ids
    assert not any("E1" in i for i in ids)
    items = tf.validate_items(info, [{"slot": "Status!B1", "text": "2026-01-05 to 2026-01-11"}, {"slot": "Status!B2", "text": "=HYPERLINK(\"http://evil\")"}, {"slot": "Status!A4:table", "rows": [["A", "Build", "Green"], ["B", "Design", "-5"], ["C", "Live", "42"]]}])
    out = tf.apply_xlsx(raw, items, info)
    ws = load_workbook(io.BytesIO(out))["Status"]
    assert ws["B1"].value == "2026-01-05 to 2026-01-11"
    assert ws["B2"].value.startswith("'=")
    assert [ws.cell(r, 1).value for r in range(5, 8)] == ["A", "B", "C"]
    assert ws["C6"].value == -5 and ws["C7"].value == 42
    assert ws["E1"].value == "=1+1"
    forged = tf.validate_items(info, [{"slot": "Status!B1", "text": "x"}])
    forged[0]["slot"] = "Status!E1"
    assert load_workbook(io.BytesIO(tf.apply_xlsx(raw, forged, info)))["Status"]["E1"].value == "=1+1"


def test_validate_items_rejects_unknown_slots_and_oversize():
    info = tf.inspect_xlsx(tf.sample_xlsx())
    for bad in (
        [{"slot": "Status!Z99", "text": "x"}],
        [{"slot": "Status!B1", "text": "x" * 400}],
        [{"slot": "Status!B1", "text": "a"}, {"slot": "Status!B1", "text": "b"}],
        [{"slot": "Status!A4:table", "rows": [["x"]] * 301}],
        [{"slot": "Status!A4:table", "rows": "nope"}],
    ):
        try:
            tf.validate_items(info, bad)
        except tf.TemplateError:
            continue
        raise AssertionError(f"accepted {bad}")
