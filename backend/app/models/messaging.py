from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base
from app.models.base import TimestampMixin, UTCDateTime, WorkspaceScoped, utcnow
from app.models.crm import Lead

# Delivery states. "simulated" is never shown as delivered.
MESSAGE_STATUSES = ("received", "queued", "sent", "delivered", "read", "failed", "simulated")


class Conversation(TimestampMixin, WorkspaceScoped, Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_ws_channel_ext", "workspace_id", "channel", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lead_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # assistant | whatsapp
    external_id: Mapped[str | None] = mapped_column(String(80))  # WhatsApp wa_id / phone
    customer_name: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)
    handled_by: Mapped[str] = mapped_column(String(10), default="ai", nullable=False)  # ai | human
    mode: Mapped[str] = mapped_column(String(12), default="simulation", nullable=False)  # live | simulation
    extracted: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    last_message_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_inbound_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    lead: Mapped[Lead | None] = relationship()
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", order_by="Message.id", cascade="all, delete-orphan"
    )


class Message(WorkspaceScoped, Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # inbound | outbound
    sender: Mapped[str] = mapped_column(String(12), nullable=False)  # customer | ai | agent | system
    message_type: Mapped[str] = mapped_column(String(30), default="text", nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(160), index=True)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, nullable=False, index=True)
    status_updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
