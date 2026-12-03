import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from app.auth import CurrentUser, manager
from app.database import get_db
from app.services import branding
from app.services.audit import log_change

router = APIRouter()

HEX = r"^#[0-9a-fA-F]{6}$"
_LOGO = re.compile(r"^(data:image/(png|jpeg|webp|gif|svg\+xml);base64,[A-Za-z0-9+/=]+|/[\w./-]{1,200})$")
MAX_LOGO_CHARS = 900_000


def _check_logo(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    if len(v) > MAX_LOGO_CHARS:
        raise ValueError("Logo is too large. Use an image under 600 KB.")
    if not _LOGO.match(v) or ".." in v:
        raise ValueError("Logo must be a PNG, JPG, WebP, GIF or SVG image.")
    return v


class Colors(BaseModel):
    primary: str = Field(pattern=HEX)
    accent: str = Field(pattern=HEX)
    neutral: str = Field(pattern=HEX)


class PoweredBy(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    logo: str | None = None

    _logo = field_validator("logo")(_check_logo)


class ThemeIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    app_title: str = Field(min_length=1, max_length=80)
    subtitle: str = Field(default="", max_length=120)
    logo: str | None = None
    logo_dark: str | None = None
    powered_by: PoweredBy | None = None
    colors: Colors
    website: str | None = Field(default=None, max_length=300)

    _logos = field_validator("logo", "logo_dark")(_check_logo)


class ActiveIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)


class ExtractIn(BaseModel):
    url: str = Field(min_length=3, max_length=300)


@router.get("/branding")
def get_branding():
    return branding.get_state()


def _save(theme_id: str, body: ThemeIn, user: CurrentUser, db, activate: bool):
    theme = {"id": theme_id, **body.model_dump()}
    if theme["colors"]:
        theme["colors"] = {k: v.upper() for k, v in theme["colors"].items()}
    try:
        state = branding.save_theme(theme)
        if activate:
            state = branding.set_active(theme_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    log_change(db, user.username, f"Saved brand theme {body.name}", [{"path": f"branding/{theme_id}", "before": None, "after": {"name": body.name, "colors": theme["colors"], "active": activate}}])
    db.commit()
    return state


@router.post("/branding/themes")
def create_theme(body: ThemeIn, activate: bool = False, user: CurrentUser = Depends(manager), db=Depends(get_db)):
    slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:30] or "brand"
    return _save(f"{slug}-{uuid.uuid4().hex[:6]}", body, user, db, activate)


@router.put("/branding/themes/{theme_id}")
def update_theme(theme_id: str, body: ThemeIn, activate: bool = False, user: CurrentUser = Depends(manager), db=Depends(get_db)):
    if theme_id not in {t["id"] for t in branding.get_state()["themes"]}:
        raise HTTPException(404, "Unknown theme")
    return _save(theme_id, body, user, db, activate)


@router.delete("/branding/themes/{theme_id}")
def delete_theme(theme_id: str, user: CurrentUser = Depends(manager), db=Depends(get_db)):
    try:
        state = branding.delete_theme(theme_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown theme") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    log_change(db, user.username, f"Deleted brand theme {theme_id}", [{"path": f"branding/{theme_id}", "before": theme_id, "after": None}])
    db.commit()
    return state


@router.put("/branding/active")
def set_active(body: ActiveIn, user: CurrentUser = Depends(manager), db=Depends(get_db)):
    try:
        state = branding.set_active(body.id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown theme") from exc
    log_change(db, user.username, f"Switched brand to {body.id}", [{"path": "branding/active", "before": None, "after": body.id}])
    db.commit()
    return state


@router.post("/branding/extract")
async def extract(body: ExtractIn, _user: CurrentUser = Depends(manager)):
    try:
        return await run_in_threadpool(branding.extract_from_website, body.url)
    except branding.FetchError as exc:
        raise HTTPException(422, str(exc)) from exc
