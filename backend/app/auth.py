from dataclasses import dataclass
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Role, UserRole

WRITE_HEADER_VALUE = "1"


@dataclass
class CurrentUser:
    username: str
    role: str
    email: str = ""


def get_current_user(request: Request, db: Session = Depends(get_db)) -> CurrentUser:
    settings = get_settings()
    remote = (request.headers.get("remote-user") or "").strip()
    perm = (request.headers.get("remote-user-perm") or "RW").strip().upper()
    if not remote:
        if settings.tracker_dev_mode:
            return CurrentUser(username=settings.dev_user, role=Role.Manager.value)
        raise HTTPException(status_code=401, detail="Missing Workbench identity (Remote-User header).")
    if perm == "UNAUTHORIZED":
        raise HTTPException(status_code=403, detail="Your Workbench account has no access to this application.")
    if remote.lower() in settings.manager_set:
        row = db.query(UserRole).filter(func.lower(UserRole.username) == remote.lower()).first()
        return CurrentUser(username=remote, role=Role.Manager.value, email=(row.email or "") if row else "")
    row = db.query(UserRole).filter(func.lower(UserRole.username) == remote.lower()).first()
    if row:
        return CurrentUser(username=remote, role=row.role, email=row.email or "")
    role = Role.Viewer.value if perm == "RO" else Role.Contributor.value
    return CurrentUser(username=remote, role=role)


def _origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    if origin == "null":
        return False
    settings = get_settings()
    if origin.lower().rstrip("/") in settings.allowed_origins:
        return True
    netloc = urlparse(origin).netloc.lower()
    hosts = {
        request.headers.get("host", "").lower(),
        request.headers.get("x-forwarded-host", "").split(",")[0].strip().lower(),
    } - {""}
    return netloc in hosts


def write_guard(request: Request) -> None:
    """CSRF protection: a custom header (not sendable cross-origin without CORS) plus an exact Origin match."""
    header = get_settings().tracker_write_header
    if request.headers.get(header) != WRITE_HEADER_VALUE:
        raise HTTPException(status_code=403, detail=f"Missing {header} header.")
    if not _origin_ok(request):
        raise HTTPException(status_code=403, detail="Invalid request origin.")


def writer(*allowed: str):
    """Dependency for every non-GET route: write guard plus role check."""

    def dep(request: Request, user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        write_guard(request)
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail=f"{user.role} access cannot perform this action.")
        return user

    return dep


def any_role(request: Request, user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Read-only POST routes (chat, previews, exports): origin and header checked, any signed-in role."""
    write_guard(request)
    return user


contributor = writer(Role.Contributor.value, Role.Manager.value)
manager = writer(Role.Manager.value)
