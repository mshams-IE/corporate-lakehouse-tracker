"""Colours, labels and logos of the active brand for server-made outputs (SteerCo deck, weekly digest)."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

from app.services.branding import active_theme

ASSETS = Path(__file__).resolve().parents[1] / "reports" / "assets"
STATIC = Path(__file__).resolve().parents[1] / "static"
KNOWN = {
    "/cloudera.png": ASSETS / "cloudera.png",
    "/brand/cloudera-logo.png": ASSETS / "cloudera-logo.png",
    "/brand/zephyra-logo.png": ASSETS / "zephyra-logo.png",
}


def _rgb(hex_: str) -> tuple[int, int, int]:
    h = hex_.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(rgb: tuple[float, float, float]) -> str:
    return "".join(f"{max(0, min(255, round(v))):02X}" for v in rgb)


def mix(a: str, b: str, t: float) -> str:
    x, y = _rgb(a), _rgb(b)
    return _hex(tuple(x[i] + (y[i] - x[i]) * t for i in range(3)))


def luminance(hex_: str) -> float:
    def ch(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (ch(v) for v in _rgb(hex_))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def ensure_contrast(fg: str, bg: str, minimum: float = 4.5) -> str:
    """Same rule as the web app: darken or lighten until the text is readable."""
    fg = fg.lstrip("#").upper()
    if contrast(fg, bg) >= minimum:
        return fg
    target = "000000" if luminance(bg) > 0.4 else "FFFFFF"
    t = 0.04
    while t <= 1:
        c = mix(fg, target, t)
        if contrast(c, bg) >= minimum:
            return c
        t += 0.04
    return target


def palette(theme: dict[str, Any] | None = None) -> dict[str, str]:
    """Hex colours (no #) for documents, derived from the brand like the web app's tokens."""
    theme = theme or active_theme()
    c = theme["colors"]
    primary, accent, neutral = c["primary"].lstrip("#"), c["accent"].lstrip("#"), c["neutral"].lstrip("#")
    brand = ensure_contrast(primary, "FFFFFF")
    deep = neutral if luminance(neutral) < 0.06 else mix(brand, "000000", 0.45)
    return {
        "brand": brand,
        "primary": primary.upper(),
        "accent": accent.upper(),
        "accent_text": ensure_contrast(accent, "FFFFFF"),
        "deep": deep.upper(),
        "tint": mix(primary, "FFFFFF", 0.92),
        "page": mix(primary, "FFFFFF", 0.96),
        "line": mix(primary, "FFFFFF", 0.8),
        "on_deep": mix(primary, "FFFFFF", 0.65) if contrast(mix(primary, "FFFFFF", 0.65), deep) >= 4.5 else "E6E6E6",
        "on_deep_soft": mix(primary, "FFFFFF", 0.86),
    }


def label(theme: dict[str, Any] | None = None) -> str:
    """Short eyebrow label, e.g. "DATA & AI COE · CORPORATE LAKEHOUSE" or "CLOUDERA"."""
    theme = theme or active_theme()
    return (theme.get("subtitle") or theme["name"]).upper()


def image_bytes(src: str | None) -> io.BytesIO | None:
    """A PNG/JPEG/GIF logo as bytes for python-pptx, from a data URL or a known static path."""
    if not src:
        return None
    if src.startswith("data:image/"):
        head, _, data = src.partition(",")
        if not any(t in head for t in ("png", "jpeg", "gif")):
            return None
        try:
            return io.BytesIO(base64.b64decode(data))
        except ValueError:
            return None
    path = KNOWN.get(src)
    if path is None and src.startswith("/") and ".." not in src:
        candidate = (STATIC / src.lstrip("/")).resolve()
        if candidate.is_file() and STATIC in candidate.parents and candidate.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif"):
            path = candidate
    if path and path.is_file():
        return io.BytesIO(path.read_bytes())
    return None
