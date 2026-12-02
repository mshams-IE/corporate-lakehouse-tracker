from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class UseCaseOut(BaseModel):
    id: str
    name: str
    summary: str = ""
    stage: str
    state: str
    priority: str
    health: str
    health_suggested: str | None = None
    owner_id: str | None = None
    sponsor: str = ""
    target_date: date | None = None
    next_milestone: str = ""
    rank: int | None = None
    custom_fields: dict = Field(default_factory=dict)
    version: int
    updated_at: datetime | None = None

    class Config:
        from_attributes = True


class UseCasePatch(BaseModel):
    version: int
    fields: dict[str, Any]


class PortfolioRow(UseCaseOut):
    owner_name: str | None = None


class StateOut(BaseModel):
    user: str
    role: str
    ai: dict
    budget: float
    as_of: date


class ChangeSetApply(BaseModel):
    description: str = "Change set applied"
    ops: list[dict]


class ChatIn(BaseModel):
    question: str
    history: list[dict] = Field(default_factory=list)


class ReviewIn(BaseModel):
    text: str
    local: bool = False
    title: str = "Standup"


class ImportLegacyIn(BaseModel):
    workspace: dict
    member_map: dict[str, str] = Field(default_factory=dict)


class SnoozeIn(BaseModel):
    alert_key: str
    days: int = 7
    dismiss: bool = False