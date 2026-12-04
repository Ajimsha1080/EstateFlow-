from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin, UTCDateTime, WorkspaceScoped, utcnow
from app.models.crm import Property

EXECUTION_STATUSES = ("queued", "running", "dispatched", "succeeded", "failed")
CONTENT_STATUSES = ("draft", "approved", "rejected")


class Workflow(TimestampMixin, WorkspaceScoped, Base):
    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("workspace_id", "key", name="uq_workflow_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(20), nullable=False)  # event | schedule | manual
    trigger_event: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    engine: Mapped[str] = mapped_column(String(10), default="auto", nullable=False)  # auto | n8n | local
    n8n_webhook_path: Mapped[str | None] = mapped_column(String(200))
    steps: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class WorkflowExecution(WorkspaceScoped, Base):
    __tablename__ = "workflow_executions"
    __table_args__ = (Index("ix_wf_exec_ws_created", "workspace_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    workflow_id: Mapped[int] = mapped_column(Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False, index=True)
    engine_used: Mapped[str] = mapped_column(String(20), nullable=False)  # n8n | local_simulation
    trigger_event: Mapped[str] = mapped_column(String(60), nullable=False)
    triggered_by: Mapped[str] = mapped_column(String(20), default="event", nullable=False)  # event|manual|schedule|retry
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    input: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    output: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    steps: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    retry_of_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("workflow_executions.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    workflow: Mapped[Workflow] = relationship()


class GeneratedContent(TimestampMixin, WorkspaceScoped, Base):
    __tablename__ = "generated_content"

    id: Mapped[int] = mapped_column(primary_key=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    property_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("properties.id", ondelete="SET NULL"), index=True)
    content_type: Mapped[str] = mapped_column(String(40), nullable=False)
    platform: Mapped[str] = mapped_column(String(30), nullable=False)
    tone: Mapped[str] = mapped_column(String(30), nullable=False)
    language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # hashtags, seo fields, provider
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    review_note: Mapped[str | None] = mapped_column(Text)
    workflow_execution_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("workflow_executions.id", ondelete="SET NULL")
    )

    property: Mapped[Property | None] = relationship()
