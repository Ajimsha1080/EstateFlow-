import csv
import io
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.api.deps import AgentUser, CurrentUser, ManagerUser, get_owned
from app.core.config import get_settings
from app.core.ratelimit import enforce
from app.db.session import get_db
from app.models import Activity, Appointment, Conversation, Lead, User, utcnow
from app.models.crm import LEAD_STATUSES
from app.schemas import AppointmentOut, LeadCreate, LeadOut, LeadUpdate
from app.services import automation
from app.services.activity import audit, log_activity
from app.services.ai.provider import AIProviderError
from app.services.leads import apply_qualification, duplicate_groups, find_duplicates, score_lead, summarize_lead

router = APIRouter(prefix="/leads", tags=["leads"])
REQ_FIELDS = {"budget_min", "budget_max", "preferred_location", "property_type", "bedrooms", "listing_type", "requirements"}
CSV_FIELDS = ["name", "email", "phone", "whatsapp_number", "budget_min", "budget_max", "preferred_location",
              "property_type", "bedrooms", "listing_type", "requirements", "source", "status", "score",
              "assigned_agent", "last_contact_at", "next_follow_up_at", "whatsapp_opt_in", "email_opt_in", "created_at"]


def _check_agent(db: Session, user: User, agent_id: int | None):
    if agent_id is not None:
        a = db.get(User, agent_id)
        if not a or a.workspace_id != user.workspace_id:
            raise HTTPException(422, "Assigned agent not found in this workspace")


def _filters(user: User, q, status, source, agent_id, min_score):
    conds = [Lead.workspace_id == user.workspace_id]
    if q:
        like = f"%{q.lower()}%"
        conds.append(or_(func.lower(Lead.name).like(like), func.lower(Lead.email).like(like), Lead.phone.like(f"%{q}%"),
                         func.lower(Lead.preferred_location).like(like), func.lower(Lead.requirements).like(like)))
    if status:
        conds.append(Lead.status == status)
    if source:
        conds.append(Lead.source == source)
    if agent_id:
        conds.append(Lead.assigned_agent_id == agent_id)
    if min_score is not None:
        conds.append(Lead.score >= min_score)
    return conds


SORTS = {"newest": Lead.created_at.desc(), "score": Lead.score.desc(), "follow_up": Lead.next_follow_up_at.asc().nulls_last(),
         "name": Lead.name.asc(), "budget": Lead.budget_max.desc().nulls_last()}


@router.get("")
def list_leads(user: User = CurrentUser, db: Session = Depends(get_db), q: str | None = Query(None, max_length=120),
               status: str | None = None, source: str | None = None, agent_id: int | None = None,
               min_score: int | None = None, sort: str = "newest", page: int = Query(1, ge=1),
               page_size: int = Query(25, ge=1, le=200)):
    conds = _filters(user, q, status, source, agent_id, min_score)
    total = db.scalar(select(func.count()).select_from(Lead).where(*conds)) or 0
    rows = db.scalars(select(Lead).options(selectinload(Lead.assigned_agent)).where(*conds)
                      .order_by(SORTS.get(sort, SORTS["newest"]), Lead.id.desc()).offset((page - 1) * page_size).limit(page_size))
    return {"items": [LeadOut.model_validate(l) for l in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/pipeline")
def pipeline(user: User = CurrentUser, db: Session = Depends(get_db), q: str | None = None, agent_id: int | None = None):
    conds = _filters(user, q, None, None, agent_id, None)
    counts = dict(db.execute(select(Lead.status, func.count()).where(*conds).group_by(Lead.status)).all())
    values = dict(db.execute(select(Lead.status, func.sum(Lead.budget_max)).where(*conds).group_by(Lead.status)).all())
    cols = []
    for st in LEAD_STATUSES:
        rows = db.scalars(select(Lead).options(selectinload(Lead.assigned_agent)).where(*conds, Lead.status == st)
                          .order_by(Lead.score.desc(), Lead.id.desc()).limit(50))
        cols.append({"status": st, "count": counts.get(st, 0), "pipeline_value": values.get(st) or 0,
                     "leads": [LeadOut.model_validate(l) for l in rows]})
    return cols


@router.get("/duplicates")
def duplicates(user: User = CurrentUser, db: Session = Depends(get_db)):
    return [[LeadOut.model_validate(l) for l in g] for g in duplicate_groups(db, user.workspace_id)]


@router.get("/export.csv")
def export_csv(user: User = CurrentUser, db: Session = Depends(get_db), q: str | None = None, status: str | None = None,
               source: str | None = None):
    rows = db.scalars(select(Lead).options(selectinload(Lead.assigned_agent))
                      .where(*_filters(user, q, status, source, None, None)).order_by(Lead.id))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_FIELDS)
    for l in rows:
        w.writerow([l.name, l.email, l.phone, l.whatsapp_number, l.budget_min, l.budget_max, l.preferred_location,
                    l.property_type, l.bedrooms, l.listing_type, l.requirements, l.source, l.status, l.score,
                    l.assigned_agent.full_name if l.assigned_agent else "", l.last_contact_at, l.next_follow_up_at,
                    l.whatsapp_opt_in, l.email_opt_in, l.created_at])
    audit(db, user.workspace_id, "lead.export", user_id=user.id)
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=estateflow-leads.csv"})


def _blank_to_none(d: dict) -> dict:
    return {k: (v.strip() if isinstance(v, str) else v) or None for k, v in d.items()}


@router.post("/import")
async def import_csv(file: UploadFile = File(...), user: User = AgentUser, db: Session = Depends(get_db)):
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(413, "CSV too large (max 2 MB)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must be UTF-8 encoded")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "name" not in [f.strip().lower() for f in reader.fieldnames]:
        raise HTTPException(422, "CSV must have a header row with at least a 'name' column")
    allowed = set(LeadCreate.model_fields)
    created, duplicates_, errors = [], [], []
    for i, row in enumerate(reader, start=2):
        data = {k.strip().lower(): v for k, v in row.items() if k and k.strip().lower() in allowed}
        data = _blank_to_none(data)
        data.setdefault("source", "csv_import")
        data["source"] = data.get("source") or "csv_import"
        data["status"] = data.get("status") or "new"
        for b in ("whatsapp_opt_in", "email_opt_in"):
            data[b] = str(data.get(b) or "").lower() in ("true", "yes", "1", "y")
        data.pop("assigned_agent_id", None)
        try:
            lc = LeadCreate.model_validate(data)
        except ValidationError as exc:
            errors.append({"row": i, "error": "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())})
            continue
        if find_duplicates(db, user.workspace_id, lc.email, lc.phone or lc.whatsapp_number):
            duplicates_.append({"row": i, "name": lc.name})
            continue
        lead = Lead(workspace_id=user.workspace_id, **lc.model_dump())
        db.add(lead)
        db.flush()
        apply_qualification(db, lead)
        log_activity(db, user.workspace_id, "lead_created", "Lead imported from CSV", lead_id=lead.id,
                     actor_type="user", actor_id=user.id)
        created.append(lead.id)
        if len(created) >= 1000:
            errors.append({"row": i, "error": "Import capped at 1000 leads"})
            break
    audit(db, user.workspace_id, "lead.import", user_id=user.id, details={"created": len(created), "duplicates": len(duplicates_)})
    db.commit()
    return {"created": len(created), "duplicates_skipped": duplicates_, "errors": errors}


@router.post("", status_code=201)
def create_lead(body: LeadCreate, user: User = AgentUser, db: Session = Depends(get_db),
                allow_duplicate: bool = Query(False)):
    _check_agent(db, user, body.assigned_agent_id)
    dups = find_duplicates(db, user.workspace_id, body.email, body.phone or body.whatsapp_number)
    if dups and not allow_duplicate:
        raise HTTPException(409, {"message": "Possible duplicate lead",
                                  "duplicates": [{"id": d.id, "name": d.name, "email": d.email, "phone": d.phone,
                                                  "status": d.status} for d in dups]})
    lead = Lead(workspace_id=user.workspace_id, **body.model_dump())
    db.add(lead)
    db.flush()
    newly = apply_qualification(db, lead)
    log_activity(db, user.workspace_id, "lead_created", f"Lead created by {user.full_name}", lead_id=lead.id,
                 actor_type="user", actor_id=user.id)
    audit(db, user.workspace_id, "lead.create", user_id=user.id, entity_type="lead", entity_id=lead.id)
    automation.emit(db, user.workspace_id, "lead.created", "lead", lead.id, {"source": lead.source})
    if newly:
        automation.emit(db, user.workspace_id, "lead.qualified", "lead", lead.id, {"score": lead.score})
    if lead.requirements or lead.preferred_location:
        automation.emit(db, user.workspace_id, "requirement.created", "lead", lead.id, {})
    db.commit()
    db.refresh(lead)
    return LeadOut.model_validate(lead)


@router.get("/{lead_id}")
def get_lead(lead_id: int, user: User = CurrentUser, db: Session = Depends(get_db)):
    lead = get_owned(db, Lead, lead_id, user, "Lead")
    acts = db.scalars(select(Activity).where(Activity.lead_id == lead.id).order_by(Activity.created_at.desc()).limit(100))
    convs = db.scalars(select(Conversation).where(Conversation.lead_id == lead.id).order_by(Conversation.id.desc()))
    appts = db.scalars(select(Appointment).where(Appointment.lead_id == lead.id).order_by(Appointment.starts_at.desc()))
    return {
        "lead": LeadOut.model_validate(lead),
        "activities": [{"id": a.id, "type": a.type, "title": a.title, "description": a.description,
                        "actor_type": a.actor_type, "details": a.details, "created_at": a.created_at} for a in acts],
        "conversations": [{"id": c.id, "channel": c.channel, "mode": c.mode, "handled_by": c.handled_by,
                           "last_message_at": c.last_message_at, "messages": len(c.messages)} for c in convs],
        "appointments": [AppointmentOut.model_validate(a) for a in appts],
        "duplicates": [{"id": d.id, "name": d.name, "email": d.email, "phone": d.phone}
                       for d in find_duplicates(db, user.workspace_id, lead.email, lead.phone or lead.whatsapp_number, exclude_id=lead.id)],
    }


@router.patch("/{lead_id}")
def update_lead(lead_id: int, body: LeadUpdate, user: User = AgentUser, db: Session = Depends(get_db)):
    lead = get_owned(db, Lead, lead_id, user, "Lead")
    changes = body.model_dump(exclude_unset=True)
    if "assigned_agent_id" in changes:
        _check_agent(db, user, changes["assigned_agent_id"])
    old_status = lead.status
    for k, v in changes.items():
        setattr(lead, k, v)
    if "status" in changes and changes["status"] != old_status:
        log_activity(db, user.workspace_id, "status_changed",
                     f"Status: {old_status.replace('_', ' ')} → {lead.status.replace('_', ' ')}",
                     lead_id=lead.id, actor_type="user", actor_id=user.id)
        if lead.status == "contacted":
            lead.last_contact_at = utcnow()
        if lead.status == "qualified":
            automation.emit(db, user.workspace_id, "lead.qualified", "lead", lead.id, {"manual": True})
    if "assigned_agent_id" in changes:
        agent = db.get(User, lead.assigned_agent_id) if lead.assigned_agent_id else None
        log_activity(db, user.workspace_id, "lead_assigned", f"Assigned to {agent.full_name if agent else 'nobody'}",
                     lead_id=lead.id, actor_type="user", actor_id=user.id)
    if REQ_FIELDS & set(changes):
        lead.score, lead.score_reasons = score_lead(db, lead)
        automation.emit(db, user.workspace_id, "requirement.created", "lead", lead.id, {"updated": sorted(REQ_FIELDS & set(changes))})
    audit(db, user.workspace_id, "lead.update", user_id=user.id, entity_type="lead", entity_id=lead.id,
          details={"fields": sorted(changes)})
    db.commit()
    db.refresh(lead)
    return LeadOut.model_validate(lead)


@router.delete("/{lead_id}", status_code=204)
def delete_lead(lead_id: int, user: User = ManagerUser, db: Session = Depends(get_db)):
    lead = get_owned(db, Lead, lead_id, user, "Lead")
    audit(db, user.workspace_id, "lead.delete", user_id=user.id, entity_type="lead", entity_id=lead.id, details={"name": lead.name})
    db.delete(lead)
    db.commit()


@router.post("/{lead_id}/summary")
def ai_summary(lead_id: int, request: Request, user: User = AgentUser, db: Session = Depends(get_db)):
    enforce(request, "ai", get_settings().rate_limit_ai_per_minute, identity=f"u{user.id}")
    lead = get_owned(db, Lead, lead_id, user, "Lead")
    try:
        s = summarize_lead(db, lead)
    except AIProviderError as exc:
        raise HTTPException(502, str(exc))
    lead.ai_summary = f"{s.summary}\n\nNext best action: {s.next_best_action}"
    log_activity(db, user.workspace_id, "ai_summary", "AI summary generated", lead_id=lead.id, actor_type="ai")
    db.commit()
    return {"summary": s.summary, "next_best_action": s.next_best_action}


@router.post("/{lead_id}/qualify")
def qualify(lead_id: int, user: User = AgentUser, db: Session = Depends(get_db)):
    lead = get_owned(db, Lead, lead_id, user, "Lead")
    before = lead.status
    newly = apply_qualification(db, lead)
    log_activity(db, user.workspace_id, "lead_scored", f"Lead re-scored: {lead.score}/100", lead_id=lead.id,
                 actor_type="user", actor_id=user.id, details={"reasons": lead.score_reasons})
    if newly and before != "qualified":
        automation.emit(db, user.workspace_id, "lead.qualified", "lead", lead.id, {"score": lead.score})
    db.commit()
    return {"score": lead.score, "reasons": lead.score_reasons, "status": lead.status, "newly_qualified": newly}


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    type: str = Field(default="note", pattern=r"^(note|call|email|meeting)$")


@router.post("/{lead_id}/activities", status_code=201)
def add_activity(lead_id: int, body: NoteIn, user: User = AgentUser, db: Session = Depends(get_db)):
    lead = get_owned(db, Lead, lead_id, user, "Lead")
    titles = {"note": "Note added", "call": "Call logged", "email": "Email logged", "meeting": "Meeting logged"}
    a = log_activity(db, user.workspace_id, body.type, f"{titles[body.type]} by {user.full_name}", lead_id=lead.id,
                     actor_type="user", actor_id=user.id, description=body.text)
    if body.type in ("call", "email", "meeting"):
        lead.last_contact_at = utcnow()
        if lead.status == "new":
            lead.status = "contacted"
    db.commit()
    return {"id": a.id}


@router.post("/{lead_id}/merge/{other_id}")
def merge(lead_id: int, other_id: int, user: User = ManagerUser, db: Session = Depends(get_db)):
    if lead_id == other_id:
        raise HTTPException(422, "Cannot merge a lead into itself")
    keep = get_owned(db, Lead, lead_id, user, "Lead")
    drop = get_owned(db, Lead, other_id, user, "Lead")
    for f in ("email", "phone", "whatsapp_number", "budget_min", "budget_max", "preferred_location", "property_type",
              "bedrooms", "listing_type", "requirements", "assigned_agent_id", "notes"):
        if getattr(keep, f) in (None, "") and getattr(drop, f) not in (None, ""):
            setattr(keep, f, getattr(drop, f))
    keep.whatsapp_opt_in = keep.whatsapp_opt_in or drop.whatsapp_opt_in
    keep.email_opt_in = keep.email_opt_in or drop.email_opt_in
    for model in (Activity, Conversation, Appointment):
        db.execute(update(model).where(model.lead_id == drop.id).values(lead_id=keep.id))
    log_activity(db, user.workspace_id, "lead_merged", f"Merged duplicate lead '{drop.name}' (#{drop.id})",
                 lead_id=keep.id, actor_type="user", actor_id=user.id)
    audit(db, user.workspace_id, "lead.merge", user_id=user.id, entity_type="lead", entity_id=keep.id, details={"merged": drop.id})
    db.delete(drop)
    db.flush()
    apply_qualification(db, keep)
    db.commit()
    return LeadOut.model_validate(keep)
