"""Request/response schemas with validation."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.crm import APPOINTMENT_STATUSES, LEAD_SOURCES, LEAD_STATUSES, PROPERTY_STATUSES, PROPERTY_TYPES

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE = re.compile(r"^\+?[\d\s\-()]{7,20}$")


def _email(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    v = v.strip().lower()
    if not _EMAIL.match(v):
        raise ValueError("Invalid email address")
    return v


def _phone(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    v = v.strip()
    if not _PHONE.match(v):
        raise ValueError("Invalid phone number")
    from app.services.leads import normalize_phone
    return "+" + (normalize_phone(v) or "")  # store E.164-style so duplicate detection works across formats


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth
class LoginIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=1, max_length=200)


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    role: str
    phone: str | None = None
    is_active: bool
    last_login_at: datetime | None = None


class UserCreate(BaseModel):
    email: str
    full_name: str = Field(min_length=2, max_length=160)
    role: Literal["admin", "manager", "agent", "viewer"] = "agent"
    password: str = Field(min_length=10, max_length=200)
    phone: str | None = None
    _v_email = field_validator("email")(_email)
    _v_phone = field_validator("phone")(_phone)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role: Literal["admin", "manager", "agent", "viewer"] | None = None
    is_active: bool | None = None
    phone: str | None = None
    _v_phone = field_validator("phone")(_phone)


# ---------------------------------------------------------------- properties
class PropertyBase(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    reference: str | None = Field(default=None, max_length=40, pattern=r"^[A-Za-z0-9\-]+$")
    location: str = Field(min_length=2, max_length=120)
    community: str | None = Field(default=None, max_length=120)
    property_type: Literal[PROPERTY_TYPES]  # type: ignore[valid-type]
    bedrooms: int = Field(ge=0, le=20)
    bathrooms: int = Field(ge=0, le=20)
    price_aed: int = Field(gt=0, le=2_000_000_000)
    size_sqft: int = Field(gt=0, le=200_000)
    description: str = Field(default="", max_length=5000)
    amenities: list[str] = Field(default_factory=list, max_length=40)
    images: list[str] = Field(default_factory=list, max_length=20)
    status: Literal[PROPERTY_STATUSES] = "available"  # type: ignore[valid-type]
    listing_type: Literal["sale", "rent"] = "sale"
    furnished: bool = False

    @field_validator("images")
    @classmethod
    def _imgs(cls, v: list[str]) -> list[str]:
        for url in v:
            if not (url.startswith("https://") or url.startswith("/")):
                raise ValueError("Image URLs must be https:// or site-relative")
        return v


class PropertyCreate(PropertyBase):
    pass


class PropertyUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    location: str | None = Field(default=None, min_length=2, max_length=120)
    community: str | None = None
    property_type: Literal[PROPERTY_TYPES] | None = None  # type: ignore[valid-type]
    bedrooms: int | None = Field(default=None, ge=0, le=20)
    bathrooms: int | None = Field(default=None, ge=0, le=20)
    price_aed: int | None = Field(default=None, gt=0, le=2_000_000_000)
    size_sqft: int | None = Field(default=None, gt=0, le=200_000)
    description: str | None = Field(default=None, max_length=5000)
    amenities: list[str] | None = None
    images: list[str] | None = None
    status: Literal[PROPERTY_STATUSES] | None = None  # type: ignore[valid-type]
    listing_type: Literal["sale", "rent"] | None = None
    furnished: bool | None = None


class PropertyOut(ORM):
    id: int
    reference: str
    title: str
    location: str
    community: str | None
    property_type: str
    bedrooms: int
    bathrooms: int
    price_aed: int
    size_sqft: int
    description: str
    amenities: list[str]
    images: list[str]
    status: str
    listing_type: str
    furnished: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------- leads
class LeadBase(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: str | None = None
    phone: str | None = None
    whatsapp_number: str | None = None
    budget_min: int | None = Field(default=None, ge=0)
    budget_max: int | None = Field(default=None, ge=0)
    preferred_location: str | None = Field(default=None, max_length=120)
    property_type: Literal[PROPERTY_TYPES] | None = None  # type: ignore[valid-type]
    bedrooms: int | None = Field(default=None, ge=0, le=20)
    listing_type: Literal["sale", "rent"] | None = None
    requirements: str | None = Field(default=None, max_length=4000)
    source: Literal[LEAD_SOURCES] = "website"  # type: ignore[valid-type]
    status: Literal[LEAD_STATUSES] = "new"  # type: ignore[valid-type]
    assigned_agent_id: int | None = None
    next_follow_up_at: datetime | None = None
    whatsapp_opt_in: bool = False
    email_opt_in: bool = False
    notes: str | None = Field(default=None, max_length=4000)

    _v_email = field_validator("email")(_email)
    _v_phone = field_validator("phone", "whatsapp_number")(_phone)


class LeadCreate(LeadBase):
    pass


class LeadUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    email: str | None = None
    phone: str | None = None
    whatsapp_number: str | None = None
    budget_min: int | None = Field(default=None, ge=0)
    budget_max: int | None = Field(default=None, ge=0)
    preferred_location: str | None = None
    property_type: Literal[PROPERTY_TYPES] | None = None  # type: ignore[valid-type]
    bedrooms: int | None = Field(default=None, ge=0, le=20)
    listing_type: Literal["sale", "rent"] | None = None
    requirements: str | None = Field(default=None, max_length=4000)
    source: Literal[LEAD_SOURCES] | None = None  # type: ignore[valid-type]
    status: Literal[LEAD_STATUSES] | None = None  # type: ignore[valid-type]
    assigned_agent_id: int | None = None
    next_follow_up_at: datetime | None = None
    last_contact_at: datetime | None = None
    whatsapp_opt_in: bool | None = None
    email_opt_in: bool | None = None
    notes: str | None = Field(default=None, max_length=4000)

    _v_email = field_validator("email")(_email)
    _v_phone = field_validator("phone", "whatsapp_number")(_phone)


class AgentRef(ORM):
    id: int
    full_name: str
    email: str


class LeadOut(ORM):
    id: int
    name: str
    email: str | None
    phone: str | None
    whatsapp_number: str | None
    budget_min: int | None
    budget_max: int | None
    preferred_location: str | None
    property_type: str | None
    bedrooms: int | None
    listing_type: str | None
    requirements: str | None
    source: str
    status: str
    score: int
    score_reasons: list
    assigned_agent_id: int | None
    assigned_agent: AgentRef | None = None
    last_contact_at: datetime | None
    next_follow_up_at: datetime | None
    ai_summary: str | None
    whatsapp_opt_in: bool
    email_opt_in: bool
    notes: str | None
    is_demo: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------- appointments
class AppointmentCreate(BaseModel):
    lead_id: int | None = None
    property_id: int | None = None
    agent_id: int | None = None
    starts_at: datetime
    duration_minutes: int = Field(default=60, ge=15, le=240)
    customer_name: str | None = Field(default=None, max_length=160)
    customer_phone: str | None = None
    customer_email: str | None = None
    notes: str | None = Field(default=None, max_length=2000)
    run_automation: bool = True

    _v_email = field_validator("customer_email")(_email)
    _v_phone = field_validator("customer_phone")(_phone)


class AppointmentUpdate(BaseModel):
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=240)
    agent_id: int | None = None
    status: Literal[APPOINTMENT_STATUSES] | None = None  # type: ignore[valid-type]
    notes: str | None = Field(default=None, max_length=2000)


class PropertyRef(ORM):
    id: int
    reference: str
    title: str
    location: str


class LeadRef(ORM):
    id: int
    name: str
    status: str


class AppointmentOut(ORM):
    id: int
    lead_id: int | None
    property_id: int | None
    agent_id: int | None
    starts_at: datetime
    ends_at: datetime
    status: str
    customer_name: str
    customer_phone: str | None
    customer_email: str | None
    notes: str | None
    confirmation_status: str | None
    is_demo: bool
    property: PropertyRef | None = None
    agent: AgentRef | None = None
    lead: LeadRef | None = None
    created_at: datetime


# ---------------------------------------------------------------- assistant / whatsapp
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = None


class SimulateInboundIn(BaseModel):
    from_number: str = Field(pattern=r"^\+?\d{8,15}$")
    name: str | None = Field(default=None, max_length=120)
    text: str = Field(min_length=1, max_length=2000)


class AgentMessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4096)


class TemplateMessageIn(BaseModel):
    template_name: str = Field(pattern=r"^[a-z0-9_]{1,512}$")
    language: str = Field(default="en", max_length=10)
    body_params: list[str] = Field(default_factory=list, max_length=10)
    preview_text: str = Field(default="", max_length=1024)


# ---------------------------------------------------------------- workflows
class WorkflowUpdate(BaseModel):
    enabled: bool | None = None
    engine: Literal["auto", "n8n", "local"] | None = None
    n8n_webhook_path: str | None = Field(default=None, max_length=200, pattern=r"^[A-Za-z0-9_\-/]*$")


class WorkflowRunIn(BaseModel):
    entity_id: int | None = None


class N8nCompleteIn(BaseModel):
    status: Literal["succeeded", "failed"]
    error: str | None = Field(default=None, max_length=2000)
    output: dict = Field(default_factory=dict)


class N8nStepIn(BaseModel):
    execution_id: int
    step_id: str | None = None


# ---------------------------------------------------------------- marketing
class GenerateIn(BaseModel):
    property_id: int
    content_type: Literal["property_description", "instagram_caption", "linkedin_post", "facebook_ad",
                          "video_script", "email_campaign", "seo_metadata"]
    tone: Literal["professional", "luxury", "friendly", "investor"] = "professional"
    language: Literal["en", "ar"] = "en"


class ContentUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, max_length=10000)


class ContentReview(BaseModel):
    decision: Literal["approved", "rejected", "draft"]
    note: str | None = Field(default=None, max_length=1000)


class ContentOut(ORM):
    id: int
    property_id: int | None
    property: PropertyRef | None = None
    content_type: str
    platform: str
    tone: str
    language: str
    title: str
    body: str
    details: dict
    status: str
    provider: str
    reviewed_at: datetime | None
    review_note: str | None
    workflow_execution_id: int | None
    is_demo: bool
    created_at: datetime


class WorkspaceSettingsIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
