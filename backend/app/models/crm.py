from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin, UTCDateTime, WorkspaceScoped, utcnow
from app.models.core import User

PROPERTY_TYPES = ("apartment", "villa", "townhouse", "penthouse", "duplex", "office")
PROPERTY_STATUSES = ("available", "reserved", "sold", "rented", "off_market")
LISTING_TYPES = ("sale", "rent")
LEAD_STATUSES = ("new", "contacted", "qualified", "viewing_scheduled", "negotiation", "converted", "lost")
LEAD_SOURCES = (
    "website", "whatsapp", "ai_assistant", "property_portal", "referral", "walk_in",
    "instagram", "facebook", "linkedin", "csv_import", "other",
)
APPOINTMENT_STATUSES = ("requested", "confirmed", "completed", "cancelled", "no_show")


class Property(TimestampMixin, WorkspaceScoped, Base):
    __tablename__ = "properties"
    __table_args__ = (
        UniqueConstraint("workspace_id", "reference", name="uq_property_reference"),
        Index("ix_properties_search", "workspace_id", "status", "listing_type", "location", "bedrooms"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False)
    community: Mapped[str | None] = mapped_column(String(120))
    property_type: Mapped[str] = mapped_column(String(30), nullable=False)
    bedrooms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0 = studio
    bathrooms: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    price_aed: Mapped[int] = mapped_column(BigInteger, nullable=False)  # sale price, or annual rent
    size_sqft: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    amenities: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    images: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="available", nullable=False)
    listing_type: Mapped[str] = mapped_column(String(10), default="sale", nullable=False)
    furnished: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    embedding: Mapped[list | None] = mapped_column(JSON)
    embedding_model: Mapped[str | None] = mapped_column(String(80))
    created_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"))


class Lead(TimestampMixin, WorkspaceScoped, Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_ws_status", "workspace_id", "status"),
        Index("ix_leads_ws_email", "workspace_id", "email"),
        Index("ix_leads_ws_phone", "workspace_id", "phone"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(40))
    whatsapp_number: Mapped[str | None] = mapped_column(String(40))
    budget_min: Mapped[int | None] = mapped_column(BigInteger)
    budget_max: Mapped[int | None] = mapped_column(BigInteger)
    preferred_location: Mapped[str | None] = mapped_column(String(120))
    property_type: Mapped[str | None] = mapped_column(String(30))
    bedrooms: Mapped[int | None] = mapped_column(Integer)
    listing_type: Mapped[str | None] = mapped_column(String(10))
    requirements: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(30), default="website", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="new", nullable=False)
    score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    score_reasons: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    assigned_agent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    last_contact_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    next_follow_up_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    ai_summary: Mapped[str | None] = mapped_column(Text)
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    assigned_agent: Mapped[User | None] = relationship()


class Appointment(TimestampMixin, WorkspaceScoped, Base):
    __tablename__ = "appointments"
    __table_args__ = (Index("ix_appointments_ws_start", "workspace_id", "starts_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lead_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    property_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("properties.id", ondelete="SET NULL"), index=True)
    agent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="requested", nullable=False)
    customer_name: Mapped[str] = mapped_column(String(160), nullable=False)
    customer_phone: Mapped[str | None] = mapped_column(String(40))
    customer_email: Mapped[str | None] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(Text)
    confirmation_status: Mapped[str | None] = mapped_column(String(30))  # sent / simulated / failed / skipped_no_consent

    lead: Mapped[Lead | None] = relationship()
    property: Mapped[Property | None] = relationship()
    agent: Mapped[User | None] = relationship()


class Activity(WorkspaceScoped, Base):
    __tablename__ = "activities"
    __table_args__ = (Index("ix_activities_ws_created", "workspace_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lead_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    property_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("properties.id", ondelete="SET NULL"))
    actor_type: Mapped[str] = mapped_column(String(20), default="system", nullable=False)  # user/ai/system/workflow/customer
    actor_id: Mapped[int | None] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class KnowledgeChunk(TimestampMixin, WorkspaceScoped, Base):
    """RAG corpus: workspace knowledge (buying process, fees, FAQs) with embeddings."""

    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(200), default="workspace", nullable=False)
    embedding: Mapped[list | None] = mapped_column(JSON)
    embedding_model: Mapped[str | None] = mapped_column(String(80))
    score_hint: Mapped[float | None] = mapped_column(Float)
