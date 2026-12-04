from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import AgentUser, CurrentUser, get_owned
from app.db.session import get_db
from app.models import Appointment, Lead, Property, User
from app.schemas import AppointmentCreate, AppointmentOut, AppointmentUpdate
from app.services import automation
from app.services.activity import audit, log_activity
from app.services.appointments import fmt_gst, has_conflict, next_free_slot, within_hours

router = APIRouter(prefix="/appointments", tags=["appointments"])


def _load(db, user, **filters):
    return db.scalars(select(Appointment).options(selectinload(Appointment.property), selectinload(Appointment.agent),
                                                  selectinload(Appointment.lead))
                      .where(Appointment.workspace_id == user.workspace_id, *filters.get("conds", []))
                      .order_by(Appointment.starts_at))


@router.get("")
def list_appointments(user: User = CurrentUser, db: Session = Depends(get_db), start: datetime | None = None,
                      end: datetime | None = None, agent_id: int | None = None, status: str | None = None):
    conds = []
    if start:
        conds.append(Appointment.starts_at >= start)
    if end:
        conds.append(Appointment.starts_at < end)
    if agent_id:
        conds.append(Appointment.agent_id == agent_id)
    if status:
        conds.append(Appointment.status == status)
    return [AppointmentOut.model_validate(a) for a in _load(db, user, conds=conds)]


@router.get("/next-slot")
def next_slot(user: User = CurrentUser, db: Session = Depends(get_db), agent_id: int | None = None,
              after: datetime | None = None):
    start = next_free_slot(db, user.workspace_id, agent_id, after)
    return {"starts_at": start, "label": fmt_gst(start)}


def _validate_refs(db, user, lead_id, property_id, agent_id):
    lead = get_owned(db, Lead, lead_id, user, "Lead") if lead_id else None
    prop = get_owned(db, Property, property_id, user, "Property") if property_id else None
    agent = get_owned(db, User, agent_id, user, "Agent") if agent_id else None
    return lead, prop, agent


@router.post("", status_code=201)
def create_appointment(body: AppointmentCreate, user: User = AgentUser, db: Session = Depends(get_db)):
    lead, prop, agent = _validate_refs(db, user, body.lead_id, body.property_id, body.agent_id)
    if not lead and not body.customer_name:
        raise HTTPException(422, "Provide a lead or a customer name")
    agent_id = body.agent_id or (lead.assigned_agent_id if lead else None) or user.id
    end = body.starts_at + timedelta(minutes=body.duration_minutes)
    if not within_hours(body.starts_at, end):
        raise HTTPException(422, "Viewings must be between 09:00 and 20:00 GST")
    clash = has_conflict(db, user.workspace_id, agent_id, body.starts_at, end)
    if clash:
        raise HTTPException(409, f"Agent already has a viewing at {fmt_gst(clash.starts_at)} — "
                                 f"next free slot {fmt_gst(next_free_slot(db, user.workspace_id, agent_id, body.starts_at))}")
    a = Appointment(workspace_id=user.workspace_id, lead_id=lead.id if lead else None, property_id=prop.id if prop else None,
                    agent_id=agent_id, starts_at=body.starts_at, ends_at=end, status="requested",
                    customer_name=body.customer_name or lead.name, notes=body.notes,
                    customer_phone=body.customer_phone or (lead.phone or lead.whatsapp_number if lead else None),
                    customer_email=body.customer_email or (lead.email if lead else None))
    db.add(a)
    db.flush()
    if lead:
        if lead.status in ("new", "contacted", "qualified"):
            lead.status = "viewing_scheduled"
        log_activity(db, user.workspace_id, "viewing_requested", f"Viewing booked for {fmt_gst(a.starts_at)}",
                     lead_id=lead.id, property_id=a.property_id, actor_type="user", actor_id=user.id)
    audit(db, user.workspace_id, "appointment.create", user_id=user.id, entity_type="appointment", entity_id=a.id)
    if body.run_automation:
        automation.emit(db, user.workspace_id, "viewing.requested", "appointment", a.id, {"source": "manual"})
    db.commit()
    db.refresh(a)
    return AppointmentOut.model_validate(a)


@router.patch("/{appointment_id}")
def update_appointment(appointment_id: int, body: AppointmentUpdate, user: User = AgentUser, db: Session = Depends(get_db)):
    a = get_owned(db, Appointment, appointment_id, user, "Appointment")
    ch = body.model_dump(exclude_unset=True)
    if "agent_id" in ch and ch["agent_id"]:
        get_owned(db, User, ch["agent_id"], user, "Agent")
    if "starts_at" in ch or "duration_minutes" in ch or "agent_id" in ch:
        start = ch.get("starts_at") or a.starts_at
        dur = timedelta(minutes=ch.get("duration_minutes") or int((a.ends_at - a.starts_at).total_seconds() // 60))
        agent_id = ch.get("agent_id", a.agent_id)
        if not within_hours(start, start + dur):
            raise HTTPException(422, "Viewings must be between 09:00 and 20:00 GST")
        clash = has_conflict(db, user.workspace_id, agent_id, start, start + dur, exclude_id=a.id)
        if clash:
            raise HTTPException(409, f"Conflicts with another viewing at {fmt_gst(clash.starts_at)}")
        rescheduled = start != a.starts_at
        a.starts_at, a.ends_at, a.agent_id = start, start + dur, agent_id
        if rescheduled and a.lead_id:
            log_activity(db, user.workspace_id, "viewing_rescheduled", f"Viewing rescheduled to {fmt_gst(start)}",
                         lead_id=a.lead_id, actor_type="user", actor_id=user.id)
    if "status" in ch and ch["status"] != a.status:
        a.status = ch["status"]
        if a.lead_id:
            log_activity(db, user.workspace_id, f"viewing_{a.status}", f"Viewing {a.status.replace('_', ' ')}",
                         lead_id=a.lead_id, property_id=a.property_id, actor_type="user", actor_id=user.id)
    if "notes" in ch:
        a.notes = ch["notes"]
    audit(db, user.workspace_id, "appointment.update", user_id=user.id, entity_type="appointment", entity_id=a.id,
          details={"fields": sorted(ch)})
    db.commit()
    db.refresh(a)
    return AppointmentOut.model_validate(a)


@router.post("/{appointment_id}/confirm")
def confirm(appointment_id: int, user: User = AgentUser, db: Session = Depends(get_db)):
    """Runs the Appointment Automation workflow (slot check → confirm → notify) for this booking."""
    a = get_owned(db, Appointment, appointment_id, user, "Appointment")
    wf = next((w for w in db.scalars(select(automation.Workflow).where(
        automation.Workflow.workspace_id == user.workspace_id, automation.Workflow.key == "appointment"))), None)
    if not wf:
        raise HTTPException(404, "Appointment workflow not installed")
    ex = automation.create_execution(db, wf, "appointment", a.id, {"manual": True}, triggered_by="manual")
    db.commit()
    return {"execution_id": ex.id}


@router.delete("/{appointment_id}", status_code=204)
def delete_appointment(appointment_id: int, user: User = AgentUser, db: Session = Depends(get_db)):
    a = get_owned(db, Appointment, appointment_id, user, "Appointment")
    audit(db, user.workspace_id, "appointment.delete", user_id=user.id, entity_type="appointment", entity_id=a.id)
    db.delete(a)
    db.commit()
