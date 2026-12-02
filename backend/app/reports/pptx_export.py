"""Minimal SteerCo PowerPoint export (python-pptx)."""

import io

from pptx import Presentation
from pptx.util import Inches, Pt


def build_steerco_pptx(title: str, subtitle: str, slides: list[dict]) -> bytes:
    prs = Presentation()
    title_slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = title_slide.shapes.add_textbox(Inches(0.5), Inches(1), Inches(9), Inches(2))
    tf = box.text_frame
    tf.text = title
    tf.paragraphs[0].font.size = Pt(32)
    sub = title_slide.shapes.add_textbox(Inches(0.5), Inches(2.5), Inches(9), Inches(1))
    sub.text_frame.text = subtitle
    for sl in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        hdr = slide.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(9), Inches(0.8))
        hdr.text_frame.text = sl.get("title", "")
        body = slide.shapes.add_textbox(Inches(0.5), Inches(1.2), Inches(9), Inches(5))
        lines = []
        for p in sl.get("points", []):
            lines.append(f"• {p.get('label', '')}: {p.get('detail', '')}")
        if sl.get("body"):
            lines.append(sl["body"])
        body.text_frame.text = "\n".join(lines) or sl.get("kind", "")
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()