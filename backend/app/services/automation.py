"""Automation engine.

Events (lead.created, lead.qualified, requirement.created, viewing.requested, property.created,
schedule.daily) create WorkflowExecution rows. After the triggering transaction commits, each execution
runs on one of two engines:

  * n8n               — when N8N_WEBHOOK_BASE_URL is set and the workflow has a webhook path. We POST a signed
                        payload to the n8n webhook; n8n orchestrates and calls back into our signed action
                        API (/api/v1/automation/n8n/actions/*) and completion callback.
  * local_simulation  — clearly-labelled in-process runner used when n8n is not configured. It executes the
                        same step handlers, so CRM side-effects are real; outbound messages follow their own
                        live/simulated rules.
"""
from __future__ import annotations

import json
import threading
import time
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import hmac_sha256_hex
from app.db.session import SessionLocal
from app.models import (
    Appointment, Conversation, GeneratedContent, Lead, Message, Property, User, Workflow, WorkflowExecution, utcnow,
)
from app.services.activity import log_activity

log = get_logger(__name__)

WORKFLOW_DEFINITIONS: list[dict] = [
    {
        "key": "new_lead", "name": "New Lead Automation", "trigger_type": "event", "trigger_event": "lead.created",
        "description": "Analyse every new lead, score it, update the CRM, assign an agent and notify them.",
        "n8n_webhook_path": "estateflow-new-lead",
        "steps": [
            {"id": "analyze", "name": "Analyse lead (AI summary)", "action": "analyze_lead"},
            {"id": "score", "name": "Assign lead score & qualify", "action": "score_and_save"},
            {"id": "assign", "name": "Assign sales agent", "action": "assign_agent"},
            {"id": "notify", "name": "Notify sales agent", "action": "notify_agent"},
        ],
    },
    {
        "key": "whatsapp_followup", "name": "WhatsApp Follow-up", "trigger_type": "event", "trigger_event": "lead.qualified",
        "description": "Send a personalised WhatsApp follow-up to qualified leads — only with consent, and only via "
                       "an approved template outside the 24-hour window.",
        "n8n_webhook_path": "estateflow-whatsapp-followup",
        "steps": [
            {"id": "generate", "name": "Generate personalised message", "action": "generate_followup"},
            {"id": "consent", "name": "Check consent & messaging permissions", "action": "check_consent"},
            {"id": "send", "name": "Send via WhatsApp Cloud API", "action": "send_whatsapp_followup"},
            {"id": "record", "name": "Record delivery status", "action": "record_delivery"},
        ],
    },
    {
        "key": "property_matching", "name": "Property Matching", "trigger_type": "event", "trigger_event": "requirement.created",
        "description": "When a lead's requirements are captured or change, search inventory, rank matches and send them.",
        "n8n_webhook_path": "estateflow-property-matching",
        "steps": [
            {"id": "search", "name": "Search property database", "action": "search_for_lead"},
            {"id": "rank", "name": "Rank relevant properties", "action": "rank_matches"},
            {"id": "send", "name": "Send recommendations", "action": "send_recommendations"},
        ],
    },
    {
        "key": "appointment", "name": "Appointment Automation", "trigger_type": "event", "trigger_event": "viewing.requested",
        "description": "Check the agent's calendar, confirm the booking, send confirmation and notify the agent.",
        "n8n_webhook_path": "estateflow-appointment",
        "steps": [
            {"id": "slots", "name": "Check available slots", "action": "check_slots"},
            {"id": "book", "name": "Create / confirm booking", "action": "confirm_booking"},
            {"id": "confirm", "name": "Send confirmation to customer", "action": "send_appointment_confirmation"},
            {"id": "notify", "name": "Notify assigned agent", "action": "notify_agent_appointment"},
        ],
    },
    {
        "key": "marketing_content", "name": "Marketing Content Automation", "trigger_type": "event", "trigger_event": "property.created",
        "description": "Generate a description, social captions and a video script for every new listing as drafts for review.",
        "n8n_webhook_path": "estateflow-marketing-content",
        "steps": [
            {"id": "desc", "name": "Generate property description", "action": "gen_description"},
            {"id": "social", "name": "Generate social media captions", "action": "gen_social"},
            {"id": "video", "name": "Generate video script", "action": "gen_video"},
            {"id": "review", "name": "Create drafts for review", "action": "queue_review"},
        ],
    },
    {
        "key": "daily_report", "name": "Daily Sales Report", "trigger_type": "schedule", "trigger_event": "schedule.daily",
        "description": "Every morning: collect CRM statistics, generate a summary and email it to managers.",
        "n8n_webhook_path": "estateflow-daily-report",
        "steps": [
            {"id": "collect", "name": "Collect CRM statistics", "action": "collect_stats"},
            {"id": "summary", "name": "Generate summary", "action": "summarize_report"},
            {"id": "prepare", "name": "Prepare & distribute report", "action": "distribute_report"},
        ],
    },
]

TRIGGER_ENTITY = {"lead.created": "lead", "lead.qualified": "lead", "requirement.created": "lead",
                  "viewing.requested": "appointment", "property.created": "property", "schedule.daily": None}


class StepHalt(Exception):
    """Stop the workflow early without failing (e.g. no consent)."""


class StepResult(dict):
    pass


def n8n_configured() -> bool:
    return bool(get_settings().n8n_webhook_base_url)


def resolve_engine(wf: Workflow) -> str:
    if wf.engine == "local":
        return "local_simulation"
    if n8n_configured() and wf.n8n_webhook_path:
        return "n8n"
    if wf.engine == "n8n":
        return "n8n"  # forced: will fail with a clear error when not configured
    return "local_simulation"


# ---------------------------------------------------------------- event bus

def emit(db: Session, workspace_id: int, event_name: str, entity_type: str | None, entity_id: int | None,
         payload: dict | None = None, *, triggered_by: str = "event") -> list[WorkflowExecution]:
    wfs = list(db.scalars(select(Workflow).where(
        Workflow.workspace_id == workspace_id, Workflow.trigger_event == event_name, Workflow.enabled.is_(True))))
    execs = [create_execution(db, wf, entity_type, entity_id, payload or {}, triggered_by=triggered_by) for wf in wfs]
    return execs


def create_execution(db: Session, wf: Workflow, entity_type: str | None, entity_id: int | None, payload: dict, *,
                     triggered_by: str, retry_of: WorkflowExecution | None = None) -> WorkflowExecution:
    ex = WorkflowExecution(
        workspace_id=wf.workspace_id, workflow_id=wf.id, status="queued", engine_used=resolve_engine(wf),
        trigger_event=wf.trigger_event, triggered_by=triggered_by, entity_type=entity_type, entity_id=entity_id,
        input=payload, steps=[], output={}, attempt=(retry_of.attempt + 1) if retry_of else 1,
        retry_of_id=retry_of.id if retry_of else None,
    )
    db.add(ex)
    db.flush()
    db.info.setdefault("ef_pending_executions", []).append(ex.id)
    return ex


_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="workflow")
_sync_mode = threading.local()
RUN_SYNC = False  # tests set True so executions complete before the request returns


@event.listens_for(SessionLocal, "after_commit")
def _dispatch_after_commit(session: Session) -> None:
    ids = session.info.pop("ef_pending_executions", [])
    for ex_id in ids:
        if RUN_SYNC:
            run_execution(ex_id)
        else:
            _pool.submit(run_execution, ex_id)


@event.listens_for(SessionLocal, "after_rollback")
def _drop_after_rollback(session: Session) -> None:
    session.info.pop("ef_pending_executions", None)


# ---------------------------------------------------------------- runners

def run_execution(execution_id: int) -> None:
    db = SessionLocal()
    try:
        ex = db.get(WorkflowExecution, execution_id)
        if not ex or ex.status not in ("queued",):
            return
        wf = ex.workflow
        ex.started_at = utcnow()
        wf.last_run_at = ex.started_at
        if ex.engine_used == "n8n":
            _dispatch_n8n(db, ex, wf)
        else:
            _run_local(db, ex, wf)
        db.commit()
    except Exception:
        db.rollback()
        log.exception("Workflow execution %s crashed", execution_id)
        try:
            ex = db.get(WorkflowExecution, execution_id)
            if ex:
                ex.status, ex.error, ex.finished_at = "failed", "Internal error while running workflow", utcnow()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def sign(body: bytes) -> str:
    secret = get_settings().n8n_shared_secret or ""
    return "sha256=" + hmac_sha256_hex(secret, body)


def _dispatch_n8n(db: Session, ex: WorkflowExecution, wf: Workflow) -> None:
    s = get_settings()
    if not s.n8n_webhook_base_url:
        _finish(ex, "failed", "Workflow is set to run on n8n but N8N_WEBHOOK_BASE_URL is not configured.")
        return
    url = f"{s.n8n_webhook_base_url.rstrip('/')}/{wf.n8n_webhook_path}"
    body = json.dumps({
        "execution_id": ex.id, "workspace_id": ex.workspace_id, "workflow_key": wf.key, "event": ex.trigger_event,
        "entity_type": ex.entity_type, "entity_id": ex.entity_id, "input": ex.input,
        "steps": [st["action"] for st in wf.steps],
        "actions_url": f"{s.api_base_url.rstrip('/')}/api/v1/automation/n8n/actions",
        "callback_url": f"{s.api_base_url.rstrip('/')}/api/v1/automation/n8n/executions/{ex.id}/complete",
    }, default=str, separators=(",", ":"), ensure_ascii=False).encode()  # compact: n8n can re-verify via JSON.stringify
    # Commit "dispatched" (with its step record) BEFORE calling n8n: n8n starts calling the step endpoints as
    # soon as it receives the webhook, and those calls require this state and append to ex.steps.
    ex.status = "dispatched"
    ex.steps = [{"id": "dispatch", "name": "Dispatched to n8n webhook", "status": "success",
                 "detail": f"POST {wf.n8n_webhook_path}"}]
    db.commit()
    t0 = time.perf_counter()
    failure: tuple[str, str] | None = None
    try:
        with httpx.Client(timeout=15) as c:
            r = c.post(url, content=body, headers={"content-type": "application/json",
                                                   "x-estateflow-signature": sign(body)})
        if r.status_code >= 300:
            failure = (f"HTTP {r.status_code}: {r.text[:200]}", f"n8n webhook returned HTTP {r.status_code}")
    except httpx.HTTPError as exc:
        failure = (f"{type(exc).__name__}: n8n unreachable at {s.n8n_webhook_base_url}",
                   f"n8n unreachable ({type(exc).__name__}). Retry once n8n is running.")
    ms = int((time.perf_counter() - t0) * 1000)
    db.refresh(ex)  # n8n may already have recorded steps; never overwrite them
    first, *rest = ex.steps
    if failure:
        ex.steps = [{**first, "name": "Dispatch to n8n", "status": "failed", "duration_ms": ms, "detail": failure[0]}, *rest]
        _finish(ex, "failed", failure[1])
    else:
        ex.steps = [{**first, "duration_ms": ms, "detail": f"{first['detail']} → HTTP {r.status_code}"}, *rest]


def _finish(ex: WorkflowExecution, status: str, error: str | None = None) -> None:
    ex.status, ex.error, ex.finished_at = status, error, utcnow()
    if ex.started_at:
        ex.duration_ms = int((ex.finished_at - ex.started_at).total_seconds() * 1000)


def _run_local(db: Session, ex: WorkflowExecution, wf: Workflow) -> None:
    ex.status = "running"
    ctx: dict[str, Any] = {"data": {}}
    steps: list[dict] = []
    for step in wf.steps:
        rec = run_step(db, ex, step["action"], ctx, step_id=step["id"], step_name=step["name"])
        steps.append(rec)
        ex.steps = list(steps)
        if rec["status"] == "failed":
            _finish(ex, "failed", f"Step '{step['name']}' failed: {rec['detail']}")
            break
        if rec["status"] == "halted":
            for rest in wf.steps[len(steps):]:
                steps.append({"id": rest["id"], "name": rest["name"], "status": "skipped",
                              "detail": "Skipped — workflow halted by previous step"})
            ex.steps = list(steps)
            break
    else:
        pass
    if ex.status == "running":
        ex.output = {k: v for k, v in ctx["data"].items() if _jsonable(v)}
        _finish(ex, "succeeded")


def _jsonable(v) -> bool:
    try:
        json.dumps(v)
        return True
    except TypeError:
        return False


def run_step(db: Session, ex: WorkflowExecution, action: str, ctx: dict, *, step_id: str | None = None,
             step_name: str | None = None) -> dict:
    handler = ACTIONS.get(action)
    t0 = time.perf_counter()
    rec = {"id": step_id or action, "name": step_name or action, "action": action,
           "started_at": utcnow().isoformat()}
    if not handler:
        return {**rec, "status": "failed", "detail": f"Unknown action {action}", "duration_ms": 0}
    try:
        with db.begin_nested():
            res = handler(db, ex, ctx) or {}
        rec.update(status=res.pop("status", "success"), detail=res.pop("detail", "OK"), output=res)
    except StepHalt as h:
        rec.update(status="halted", detail=str(h))
    except Exception as exc:  # recorded in the step log; surfaced in the UI
        log.warning("Step %s failed: %s", action, exc)
        rec.update(status="failed", detail=f"{type(exc).__name__}: {exc}", trace=traceback.format_exc(limit=3)[-800:])
    rec["duration_ms"] = int((time.perf_counter() - t0) * 1000)
    return rec


# ---------------------------------------------------------------- step handlers

def _lead(db: Session, ex: WorkflowExecution) -> Lead:
    lead_id = ex.entity_id if ex.entity_type == "lead" else ex.input.get("lead_id")
    lead = db.get(Lead, lead_id) if lead_id else None
    if not lead or lead.workspace_id != ex.workspace_id:
        raise ValueError("Lead not found for this execution")
    return lead


def _appointment(db: Session, ex: WorkflowExecution) -> Appointment:
    appt = db.get(Appointment, ex.entity_id) if ex.entity_type == "appointment" else None
    if not appt or appt.workspace_id != ex.workspace_id:
        raise ValueError("Appointment not found for this execution")
    return appt


def _property(db: Session, ex: WorkflowExecution) -> Property:
    p = db.get(Property, ex.entity_id) if ex.entity_type == "property" else None
    if not p or p.workspace_id != ex.workspace_id:
        raise ValueError("Property not found for this execution")
    return p


def a_analyze_lead(db, ex, ctx):
    from app.services.leads import summarize_lead
    lead = _lead(db, ex)
    s = summarize_lead(db, lead)
    lead.ai_summary = f"{s.summary}\n\nNext best action: {s.next_best_action}"
    ctx["data"]["summary"] = s.summary
    return {"detail": "AI summary saved to CRM", "next_best_action": s.next_best_action}


def a_score_and_save(db, ex, ctx):
    from app.services.leads import apply_qualification
    lead = _lead(db, ex)
    before = lead.status
    newly = apply_qualification(db, lead)
    ctx["data"]["score"] = lead.score
    log_activity(db, ex.workspace_id, "lead_scored", f"Lead scored {lead.score}/100 by workflow",
                 lead_id=lead.id, actor_type="workflow", details={"reasons": lead.score_reasons, "execution_id": ex.id})
    if newly and before != "qualified":
        log_activity(db, ex.workspace_id, "lead_qualified", f"Lead qualified (score {lead.score})",
                     lead_id=lead.id, actor_type="workflow")
        emit(db, ex.workspace_id, "lead.qualified", "lead", lead.id, {"score": lead.score})
    return {"detail": f"Score {lead.score}/100 · status '{lead.status}'", "score": lead.score, "lead_status": lead.status}


def a_assign_agent(db, ex, ctx):
    from app.services.leads import pick_agent
    lead = _lead(db, ex)
    if lead.assigned_agent_id:
        agent = db.get(User, lead.assigned_agent_id)
        return {"detail": f"Already assigned to {agent.full_name if agent else 'agent'}", "agent_id": lead.assigned_agent_id}
    agent = pick_agent(db, ex.workspace_id)
    if not agent:
        return {"status": "skipped", "detail": "No active agents in workspace"}
    lead.assigned_agent_id = agent.id
    log_activity(db, ex.workspace_id, "lead_assigned", f"Assigned to {agent.full_name}", lead_id=lead.id, actor_type="workflow")
    return {"detail": f"Assigned to {agent.full_name} (lowest open-lead load)", "agent_id": agent.id}


def _notify(db, ex, agent: User | None, subject: str, body: str, lead_id: int | None) -> dict:
    from app.services.email import send_email
    if not agent:
        return {"status": "skipped", "detail": "No agent assigned"}
    res = send_email(agent.email, subject, body)
    log_activity(db, ex.workspace_id, "agent_notified", f"{agent.full_name} notified ({res['status']})",
                 lead_id=lead_id, actor_type="workflow", description=subject, details={"channel": "email", **res})
    return {"status": {"sent": "success", "simulated": "simulated", "failed": "failed"}[res["status"]],
            "detail": res["detail"], "channel": "email"}


def a_notify_agent(db, ex, ctx):
    lead = _lead(db, ex)
    agent = db.get(User, lead.assigned_agent_id) if lead.assigned_agent_id else None
    body = (f"New lead: {lead.name}\nScore: {lead.score}/100 ({lead.status})\nRequirements: {lead.requirements or '-'}\n"
            f"Phone: {lead.phone or lead.whatsapp_number or '-'}\nEmail: {lead.email or '-'}\n\n{lead.ai_summary or ''}")
    return _notify(db, ex, agent, f"[EstateFlow] New lead assigned: {lead.name}", body, lead.id)


def a_generate_followup(db, ex, ctx):
    from app.services.ai.provider import get_provider
    from app.services.property_search import fmt_aed
    lead = _lead(db, ex)
    agent = db.get(User, lead.assigned_agent_id) if lead.assigned_agent_id else None
    first = lead.name.split()[0] if lead.name else "there"

    def mock():
        what = lead.requirements or "your property search"
        return (f"Hi {first}, this is {agent.full_name.split()[0] if agent else 'the team'} from EstateFlow Realty. "
                f"Thank you for your enquiry about {what}. I've shortlisted options that fit"
                f"{' your budget of ' + fmt_aed(lead.budget_max) if lead.budget_max else ''}. "
                f"Would you like to arrange a viewing this week? Reply STOP to opt out.")

    msg = get_provider().text(
        "Write a short, friendly WhatsApp follow-up (max 60 words) from a Dubai property agent. Use only the given "
        "facts; do not mention specific properties or prices not provided. End with 'Reply STOP to opt out.'",
        f"Lead first name: {first}; agent: {agent.full_name if agent else 'EstateFlow team'}; "
        f"requirements: {lead.requirements}; budget: {lead.budget_max}", mock)
    ctx["data"]["message"] = msg
    return {"detail": "Message generated", "message": msg}


def a_check_consent(db, ex, ctx):
    lead = _lead(db, ex)
    number = lead.whatsapp_number or lead.phone
    if not lead.whatsapp_opt_in:
        log_activity(db, ex.workspace_id, "followup_blocked", "WhatsApp follow-up blocked: no consent on record",
                     lead_id=lead.id, actor_type="workflow")
        raise StepHalt("No WhatsApp opt-in recorded for this lead — message not sent")
    if not number:
        raise StepHalt("Lead has no WhatsApp number")
    ctx["data"]["to"] = number
    return {"detail": f"Opt-in recorded; number on file ({number[:5]}…)"}


def _lead_conversation(db: Session, lead: Lead) -> Conversation:
    from app.services.whatsapp import get_or_create_conversation, live_configured
    from app.services.leads import normalize_phone
    wa = normalize_phone(lead.whatsapp_number or lead.phone) or ""
    mode = "live" if live_configured() and not lead.is_demo else "simulation"
    conv = get_or_create_conversation(db, lead.workspace_id, wa, lead.name, mode)
    conv.lead_id = lead.id
    return conv


def a_send_whatsapp_followup(db, ex, ctx):
    from app.services.whatsapp import send_message, within_service_window
    lead = _lead(db, ex)
    conv = _lead_conversation(db, lead)
    s = get_settings()
    template = None
    if conv.mode == "live" and not within_service_window(conv):
        if not s.whatsapp_followup_template:
            raise ValueError("Outside the 24h window and WHATSAPP_FOLLOWUP_TEMPLATE is not configured")
        template = {"name": s.whatsapp_followup_template, "language": s.whatsapp_template_language,
                    "body_params": [lead.name.split()[0]]}
    if "message" not in ctx["data"]:
        a_generate_followup(db, ex, ctx)
    msg = send_message(db, conv, ctx["data"]["message"], sender="system", template=template)
    ctx["data"]["message_id"] = msg.id
    ctx["data"]["delivery_status"] = msg.status
    if msg.status == "failed":
        raise ValueError(msg.error or "WhatsApp send failed")
    return {"status": "simulated" if msg.status == "simulated" else "success",
            "detail": ("Simulation mode — message recorded, NOT sent to WhatsApp" if msg.status == "simulated"
                       else f"Accepted by WhatsApp Cloud API (wamid {msg.external_id})"),
            "message_id": msg.id, "conversation_id": conv.id}


def a_record_delivery(db, ex, ctx):
    lead = _lead(db, ex)
    status = ctx["data"].get("delivery_status", "unknown")
    lead.last_contact_at = utcnow()
    if lead.status == "new":
        lead.status = "contacted"
    log_activity(db, ex.workspace_id, "whatsapp_followup", f"WhatsApp follow-up {status}",
                 lead_id=lead.id, actor_type="workflow", details={"message_id": ctx["data"].get("message_id")})
    return {"detail": f"Delivery status '{status}' recorded; delivery receipts update via webhook", "status_recorded": status}


def a_search_for_lead(db, ex, ctx):
    from app.services.property_search import SearchCriteria, search_properties
    lead = _lead(db, ex)
    c = SearchCriteria(location=lead.preferred_location, property_type=lead.property_type, bedrooms=lead.bedrooms,
                       budget_min=lead.budget_min, budget_max=lead.budget_max, listing_type=lead.listing_type,
                       query_text=lead.requirements)
    if not c.has_any():
        raise StepHalt("Lead has no searchable requirements")
    matches, relaxed = search_properties(db, ex.workspace_id, c, limit=5)
    ctx["data"]["_matches"] = matches
    ctx["data"]["relaxed"] = relaxed
    return {"detail": f"{len(matches)} candidate(s){' (relaxed filters)' if relaxed else ''}",
            "candidates": [m.property.reference for m in matches]}


def _matches(db, ex, ctx) -> list:
    """Step inputs are rebuilt when steps run in separate calls (n8n orchestrates step-by-step)."""
    if "_matches" not in ctx["data"]:
        a_search_for_lead(db, ex, ctx)
    return ctx["data"]["_matches"]


def a_rank_matches(db, ex, ctx):
    matches = _matches(db, ex, ctx)
    if not matches:
        raise StepHalt("No available properties match — nothing to send")
    top = matches[:3]
    ctx["data"]["recommended"] = [{"reference": m.property.reference, "score": m.score, "reasons": m.reasons} for m in top]
    return {"detail": "Top: " + ", ".join(f"{m.property.reference} ({m.score:.2f})" for m in top)}


def a_send_recommendations(db, ex, ctx):
    from app.services.email import send_email
    from app.services.property_search import fmt_aed
    from app.services.whatsapp import send_message
    lead = _lead(db, ex)
    top = _matches(db, ex, ctx)[:3]
    if not top:
        raise StepHalt("No matches to send")
    lines = [f"Hi {lead.name.split()[0]}, here are properties matching your requirements:"]
    for i, m in enumerate(top, 1):
        p = m.property
        lines.append(f"{i}. {p.title} ({p.reference}) — {fmt_aed(p.price_aed)}{'/yr' if p.listing_type == 'rent' else ''}")
    lines.append("Reply with the number to book a viewing.")
    text = "\n".join(lines)
    refs = [m.property.reference for m in top]
    if lead.whatsapp_opt_in and (lead.whatsapp_number or lead.phone):
        conv = _lead_conversation(db, lead)
        msg = send_message(db, conv, text, sender="system", message_type="property_recommendation",
                           payload={"recommendations": refs})
        if msg.status == "failed":
            raise ValueError(msg.error)
        channel, status = "whatsapp", msg.status
    elif lead.email_opt_in and lead.email:
        r = send_email(lead.email, "Properties matching your search", text)
        if r["status"] == "failed":
            raise ValueError(r["detail"])
        channel, status = "email", r["status"]
    else:
        channel, status = "agent_task", "prepared"
    log_activity(db, ex.workspace_id, "recommendation", f"{len(refs)} recommendations {status} via {channel}",
                 lead_id=lead.id, actor_type="workflow", details={"refs": refs})
    return {"status": "simulated" if status == "simulated" else "success",
            "detail": (f"Sent via {channel} ({status})" if channel != "agent_task"
                       else "No messaging consent — recommendations saved to lead timeline for the agent"),
            "channel": channel, "refs": refs}


def a_check_slots(db, ex, ctx):
    from app.services.appointments import fmt_gst, has_conflict, next_free_slot, within_hours
    appt = _appointment(db, ex)
    clash = has_conflict(db, ex.workspace_id, appt.agent_id, appt.starts_at, appt.ends_at, exclude_id=appt.id)
    if clash or not within_hours(appt.starts_at, appt.ends_at):
        new_start = next_free_slot(db, ex.workspace_id, appt.agent_id, after=appt.starts_at)
        dur = appt.ends_at - appt.starts_at
        old = fmt_gst(appt.starts_at)
        appt.starts_at, appt.ends_at = new_start, new_start + dur
        return {"detail": f"Requested slot {old} unavailable; moved to {fmt_gst(new_start)}", "moved": True}
    return {"detail": f"Slot {fmt_gst(appt.starts_at)} is free", "moved": False}


def a_confirm_booking(db, ex, ctx):
    appt = _appointment(db, ex)
    if appt.status == "cancelled":
        raise StepHalt("Appointment was cancelled")
    appt.status = "confirmed"
    if appt.lead_id:
        lead = db.get(Lead, appt.lead_id)
        if lead and lead.status in ("new", "contacted", "qualified"):
            lead.status = "viewing_scheduled"
        log_activity(db, ex.workspace_id, "viewing_confirmed", "Viewing confirmed", lead_id=appt.lead_id,
                     property_id=appt.property_id, actor_type="workflow", details={"appointment_id": appt.id})
    return {"detail": f"Appointment #{appt.id} confirmed"}


def a_send_appointment_confirmation(db, ex, ctx):
    from app.services.appointments import fmt_gst
    from app.services.email import send_email
    from app.services.whatsapp import send_message
    appt = _appointment(db, ex)
    lead = db.get(Lead, appt.lead_id) if appt.lead_id else None
    prop = appt.property
    text = (f"Hi {appt.customer_name.split()[0]}, your viewing of {prop.title if prop else 'the property'}"
            f"{' (' + prop.reference + ')' if prop else ''} is confirmed for {fmt_gst(appt.starts_at)}"
            f"{' with ' + appt.agent.full_name if appt.agent else ''}. Reply here to reschedule.")
    if lead and lead.whatsapp_opt_in and (lead.whatsapp_number or lead.phone):
        msg = send_message(db, _lead_conversation(db, lead), text, sender="system")
        appt.confirmation_status = msg.status
        if msg.status == "failed":
            raise ValueError(msg.error)
    elif appt.customer_email and (lead is None or lead.email_opt_in):
        r = send_email(appt.customer_email, "Viewing confirmed", text)
        appt.confirmation_status = r["status"]
    else:
        appt.confirmation_status = "skipped_no_consent"
        return {"status": "skipped", "detail": "No messaging consent — agent should confirm by phone"}
    return {"status": "simulated" if appt.confirmation_status == "simulated" else "success",
            "detail": f"Confirmation {appt.confirmation_status}", "message": text}


def a_notify_agent_appointment(db, ex, ctx):
    from app.services.appointments import fmt_gst
    appt = _appointment(db, ex)
    body = (f"Viewing confirmed: {appt.customer_name} ({appt.customer_phone or '-'})\n"
            f"Property: {appt.property.reference + ' ' + appt.property.title if appt.property else '-'}\n"
            f"When: {fmt_gst(appt.starts_at)}")
    return _notify(db, ex, appt.agent, f"[EstateFlow] Viewing {fmt_gst(appt.starts_at)}", body, appt.lead_id)


def _gen(db, ex, ctx, content_type, tone="professional"):
    from app.services.marketing import generate_content
    p = _property(db, ex)
    gc = generate_content(db, ex.workspace_id, p, content_type, tone, "en", execution_id=ex.id)
    ctx["data"].setdefault("content_ids", []).append(gc.id)
    return gc


def a_gen_description(db, ex, ctx):
    gc = _gen(db, ex, ctx, "property_description")
    return {"detail": f"Draft #{gc.id}: {gc.title}"}


def a_gen_social(db, ex, ctx):
    a = _gen(db, ex, ctx, "instagram_caption", "luxury")
    b = _gen(db, ex, ctx, "linkedin_post", "investor")
    return {"detail": f"Drafts #{a.id} (Instagram) and #{b.id} (LinkedIn)"}


def a_gen_video(db, ex, ctx):
    gc = _gen(db, ex, ctx, "video_script")
    return {"detail": f"Draft #{gc.id}: 30-second video script"}


def a_queue_review(db, ex, ctx):
    ids = ctx["data"].get("content_ids", [])
    p = _property(db, ex)
    log_activity(db, ex.workspace_id, "content_generated", f"{len(ids)} marketing drafts awaiting review for {p.reference}",
                 property_id=p.id, actor_type="workflow", details={"content_ids": ids})
    return {"detail": f"{len(ids)} drafts in Marketing Studio review queue (not published)"}


def collect_stats(db: Session, workspace_id: int, since: datetime) -> dict:
    def count(model, *conds):
        return db.scalar(select(func.count()).select_from(model).where(model.workspace_id == workspace_id, *conds)) or 0
    return {
        "period_start": since.isoformat(),
        "new_leads": count(Lead, Lead.created_at >= since),
        "qualified_leads_total": count(Lead, Lead.status == "qualified"),
        "converted_total": count(Lead, Lead.status == "converted"),
        "viewings_upcoming": count(Appointment, Appointment.status.in_(("requested", "confirmed")), Appointment.starts_at >= utcnow()),
        "followups_overdue": count(Lead, Lead.next_follow_up_at < utcnow(), Lead.status.not_in(("converted", "lost"))),
        "inbound_messages": count(Message, Message.direction == "inbound", Message.created_at >= since),
        "workflow_runs": count(WorkflowExecution, WorkflowExecution.created_at >= since),
        "workflow_failures": count(WorkflowExecution, WorkflowExecution.created_at >= since, WorkflowExecution.status == "failed"),
        "content_drafts_pending": count(GeneratedContent, GeneratedContent.status == "draft"),
    }


def a_collect_stats(db, ex, ctx):
    stats = collect_stats(db, ex.workspace_id, utcnow() - timedelta(days=1))
    ctx["data"]["stats"] = stats
    return {"detail": f"{stats['new_leads']} new leads, {stats['workflow_runs']} workflow runs in last 24h"}


def a_summarize_report(db, ex, ctx):
    from app.services.ai.provider import get_provider
    if "stats" not in ctx["data"]:
        a_collect_stats(db, ex, ctx)
    st = ctx["data"]["stats"]

    def mock():
        return (f"Daily sales report (last 24h): {st['new_leads']} new leads; {st['qualified_leads_total']} qualified leads "
                f"in pipeline; {st['converted_total']} converted to date. {st['viewings_upcoming']} upcoming viewings. "
                f"{st['followups_overdue']} follow-ups are overdue{' — prioritise these today' if st['followups_overdue'] else ''}. "
                f"{st['inbound_messages']} inbound customer messages. Automations ran {st['workflow_runs']} times "
                f"with {st['workflow_failures']} failure(s). {st['content_drafts_pending']} marketing drafts await approval.")

    summary = get_provider().text("Write a concise daily sales report for a Dubai real estate team using ONLY these numbers.",
                                  json.dumps(st), mock)
    ctx["data"]["summary"] = summary
    return {"detail": "Summary generated", "summary": summary}


def a_distribute_report(db, ex, ctx):
    from app.services.email import send_email
    managers = list(db.scalars(select(User).where(User.workspace_id == ex.workspace_id, User.role.in_(("admin", "manager")),
                                                  User.is_active.is_(True))))
    if "summary" not in ctx["data"]:
        a_summarize_report(db, ex, ctx)
    results = [send_email(m.email, "[EstateFlow] Daily sales report", ctx["data"]["summary"])["status"] for m in managers]
    log_activity(db, ex.workspace_id, "report_generated", "Daily sales report generated", actor_type="workflow",
                 description=ctx["data"]["summary"][:500], details={"execution_id": ex.id})
    simulated = results and all(r == "simulated" for r in results)
    return {"status": "simulated" if simulated else "success",
            "detail": f"Report saved; email to {len(managers)} manager(s): {', '.join(sorted(set(results))) or 'none'}"}


ACTIONS: dict[str, Callable] = {
    "analyze_lead": a_analyze_lead, "score_and_save": a_score_and_save, "assign_agent": a_assign_agent,
    "notify_agent": a_notify_agent, "generate_followup": a_generate_followup, "check_consent": a_check_consent,
    "send_whatsapp_followup": a_send_whatsapp_followup, "record_delivery": a_record_delivery,
    "search_for_lead": a_search_for_lead, "rank_matches": a_rank_matches, "send_recommendations": a_send_recommendations,
    "check_slots": a_check_slots, "confirm_booking": a_confirm_booking,
    "send_appointment_confirmation": a_send_appointment_confirmation, "notify_agent_appointment": a_notify_agent_appointment,
    "gen_description": a_gen_description, "gen_social": a_gen_social, "gen_video": a_gen_video, "queue_review": a_queue_review,
    "collect_stats": a_collect_stats, "summarize_report": a_summarize_report, "distribute_report": a_distribute_report,
}


def install_workflows(db: Session, workspace_id: int) -> None:
    existing = {w.key for w in db.scalars(select(Workflow).where(Workflow.workspace_id == workspace_id))}
    for d in WORKFLOW_DEFINITIONS:
        if d["key"] in existing:
            continue
        db.add(Workflow(workspace_id=workspace_id, key=d["key"], name=d["name"], description=d["description"],
                        trigger_type=d["trigger_type"], trigger_event=d["trigger_event"], steps=d["steps"],
                        n8n_webhook_path=d["n8n_webhook_path"], engine="auto", enabled=True, config={}))
    db.flush()
