"""Lead qualification (transparent rule-based scoring), duplicate detection, assignment, AI summaries."""
from __future__ import annotations

import re
from datetime import timedelta

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Activity, Lead, Property, User, utcnow
from app.services.ai.provider import get_provider
from app.services.property_search import fmt_aed

QUALIFIED_THRESHOLD = 60
_URGENT = re.compile(r"\b(urgent|asap|immediately|this (week|month)|ready to (buy|move)|cash buyer|cash)\b", re.I)
_SOURCE_POINTS = {"referral": 10, "walk_in": 8, "whatsapp": 6, "ai_assistant": 6, "website": 5,
                  "property_portal": 5, "linkedin": 4, "instagram": 3, "facebook": 3}


def normalize_phone(p: str | None) -> str | None:
    if not p:
        return None
    digits = re.sub(r"\D", "", p)
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 10:  # local UAE 05x -> 9715x
        digits = "971" + digits[1:]
    return digits or None


def score_lead(db: Session, lead: Lead) -> tuple[int, list[dict]]:
    """Deterministic, explainable score 0-100. Each reason lists the points it contributed."""
    reasons: list[dict] = []

    def add(points: int, label: str):
        reasons.append({"points": points, "reason": label})

    if lead.budget_max:
        add(20, f"Budget stated ({fmt_aed(lead.budget_max)})")
        q = select(func.count(Property.id)).where(
            Property.workspace_id == lead.workspace_id, Property.status == "available",
            Property.price_aed <= lead.budget_max,
        )
        if lead.preferred_location:
            q = q.where(func.lower(Property.location).like(f"%{lead.preferred_location.lower()}%"))
        if lead.bedrooms is not None:
            q = q.where(Property.bedrooms == lead.bedrooms)
        if lead.listing_type:
            q = q.where(Property.listing_type == lead.listing_type)
        inventory = db.scalar(q) or 0
        if inventory:
            add(15, f"{inventory} matching listing(s) in inventory")
    if lead.preferred_location:
        add(10, f"Preferred location: {lead.preferred_location}")
    if lead.bedrooms is not None or lead.property_type:
        add(10, "Property specification provided")
    if lead.phone or lead.whatsapp_number:
        add(15, "Phone / WhatsApp number provided")
    if lead.email:
        add(10, "Email provided")
    if lead.whatsapp_opt_in:
        add(5, "WhatsApp consent recorded")
    if lead.requirements and _URGENT.search(lead.requirements):
        add(10, "Urgency signals in requirements")
    sp = _SOURCE_POINTS.get(lead.source, 0)
    if sp:
        add(sp, f"Lead source: {lead.source.replace('_', ' ')}")
    total = min(sum(r["points"] for r in reasons), 100)
    return total, reasons


def apply_qualification(db: Session, lead: Lead) -> bool:
    """Scores the lead and promotes new/contacted leads to qualified. Returns True if newly qualified."""
    lead.score, lead.score_reasons = score_lead(db, lead)
    has_contact = bool(lead.phone or lead.email or lead.whatsapp_number)
    if lead.status in ("new", "contacted") and lead.score >= QUALIFIED_THRESHOLD and has_contact:
        lead.status = "qualified"
        if not lead.next_follow_up_at:
            lead.next_follow_up_at = utcnow() + timedelta(hours=24)
        return True
    return False


def find_duplicates(db: Session, workspace_id: int, email: str | None, phone: str | None,
                    exclude_id: int | None = None) -> list[Lead]:
    conds = []
    if email:
        conds.append(func.lower(Lead.email) == email.lower().strip())
    norm = normalize_phone(phone)
    if norm and len(norm) >= 7:
        tail = norm[-9:]
        conds.append(Lead.phone.like(f"%{tail}"))
        conds.append(Lead.whatsapp_number.like(f"%{tail}"))
    if not conds:
        return []
    q = select(Lead).where(Lead.workspace_id == workspace_id, or_(*conds))
    if exclude_id:
        q = q.where(Lead.id != exclude_id)
    return list(db.scalars(q))


def duplicate_groups(db: Session, workspace_id: int) -> list[list[Lead]]:
    leads = list(db.scalars(select(Lead).where(Lead.workspace_id == workspace_id)))
    parent = {l.id: l.id for l in leads}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    keys: dict[str, int] = {}
    for l in leads:
        for k in filter(None, [
            f"e:{l.email.lower()}" if l.email else None,
            f"p:{(normalize_phone(l.phone) or '')[-9:]}" if l.phone else None,
            f"p:{(normalize_phone(l.whatsapp_number) or '')[-9:]}" if l.whatsapp_number else None,
        ]):
            if k in keys:
                parent[find(l.id)] = find(keys[k])
            else:
                keys[k] = l.id
    groups: dict[int, list[Lead]] = {}
    for l in leads:
        groups.setdefault(find(l.id), []).append(l)
    return [g for g in groups.values() if len(g) > 1]


def pick_agent(db: Session, workspace_id: int) -> User | None:
    """Round-robin by load: the active agent with the fewest open leads."""
    open_statuses = ("new", "contacted", "qualified", "viewing_scheduled", "negotiation")
    agents = list(db.scalars(select(User).where(
        User.workspace_id == workspace_id, User.is_active.is_(True), User.role.in_(("agent", "manager")),
    ).order_by(User.id)))
    if not agents:
        return None
    loads = dict(db.execute(
        select(Lead.assigned_agent_id, func.count(Lead.id))
        .where(Lead.workspace_id == workspace_id, Lead.status.in_(open_statuses))
        .group_by(Lead.assigned_agent_id)
    ).all())
    return min(agents, key=lambda a: (loads.get(a.id, 0), a.role != "agent", a.id))


class LeadSummary(BaseModel):
    summary: str
    next_best_action: str


def summarize_lead(db: Session, lead: Lead) -> LeadSummary:
    acts = list(db.scalars(select(Activity).where(Activity.lead_id == lead.id).order_by(Activity.created_at.desc()).limit(10)))
    facts = {
        "name": lead.name, "status": lead.status, "score": lead.score, "source": lead.source,
        "budget_max": lead.budget_max, "location": lead.preferred_location, "bedrooms": lead.bedrooms,
        "property_type": lead.property_type, "listing_type": lead.listing_type,
        "requirements": lead.requirements, "has_phone": bool(lead.phone or lead.whatsapp_number),
        "has_email": bool(lead.email), "whatsapp_opt_in": lead.whatsapp_opt_in,
        "recent_activity": [a.title for a in acts],
    }

    def mock() -> LeadSummary:
        beds = None if lead.bedrooms is None else ("studio" if lead.bedrooms == 0 else f"{lead.bedrooms}-bed")
        want = " ".join(filter(None, [beds, lead.property_type or "property"]))
        where = f" in {lead.preferred_location}" if lead.preferred_location else ""
        budget = f" with a budget up to {fmt_aed(lead.budget_max)}" if lead.budget_max else " (budget not yet confirmed)"
        purpose = {"rent": " to rent", "sale": " to buy"}.get(lead.listing_type or "", "")
        s = (f"{lead.name} is looking for a {want}{purpose}{where}{budget}. "
             f"Lead came via {lead.source.replace('_', ' ')} and is currently '{lead.status.replace('_', ' ')}' "
             f"with a score of {lead.score}/100.")
        if acts:
            s += f" Most recent activity: {acts[0].title.lower()}."
        if lead.status == "new":
            action = "Make first contact within 1 hour and confirm budget and timeline."
        elif lead.status == "contacted":
            action = "Confirm requirements and share 2-3 matching listings."
        elif lead.status == "qualified":
            action = "Propose two viewing slots for the best-matching listings."
        elif lead.status == "viewing_scheduled":
            action = "Send a viewing reminder 24h before and prepare comparables."
        elif lead.status == "negotiation":
            action = "Prepare an offer summary and confirm financing / mortgage pre-approval."
        elif lead.status == "converted":
            action = "Request a referral and schedule a post-transfer check-in."
        else:
            action = "Archive; re-engage in 90 days with new inventory matching the brief."
        return LeadSummary(summary=s, next_best_action=action)

    return get_provider().structured(
        "You are a real estate CRM analyst in Dubai. Summarise the lead in 2-3 sentences using ONLY the given "
        "facts; never invent properties, prices or events. Then give one concrete next best action.",
        f"Lead facts (JSON): {facts}", LeadSummary, mock,
    )
