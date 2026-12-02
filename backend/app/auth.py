from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Role, UserRole


@dataclass
class CurrentUser:
    username: str
    role: str
    email: str = ""


def _remote_user(request: Request) -> tuple[str, str]:
    settings = get_settings()
    user = request.headers.get("Remote-User") or request.headers.get("remote-user")
    perm = (request.headers.get("Remote-User-Perm") or request.headers.get("remote-user-perm") or "RW").upper()
    if not user:
        return settings.dev_user, settings.dev_role
    default = Role.Viewer.value if perm == "RO" else Role.Contributor.value
    if user.lower() in settings.manager_set:
        return user, Role.Manager.value
    return user, default


def get_current_user(request: Request, db: Session = Depends(get_db)) -> CurrentUser:
    username, default_role = _remote_user(request)
    row = db.query(UserRole).filter(UserRole.username == username).first()
    role = row.role if row else default_role
    return CurrentUser(username=username, role=role, email=row.email if row else "")


def require_role(*allowed: str):
    def dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail=f"{user.role} access cannot perform this action.")
        return user

    return dep


def check_write_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    host = request.headers.get("host", "")
    if origin.endswith(host) or origin in (f"http://{host}", f"https://{host}"):
        return
    raise HTTPException(status_code=403, detail="Invalid request origin.")