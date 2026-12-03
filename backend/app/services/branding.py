"""Reusable brand themes: storage, built-in themes and colour detection from a company website.

Themes live in ``<TRACKER_DATA_DIR>/branding.json`` so they survive a workspace reset or a demo reload.
Two built-in themes always exist: Cloudera (the default) and Zephyra Energy,
a fictitious sample company in the app's original teal look.
"""

from __future__ import annotations

import base64
import colorsys
import ipaddress
import json
import re
import socket
import threading
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.config import get_settings

DEFAULT_THEME_ID = "cloudera"

BUILTIN_THEMES: list[dict[str, Any]] = [
    {
        "id": "cloudera",
        "name": "Cloudera",
        "app_title": "Use Case Command Center",
        "subtitle": "AI use case portfolio",
        "logo": "/brand/cloudera-logo.png",
        "logo_dark": None,
        "powered_by": None,
        "colors": {"primary": "#5555F9", "accent": "#FF550D", "neutral": "#120046"},
        "website": "https://www.cloudera.com",
        "builtin": True,
    },
    {
        "id": "zephyra",
        "name": "Zephyra Energy",
        "app_title": "Use Case Command Center",
        "subtitle": "Data & AI COE · Corporate Lakehouse",
        "logo": "/brand/zephyra-logo.png",
        "logo_dark": None,
        "powered_by": {"name": "Cloudera", "logo": "/cloudera.png"},
        "colors": {"primary": "#087563", "accent": "#FF5500", "neutral": "#06453F"},
        "website": None,
        "builtin": True,
    },
]

_lock = threading.Lock()


def _path() -> Path:
    data = get_settings().tracker_data_dir
    data.mkdir(parents=True, exist_ok=True)
    return data / "branding.json"


def _read() -> dict[str, Any]:
    try:
        raw = json.loads(_path().read_text("utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, ValueError):
        pass
    return {}


def _write(data: dict[str, Any]) -> None:
    path = _path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path)


def get_state() -> dict[str, Any]:
    """All themes (built-ins first) and the active theme id."""
    raw = _read()
    custom = [t for t in raw.get("themes", []) if isinstance(t, dict) and t.get("id") not in {b["id"] for b in BUILTIN_THEMES}]
    themes = [dict(t) for t in BUILTIN_THEMES] + custom
    active = raw.get("active_id") or DEFAULT_THEME_ID
    if active not in {t["id"] for t in themes}:
        active = DEFAULT_THEME_ID
    return {"active_id": active, "default_id": DEFAULT_THEME_ID, "themes": themes}


def active_theme() -> dict[str, Any]:
    state = get_state()
    return next(t for t in state["themes"] if t["id"] == state["active_id"])


def save_theme(theme: dict[str, Any]) -> dict[str, Any]:
    if theme["id"] in {b["id"] for b in BUILTIN_THEMES}:
        raise ValueError("Built-in themes cannot be changed. Duplicate it to make your own.")
    with _lock:
        raw = _read()
        themes = [t for t in raw.get("themes", []) if isinstance(t, dict) and t.get("id") != theme["id"]]
        if len(themes) >= 50:
            raise ValueError("You can keep up to 50 themes. Delete one first.")
        themes.append({**theme, "builtin": False})
        raw["themes"] = themes
        _write(raw)
    return get_state()


def delete_theme(theme_id: str) -> dict[str, Any]:
    if theme_id in {b["id"] for b in BUILTIN_THEMES}:
        raise ValueError("Built-in themes cannot be deleted.")
    with _lock:
        raw = _read()
        before = len(raw.get("themes", []))
        raw["themes"] = [t for t in raw.get("themes", []) if t.get("id") != theme_id]
        if len(raw["themes"]) == before:
            raise KeyError(theme_id)
        if raw.get("active_id") == theme_id:
            raw["active_id"] = DEFAULT_THEME_ID
        _write(raw)
    return get_state()


def set_active(theme_id: str) -> dict[str, Any]:
    if theme_id not in {t["id"] for t in get_state()["themes"]}:
        raise KeyError(theme_id)
    with _lock:
        raw = _read()
        raw["active_id"] = theme_id
        _write(raw)
    return get_state()


# ---------------------------------------------------------------- colour detection from a website

MAX_PAGE = 2_000_000
MAX_CSS_TOTAL = 4_000_000
MAX_LOGO = 600_000
UA = "Mozilla/5.0 (compatible; UseCaseCommandCenter-BrandSetup/1.0)"

_HEX = re.compile(r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b")
_RGB = re.compile(r"rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})(?:[\s,/]+([\d.]+%?))?\s*\)")
_DECL = re.compile(r"([-\w]+)\s*:\s*([^;{}]{1,300})")
_BRAND_NAME = re.compile(r"brand|primary|accent|main|theme|highlight|secondary|cta", re.I)


class FetchError(Exception):
    pass


def _check_host(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise FetchError("Enter a full website address, for example https://www.example.com")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise FetchError(f"Cannot find {parsed.hostname}. This network may not reach the internet.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise FetchError("Only public websites can be read.")


def _to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def parse_colors(text: str) -> list[tuple[str, float]]:
    """Every opaque colour value in a CSS fragment, as (hex, alpha)."""
    out: list[tuple[str, float]] = []
    for m in _HEX.finditer(text):
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        alpha = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        out.append(("#" + h[:6].upper(), alpha))
    for m in _RGB.finditer(text):
        a = m.group(4)
        alpha = 1.0
        if a:
            alpha = float(a[:-1]) / 100 if a.endswith("%") else float(a)
        out.append((_to_hex(int(m.group(1)), int(m.group(2)), int(m.group(3))), alpha))
    return out


def score_css(css: str, scores: dict[str, float], sources: dict[str, set[str]], weight: float = 1.0) -> None:
    for prop, value in _DECL.findall(css):
        prop = prop.lower()
        if prop.startswith("--"):
            w = 6.0 if _BRAND_NAME.search(prop) else 1.0
            src = "brand variable" if w > 1 else "stylesheet"
        elif prop in ("background", "background-color"):
            w, src = 2.0, "stylesheet"
        elif prop in ("color", "fill", "stroke") or prop.endswith("-color"):
            w, src = 1.0, "stylesheet"
        else:
            continue
        for hex_, alpha in parse_colors(value):
            if alpha < 0.6:
                continue
            scores[hex_] += w * weight
            sources[hex_].add(src)


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self._in_title = False
        self._in_style = False
        self.styles: list[str] = []
        self.inline: list[str] = []
        self.stylesheets: list[str] = []
        self.icons: list[tuple[int, str]] = []
        self.logos: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if a.get("style"):
            self.inline.append(a["style"])
        if tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key:
                self.meta[key] = a.get("content", "")
        elif tag == "title":
            self._in_title = True
        elif tag == "style":
            self._in_style = True
        elif tag == "link":
            rel = a.get("rel", "").lower()
            href = a.get("href", "")
            if not href:
                return
            if "stylesheet" in rel:
                self.stylesheets.append(href)
            elif "apple-touch-icon" in rel:
                self.icons.append((3, href))
            elif "mask-icon" in rel:
                self.icons.append((1, href))
            elif "icon" in rel:
                self.icons.append((2 if href.lower().endswith((".svg", ".png")) else 0, href))
        elif tag == "img":
            hay = " ".join([a.get("src", ""), a.get("alt", ""), a.get("class", ""), a.get("id", "")]).lower()
            if "logo" in hay and a.get("src") and not a["src"].startswith("data:image/gif"):
                self.logos.append(a["src"])

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._in_style:
            self.styles.append(data)


def _is_grey(hex_: str) -> bool:
    r, g, b = (int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5))
    _h, l, s = colorsys.rgb_to_hls(r, g, b)
    return s < 0.18 or l > 0.95 or l < 0.04


def _company_name(parser: _PageParser, host: str) -> str:
    name = parser.meta.get("og:site_name") or parser.meta.get("application-name") or ""
    if not name and parser.title:
        parts = re.split(r"\s+[|\-–—:·]\s+", parser.title.strip())
        name = min(parts, key=len) if parts else ""
    if not name:
        name = host.removeprefix("www.").split(".")[0].title()
    return name.strip()[:80]


def _data_url(content: bytes, ctype: str) -> str | None:
    ctype = ctype.split(";")[0].strip().lower()
    if ctype not in ("image/png", "image/svg+xml", "image/webp", "image/jpeg", "image/gif", "image/x-icon", "image/vnd.microsoft.icon"):
        return None
    if ctype in ("image/x-icon", "image/vnd.microsoft.icon"):
        return None
    return f"data:{ctype};base64,{base64.b64encode(content).decode()}"


def extract_from_website(url: str, client: httpx.Client | None = None) -> dict[str, Any]:
    """Read a public website and rank the colours it uses. Network errors raise FetchError."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    _check_host(url)

    def on_request(request: httpx.Request) -> None:
        _check_host(str(request.url))

    own = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(10.0, connect=6.0), follow_redirects=True, headers={"User-Agent": UA, "Accept": "text/html,*/*"}, event_hooks={"request": [on_request]})
    try:
        try:
            resp = client.get(url)
        except httpx.HTTPError as exc:
            raise FetchError(f"Could not reach {urlparse(url).hostname}. Corporate networks often block this; upload the logo instead.") from exc
        if resp.status_code >= 400:
            raise FetchError(f"The website answered {resp.status_code}. Try the home page, or upload the logo instead.")
        html = resp.text[:MAX_PAGE]
        base = str(resp.url)
        parser = _PageParser()
        try:
            parser.feed(html)
        except Exception:  # noqa: BLE001 - malformed HTML still gives partial results
            pass

        scores: dict[str, float] = defaultdict(float)
        sources: dict[str, set[str]] = defaultdict(set)
        theme_color = None
        for key in ("theme-color", "msapplication-tilecolor"):
            for hex_, _a in parse_colors(parser.meta.get(key, "")):
                theme_color = theme_color or hex_
                scores[hex_] += 40
                sources[hex_].add("theme colour")
        for css in parser.styles:
            score_css(css, scores, sources)
        for style in parser.inline:
            score_css(style, scores, sources, weight=0.5)
        total = 0
        sheets_read = 0
        for href in parser.stylesheets[:8]:
            if total >= MAX_CSS_TOTAL:
                break
            try:
                css_resp = client.get(urljoin(base, href))
            except httpx.HTTPError:
                continue
            if css_resp.status_code >= 400:
                continue
            css = css_resp.text[: MAX_CSS_TOTAL - total]
            total += len(css)
            sheets_read += 1
            score_css(css, scores, sources)

        logo = None
        logo_url = None
        candidates = [*parser.logos[:3], *[h for _p, h in sorted(parser.icons, key=lambda x: -x[0])][:2]]
        for cand in candidates:
            target = urljoin(base, cand)
            try:
                img = client.get(target)
            except httpx.HTTPError:
                continue
            if img.status_code >= 400 or len(img.content) > MAX_LOGO:
                continue
            logo = _data_url(img.content, img.headers.get("content-type", ""))
            if logo:
                logo_url = target
                break

        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        colors = [{"hex": h, "weight": round(w, 1), "sources": sorted(sources[h]), "grey": _is_grey(h)} for h, w in ranked[:40]]
        host = urlparse(base).hostname or ""
        return {
            "url": base,
            "name": _company_name(parser, host),
            "theme_color": theme_color,
            "colors": colors,
            "logo": logo,
            "logo_url": logo_url,
            "stylesheets_read": sheets_read,
        }
    finally:
        if own:
            client.close()
