from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import CurrentUser, manager
from app.database import get_db
from app.services import platform as platform_svc
from app.services.audit import log_change

router = APIRouter()


@router.get("/platform")
def get_platform(db: Session = Depends(get_db)):
    return platform_svc.view(db)


class Capability(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    status: str = Field(pattern="^(In place|Add|Upcoming)$")


class PlatformSettingsIn(BaseModel):
    capabilities: list[Capability] = Field(max_length=16)
    more_sources: int = Field(ge=0, le=9999)


@router.put("/settings/platform")
def update_platform(body: PlatformSettingsIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    before = platform_svc.settings(db)
    after = platform_svc.save_settings(db, [c.model_dump() for c in body.capabilities], body.more_sources)
    log_change(db, user.username, "Updated platform capabilities", [{"path": "settings/platform", "before": before, "after": after}])
    db.commit()
    return after
