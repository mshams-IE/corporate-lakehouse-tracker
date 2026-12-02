import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Role(str, enum.Enum):
    Viewer = "Viewer"
    Contributor = "Contributor"
    Manager = "Manager"


class UseCaseState(str, enum.Enum):
    Active = "Active"
    OnHold = "On hold"
    Rejected = "Rejected"


class ChecklistStatus(str, enum.Enum):
    Open = "Open"
    Done = "Done"
    NA = "N/A"


class Health(str, enum.Enum):
    OnTrack = "On track"
    AtRisk = "At risk"
    Blocked = "Blocked"


class Priority(str, enum.Enum):
    High = "High"
    Medium = "Medium"
    Low = "Low"


class WorkspaceMeta(Base):
    __tablename__ = "workspace_meta"
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    budget_person_days: Mapped[float] = mapped_column(Float, default=260.0)
    as_of: Mapped[date] = mapped_column(Date, default=date.today)
    blueprint: Mapped[dict] = mapped_column(JSON, default=dict)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserRole(Base):
    __tablename__ = "user_roles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(32), default=Role.Viewer.value)
    email: Mapped[str | None] = mapped_column(String(256), nullable=True)


class LifecycleStage(Base):
    __tablename__ = "lifecycle_stages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    sla_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    required_exit_fields: Mapped[list] = mapped_column(JSON, default=list)
    checklist_template: Mapped[list] = mapped_column(JSON, default=list)


class Resource(Base):
    __tablename__ = "resources"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128))
    team: Mapped[str] = mapped_column(String(128), default="")
    role_label: Mapped[str] = mapped_column(String(64), default="")
    capacity_per_week: Mapped[float] = mapped_column(Float, default=5.0)
    version: Mapped[int] = mapped_column(Integer, default=1)


class UseCase(Base):
    __tablename__ = "use_cases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(256), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    stage: Mapped[str] = mapped_column(String(64), default="Intake", index=True)
    state: Mapped[str] = mapped_column(String(32), default=UseCaseState.Active.value)
    state_reason: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(16), default=Priority.Medium.value)
    health: Mapped[str] = mapped_column(String(32), default=Health.OnTrack.value)
    owner_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("resources.id"), nullable=True)
    sponsor: Mapped[str] = mapped_column(String(256), default="")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_type: Mapped[str] = mapped_column(String(16), default="Target")
    stage_entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    next_milestone: Mapped[str] = mapped_column(Text, default="")
    requested: Mapped[str] = mapped_column(Text, default="")
    offered: Mapped[str] = mapped_column(Text, default="")
    agreed: Mapped[str] = mapped_column(Text, default="")
    conditions: Mapped[str] = mapped_column(Text, default="")
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    custom_fields: Mapped[dict] = mapped_column(JSON, default=dict)
    architecture: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    architecture_revisions: Mapped[list] = mapped_column(JSON, default=list)
    baseline: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    commission: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    illustrative: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    owner: Mapped[Resource | None] = relationship("Resource")
    checklist_items: Mapped[list["ChecklistItem"]] = relationship(back_populates="use_case", cascade="all, delete-orphan")
    action_items: Mapped[list["ActionItem"]] = relationship(back_populates="use_case", cascade="all, delete-orphan")


class ChecklistItem(Base):
    __tablename__ = "checklist_items"
    __table_args__ = (UniqueConstraint("use_case_id", "stage", "title", name="uq_checklist_stage_title"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    use_case_id: Mapped[str] = mapped_column(String(36), ForeignKey("use_cases.id"), index=True)
    stage: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(256))
    hint: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default=ChecklistStatus.Open.value)
    notes: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("resources.id"), nullable=True)
    due: Mapped[date | None] = mapped_column(Date, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    use_case: Mapped[UseCase] = relationship(back_populates="checklist_items")


class ActionItem(Base):
    __tablename__ = "action_items"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    use_case_id: Mapped[str] = mapped_column(String(36), ForeignKey("use_cases.id"), index=True)
    checklist_item_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("checklist_items.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(400))
    state: Mapped[str] = mapped_column(String(32), default="Not started")
    owner_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("resources.id"), nullable=True)
    due: Mapped[date | None] = mapped_column(Date, nullable=True)
    evidence: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)

    use_case: Mapped[UseCase] = relationship(back_populates="action_items")


class Dependency(Base):
    __tablename__ = "dependencies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(256))
    owner_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("resources.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="Open")
    delivery_step: Mapped[str] = mapped_column(String(128), default="")
    next_action: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    use_case_ids: Mapped[list] = mapped_column(JSON, default=list)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    version: Mapped[int] = mapped_column(Integer, default=1)


class EffortEntry(Base):
    __tablename__ = "effort_entries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    resource_id: Mapped[str] = mapped_column(String(36), ForeignKey("resources.id"))
    use_case_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("use_cases.id"), nullable=True)
    step: Mapped[str] = mapped_column(String(128), default="")
    week: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(16))  # Actual | Planned
    days: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(Text, default="")
    opening: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    who: Mapped[str] = mapped_column(String(256))
    what: Mapped[str] = mapped_column(String(400))
    reason: Mapped[str] = mapped_column(Text, default="")
    use_case_ids: Mapped[list] = mapped_column(JSON, default=list)
    changes: Mapped[list] = mapped_column(JSON, default=list)


class AlertSnooze(Base):
    __tablename__ = "alert_snoozes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    alert_key: Mapped[str] = mapped_column(String(256), unique=True, index=True)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False)


class PortfolioView(Base):
    __tablename__ = "portfolio_views"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128))
    owner: Mapped[str] = mapped_column(String(128))
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class CustomFieldDef(Base):
    __tablename__ = "custom_field_defs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(128))
    field_type: Mapped[str] = mapped_column(String(32), default="text")


class MeetingReview(Base):
    __tablename__ = "meeting_reviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(256))
    source_text: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(64), default="Local rules")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    items: Mapped[list] = mapped_column(JSON, default=list)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(256))
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), default="Draft")
    kind: Mapped[str] = mapped_column(String(16), default="weekly")
    body: Mapped[str] = mapped_column(Text, default="")
    refs: Mapped[list] = mapped_column(JSON, default=list)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    scope: Mapped[str] = mapped_column(String(16), default="portfolio", server_default="portfolio")
    use_case_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("use_cases.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ReportTemplate(Base):
    __tablename__ = "report_templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str] = mapped_column(String(400), default="")
    kind: Mapped[str] = mapped_column(String(8))  # pptx | xlsx
    filename: Mapped[str] = mapped_column(String(256))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    size: Mapped[int] = mapped_column(Integer, default=0)
    slot_count: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DataProduct(Base):
    __tablename__ = "data_products"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(256))
    evidence: Mapped[str] = mapped_column(Text, default="")
    action: Mapped[str] = mapped_column(Text, default="")
    grain: Mapped[str] = mapped_column(String(256), default="")
    sources: Mapped[str] = mapped_column(Text, default="")
    contract: Mapped[str] = mapped_column(Text, default="")
    use_case_ids: Mapped[list] = mapped_column(JSON, default=list)
    shortlisted: Mapped[bool] = mapped_column(Boolean, default=False)
    advisory_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Snapshot(Base):
    __tablename__ = "snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    day: Mapped[date] = mapped_column(Date, unique=True, index=True, default=date.today)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)


class AdvisoryCache(Base):
    __tablename__ = "advisory_cache"
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    rows: Mapped[list] = mapped_column(JSON, default=list)
    model: Mapped[str] = mapped_column(String(128), default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    source_version: Mapped[int] = mapped_column(Integer, default=0)