"""Dashboard + analytics aggregations. Every number comes from a database query.

scope="all" includes seeded DEMO DATA; scope="recorded" counts only records created through the app
(assistant chats, WhatsApp, workflows, user actions) so measured activity is distinguishable from seed data.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import (
    Activity, Appointment, Conversation, GeneratedContent, Lead, Message, Workflow, WorkflowExecution, utcnow,
)
from app.services.appointments import GST

OPEN_STATUSES = ("new", "contacted", "qualified", "viewing_scheduled", "negotiation")
QUALIFIED_PLUS = ("qualified", "viewing_scheduled", "negotiation", "converted")


def _scope(model, scope: str):
    return [model.is_demo.is_(False)] if scope == "recorded" else []


def _count(db: Session, model, ws: int, *conds) -> int:
    return db.scalar(select(func.count()).select_from(model).where(model.workspace_id == ws, *conds)) or 0


def _day_series(start: date, end: date, rows: dict[date, int]) -> list[dict]:
    out, d = [], start
    while d <= end:
        out.append({"date": d.isoformat(), "count": rows.get(d, 0)})
        d += timedelta(days=1)
    return out


def _daily(db: Session, model, col, ws: int, start: datetime, end: datetime, *conds) -> dict[date, int]:
    rows = db.execute(select(col).where(model.workspace_id == ws, col >= start, col < end, *conds)).scalars()
    counts: dict[date, int] = defaultdict(int)
    for ts in rows:
        counts[ts.astimezone(GST).date()] += 1
    return counts


def dashboard(db: Session, ws: int) -> dict:
    now = utcnow()
    week_ago = now - timedelta(days=7)
    total = _count(db, Lead, ws)
    qualified = _count(db, Lead, ws, Lead.status.in_(QUALIFIED_PLUS))
    converted = _count(db, Lead, ws, Lead.status == "converted")
    exec_rows = dict(db.execute(select(WorkflowExecution.status, func.count()).where(
        WorkflowExecution.workspace_id == ws).group_by(WorkflowExecution.status)).all())
    ex_total = sum(exec_rows.values())
    ex_done = exec_rows.get("succeeded", 0) + exec_rows.get("failed", 0)

    start = (now - timedelta(days=29)).astimezone(GST).replace(hour=0, minute=0, second=0, microsecond=0)
    leads_daily = _daily(db, Lead, Lead.created_at, ws, start, now + timedelta(seconds=1))
    qual_daily = _daily(db, Lead, Lead.created_at, ws, start, now + timedelta(seconds=1), Lead.status.in_(QUALIFIED_PLUS))
    series = [{"date": d["date"], "leads": d["count"], "qualified": qual_daily.get(date.fromisoformat(d["date"]), 0)}
              for d in _day_series(start.date(), now.astimezone(GST).date(), leads_daily)]

    sources = [{"source": s, "count": c} for s, c in db.execute(
        select(Lead.source, func.count()).where(Lead.workspace_id == ws).group_by(Lead.source).order_by(func.count().desc())).all()]

    activities = list(db.scalars(select(Activity).where(Activity.workspace_id == ws).order_by(Activity.created_at.desc()).limit(12)))
    convs = list(db.scalars(select(Conversation).where(Conversation.workspace_id == ws)
                            .order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.id.desc()).limit(6)))
    executions = list(db.scalars(select(WorkflowExecution).where(WorkflowExecution.workspace_id == ws)
                                 .order_by(WorkflowExecution.created_at.desc()).limit(8)))

    due = list(db.scalars(select(Lead).where(Lead.workspace_id == ws, Lead.status.in_(OPEN_STATUSES),
                                             Lead.next_follow_up_at.is_not(None), Lead.next_follow_up_at <= now + timedelta(days=1))
                          .order_by(Lead.next_follow_up_at).limit(8)))
    to_confirm = list(db.scalars(select(Appointment).where(Appointment.workspace_id == ws, Appointment.status == "requested",
                                                           Appointment.starts_at >= now).order_by(Appointment.starts_at).limit(5)))
    drafts = _count(db, GeneratedContent, ws, GeneratedContent.status == "draft")
    failed_recent = _count(db, WorkflowExecution, ws, WorkflowExecution.status == "failed", WorkflowExecution.created_at >= week_ago)
    tasks = [{"type": "follow_up", "title": f"Follow up with {l.name}", "due_at": l.next_follow_up_at,
              "overdue": l.next_follow_up_at < now, "link": f"/leads/{l.id}"} for l in due]
    tasks += [{"type": "confirm_viewing", "title": f"Confirm viewing: {a.customer_name}", "due_at": a.starts_at,
               "overdue": False, "link": "/appointments"} for a in to_confirm]
    if drafts:
        tasks.append({"type": "review_content", "title": f"Review {drafts} marketing draft(s)", "due_at": None,
                      "overdue": False, "link": "/marketing"})
    if failed_recent:
        tasks.append({"type": "workflow_failure", "title": f"{failed_recent} failed workflow run(s) this week",
                      "due_at": None, "overdue": True, "link": "/automation"})

    def last_msg(c: Conversation):
        m = db.scalars(select(Message).where(Message.conversation_id == c.id).order_by(Message.id.desc()).limit(1)).first()
        return {"body": m.body[:140], "sender": m.sender, "status": m.status} if m else None

    return {
        "kpis": {
            "total_leads": total,
            "qualified_leads": qualified,
            "new_enquiries_7d": _count(db, Lead, ws, Lead.created_at >= week_ago),
            "followups_pending": _count(db, Lead, ws, Lead.status.in_(OPEN_STATUSES), Lead.next_follow_up_at.is_not(None),
                                        Lead.next_follow_up_at <= now + timedelta(days=1)),
            "followups_overdue": _count(db, Lead, ws, Lead.status.in_(OPEN_STATUSES), Lead.next_follow_up_at < now),
            "upcoming_viewings": _count(db, Appointment, ws, Appointment.status.in_(("requested", "confirmed")),
                                        Appointment.starts_at >= now),
            "conversion_rate": round(converted / total * 100, 1) if total else 0.0,
            "converted": converted,
            "ai_conversations": _count(db, Conversation, ws),
            "ai_messages": _count(db, Message, ws, Message.sender == "ai"),
            "automation_runs": ex_total,
            "automation_succeeded": exec_rows.get("succeeded", 0),
            "automation_failed": exec_rows.get("failed", 0),
            "automation_success_rate": round(exec_rows.get("succeeded", 0) / ex_done * 100, 1) if ex_done else None,
        },
        "leads_over_time": series,
        "lead_sources": sources,
        "recent_activities": [{"id": a.id, "type": a.type, "title": a.title, "description": a.description,
                               "actor_type": a.actor_type, "lead_id": a.lead_id, "created_at": a.created_at,
                               "is_demo": a.is_demo} for a in activities],
        "recent_conversations": [{"id": c.id, "channel": c.channel, "customer_name": c.customer_name or "Website visitor",
                                  "mode": c.mode, "handled_by": c.handled_by, "lead_id": c.lead_id,
                                  "last_message_at": c.last_message_at, "last_message": last_msg(c)} for c in convs],
        "recent_executions": [{"id": e.id, "workflow": e.workflow.name, "workflow_key": e.workflow.key, "status": e.status,
                               "engine_used": e.engine_used, "created_at": e.created_at, "duration_ms": e.duration_ms,
                               "is_demo": e.is_demo} for e in executions],
        "pending_tasks": tasks[:12],
        "demo_records": {"leads": _count(db, Lead, ws, Lead.is_demo.is_(True)),
                         "recorded_leads": _count(db, Lead, ws, Lead.is_demo.is_(False))},
    }


def analytics(db: Session, ws: int, start: datetime, end: datetime, scope: str = "all") -> dict:
    L = [Lead.created_at >= start, Lead.created_at < end, *_scope(Lead, scope)]
    total = _count(db, Lead, ws, *L)
    qualified = _count(db, Lead, ws, *L, Lead.status.in_(QUALIFIED_PLUS))
    converted = _count(db, Lead, ws, *L, Lead.status == "converted")

    by_source = [{"source": s, "leads": c, "qualified": q or 0} for s, c, q in db.execute(
        select(Lead.source, func.count(), func.sum(case((Lead.status.in_(QUALIFIED_PLUS), 1), else_=0)))
        .where(Lead.workspace_id == ws, *L).group_by(Lead.source).order_by(func.count().desc())).all()]
    by_status = [{"status": s, "count": c} for s, c in db.execute(
        select(Lead.status, func.count()).where(Lead.workspace_id == ws, *L).group_by(Lead.status)).all()]

    A = [Activity.created_at >= start, Activity.created_at < end, *_scope(Activity, scope)]
    rec_daily = _daily(db, Activity, Activity.created_at, ws, start, end, Activity.type == "recommendation", *_scope(Activity, scope))
    followups = dict(db.execute(select(Activity.type, func.count()).where(
        Activity.workspace_id == ws, *A, Activity.type.in_(("whatsapp_followup", "followup_blocked", "agent_notified",
                                                            "lead_contacted"))).group_by(Activity.type)).all())

    AP = [Appointment.created_at >= start, Appointment.created_at < end, *_scope(Appointment, scope)]
    appt_status = dict(db.execute(select(Appointment.status, func.count()).where(Appointment.workspace_id == ws, *AP)
                                  .group_by(Appointment.status)).all())
    viewed_leads = select(Appointment.lead_id).where(Appointment.workspace_id == ws, Appointment.status == "completed", *AP)
    viewed_converted = _count(db, Lead, ws, Lead.id.in_(viewed_leads), Lead.status == "converted")
    viewed_total = _count(db, Lead, ws, Lead.id.in_(viewed_leads))

    E = [WorkflowExecution.created_at >= start, WorkflowExecution.created_at < end, *_scope(WorkflowExecution, scope)]
    wf_rows = db.execute(select(Workflow.name, Workflow.key, WorkflowExecution.status, func.count())
                         .join(Workflow, Workflow.id == WorkflowExecution.workflow_id)
                         .where(WorkflowExecution.workspace_id == ws, *E)
                         .group_by(Workflow.name, Workflow.key, WorkflowExecution.status)).all()
    wf: dict[str, dict] = {}
    for name, key, status, c in wf_rows:
        w = wf.setdefault(key, {"workflow": name, "key": key, "succeeded": 0, "failed": 0, "other": 0})
        w["succeeded" if status == "succeeded" else "failed" if status == "failed" else "other"] += c
    engines = dict(db.execute(select(WorkflowExecution.engine_used, func.count()).where(
        WorkflowExecution.workspace_id == ws, *E).group_by(WorkflowExecution.engine_used)).all())

    conv_ids = select(Conversation.id).where(Conversation.workspace_id == ws, *_scope(Conversation, scope))
    M = [Message.created_at >= start, Message.created_at < end, Message.conversation_id.in_(conv_ids)]
    msg_daily_in = _daily(db, Message, Message.created_at, ws, start, end, Message.direction == "inbound", Message.conversation_id.in_(conv_ids))
    msg_daily_ai = _daily(db, Message, Message.created_at, ws, start, end, Message.sender == "ai", Message.conversation_id.in_(conv_ids))
    channel_rows = dict(db.execute(select(Conversation.channel, func.count(Message.id))
                                   .join(Message, Message.conversation_id == Conversation.id)
                                   .where(Conversation.workspace_id == ws, *M).group_by(Conversation.channel)).all())
    msg_status = dict(db.execute(select(Message.status, func.count()).where(
        Message.workspace_id == ws, *M, Message.direction == "outbound").group_by(Message.status)).all())

    G = [GeneratedContent.created_at >= start, GeneratedContent.created_at < end, *_scope(GeneratedContent, scope)]
    content = [{"content_type": t, "status": s, "count": c} for t, s, c in db.execute(
        select(GeneratedContent.content_type, GeneratedContent.status, func.count())
        .where(GeneratedContent.workspace_id == ws, *G).group_by(GeneratedContent.content_type, GeneratedContent.status)).all()]

    d0, d1 = start.astimezone(GST).date(), (end - timedelta(seconds=1)).astimezone(GST).date()
    conv_series = [{"date": d["date"], "inbound": d["count"], "ai_replies": msg_daily_ai.get(date.fromisoformat(d["date"]), 0)}
                   for d in _day_series(d0, d1, msg_daily_in)]
    return {
        "range": {"start": start, "end": end, "scope": scope},
        "summary": {"leads": total, "qualified": qualified, "converted": converted,
                    "qualification_rate": round(qualified / total * 100, 1) if total else None,
                    "conversion_rate": round(converted / total * 100, 1) if total else None},
        "lead_sources": by_source,
        "lead_statuses": by_status,
        "recommendations": {"total": sum(rec_daily.values()), "series": _day_series(d0, d1, rec_daily)},
        "followups": {"sent_or_simulated": followups.get("whatsapp_followup", 0),
                      "blocked_no_consent": followups.get("followup_blocked", 0),
                      "agent_notifications": followups.get("agent_notified", 0),
                      "overdue_now": _count(db, Lead, ws, Lead.status.in_(OPEN_STATUSES), Lead.next_follow_up_at < utcnow(),
                                            *_scope(Lead, scope))},
        "appointments": {"by_status": appt_status, "total": sum(appt_status.values()),
                         "completed_viewings_leads": viewed_total, "converted_after_viewing": viewed_converted,
                         "viewing_conversion_rate": round(viewed_converted / viewed_total * 100, 1) if viewed_total else None},
        "workflows": {"by_workflow": list(wf.values()), "engines": engines,
                      "succeeded": sum(w["succeeded"] for w in wf.values()),
                      "failed": sum(w["failed"] for w in wf.values())},
        "conversations": {"series": conv_series, "by_channel": channel_rows, "outbound_status": msg_status,
                          "total_messages": sum(channel_rows.values())},
        "content": content,
    }


def parse_range(start: str | None, end: str | None) -> tuple[datetime, datetime]:
    now = utcnow()
    e = datetime.fromisoformat(end).replace(tzinfo=GST) + timedelta(days=1) if end else now + timedelta(seconds=1)
    s = datetime.fromisoformat(start).replace(tzinfo=GST) if start else e - timedelta(days=30)
    if s >= e:
        raise ValueError("start must be before end")
    return s.astimezone(timezone.utc), e.astimezone(timezone.utc)
