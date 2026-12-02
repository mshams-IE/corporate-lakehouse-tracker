"""Plain text from uploads used by Copilot: .txt .md .vtt .eml .docx."""

import io
import re
import zipfile
from email import policy
from email.parser import BytesParser
from xml.etree import ElementTree

MAX_BYTES = 5 * 1024 * 1024
ALLOWED = (".txt", ".md", ".vtt", ".eml", ".docx")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class UnsupportedFile(ValueError):
    pass


def _docx(raw: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 50 * 1024 * 1024:
                raise UnsupportedFile("The document is too large to read")
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise UnsupportedFile("Could not read this Word document") from exc
    paragraphs = []
    for p in root.iter(f"{W}p"):
        text = "".join(t.text or "" for t in p.iter(f"{W}t"))
        if text.strip():
            paragraphs.append(text)
    return "\n".join(paragraphs)


def _eml(raw: bytes) -> str:
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    head = "\n".join(f"{k}: {msg[k]}" for k in ("From", "To", "Date", "Subject") if msg[k])
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    if body and body.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
    return f"{head}\n\n{text}".strip()


def extract_text(filename: str, raw: bytes) -> str:
    name = (filename or "").lower()
    if len(raw) > MAX_BYTES:
        raise UnsupportedFile("Files can be at most 5 MB")
    if not name.endswith(ALLOWED):
        raise UnsupportedFile(f"{filename or 'This file'} is not supported. Use .txt, .md, .vtt, .eml or .docx")
    if name.endswith(".docx"):
        return _docx(raw)
    if name.endswith(".eml"):
        return _eml(raw)
    return raw.decode("utf-8", errors="replace")
