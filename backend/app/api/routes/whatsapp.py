import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AgentUser, CurrentUser, get_owned
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.ratelimit import enforce
from app.core.security import verify_meta_signature
from app.db.session import get_db
from app.models import Conversation, Message, User
from app.schemas import AgentMessageIn, SimulateInboundIn, TemplateMessageIn
from app.services.activity import audit, log_activity
from app.services.ai.provider import AIProviderError
from app.services.whatsapp import (
    handle_webhook_payload, live_configured, process_inbound, send_message, within_service_window,
)

log = get_logger(__name__)
router = APIRouter(tags=["whatsapp"])


# ---------------------------------------------------------------- Meta webhook (public, verified)

@router.get("/webhooks/whatsapp", response_class=PlainTextResponse)
def verify_webhook(mode: str | None = Query(None, alias="hub.mode"), token: str | None = Query(None, alias="hub.verify_token"),
                   challenge: str | None = Query(None, alias="hub.challenge")):
    expected = get_settings().whatsapp_verify_token
    if not expected:
        raise HTTPException(503, "WHATSAPP_VERIFY_TOKEN is not configured")
    if mode == "subscribe" and token == expected and challenge:
        return challenge
    raise HTTPException(403, "Verification failed")


@router.post("/webhooks/whatsapp")
async def receive_webhook(request: Request, db: Session = Depends(get_db)):
    enforce(request, "wa_webhook", 600)
    secret = get_settings().whatsapp_app_secret
    if not secret:
        raise HTTPException(503, "WHATSAPP_APP_SECRET is not configured; refusing unsigned webhooks")
    raw = await request.body()
    if not verify_meta_signature(secret, raw, request.headers.get("x-hub-signature-256")):
        log.warning("Rejected WhatsApp webhook with invalid signature")
        raise HTTPException(401, "Invalid signature")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON")
    if payload.get("object") != "whatsapp_business_account":
        return {"ignored": True}
    try:
        stats = handle_webhook_payload(db, payload)
    except AIProviderError as exc:
        db.rollback()
        log.error("AI provider failed during webhook processing: %s", exc)
        stats = {"error": "ai_provider_failed"}
    return {"ok": True, **stats}  # Meta expects a fast 200


# ---------------------------------------------------------------- app API

def _conv(c: Conversation, db: Session, with_messages: bool = False) -> dict:
    last = db.scalars(select(Message).where(Message.conversation_id == c.id).order_by(Message.id.desc()).limit(1)).first()
    d = {"id": c.id, "external_id": c.external_id, "customer_name": c.customer_name, "lead_id": c.lead_id,
         "lead": {"id": c.lead.id, "name": c.lead.name, "status": c.lead.status, "score": c.lead.score} if c.lead else None,
         "status": c.status, "handled_by": c.handled_by, "mode": c.mode, "is_demo": c.is_demo,
         "last_message_at": c.last_message_at, "last_inbound_at": c.last_inbound_at,
         "within_service_window": within_service_window(c), "extracted": c.extracted,
         "last_message": {"body": last.body[:120], "sender": last.sender, "status": last.status} if last else None}
    if with_messages:
        d["messages"] = [{"id": m.id, "direction": m.direction, "sender": m.sender, "body": m.body, "status": m.status,
                          "message_type": m.message_type, "payload": m.payload, "error": m.error,
                          "external_id": m.external_id, "created_at": m.created_at} for m in c.messages]
    return d


@router.get("/whatsapp/status")
def wa_status(user: User = CurrentUser):
    s = get_settings()
    return {
        "live_configured": live_configured(),
        "mode": "live" if live_configured() else "simulation",
        "webhook_verify_configured": bool(s.whatsapp_verify_token),
        "signature_verification": bool(s.whatsapp_app_secret),
        "followup_template": s.whatsapp_followup_template,
        "api_version": s.whatsapp_api_version,
        "webhook_url": f"{s.api_base_url.rstrip('/')}/api/v1/webhooks/whatsapp",
    }


@router.get("/whatsapp/conversations")
def list_conversations(user: User = CurrentUser, db: Session = Depends(get_db), mode: str | None = None,
                       handled_by: str | None = None):
    conds = [Conversation.workspace_id == user.workspace_id, Conversation.channel == "whatsapp"]
    if mode:
        conds.append(Conversation.mode == mode)
    if handled_by:
        conds.append(Conversation.handled_by == handled_by)
    rows = db.scalars(select(Conversation).where(*conds)
                      .order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.id.desc()).limit(100))
    status_counts = dict(db.execute(select(Message.status, func.count()).where(
        Message.workspace_id == user.workspace_id, Message.direction == "outbound",
        Message.conversation_id.in_(select(Conversation.id).where(Conversation.channel == "whatsapp",
                                                                  Conversation.workspace_id == user.workspace_id)))
        .group_by(Message.status)).all())
    return {"items": [_conv(c, db) for c in rows], "outbound_status_counts": status_counts}


@router.get("/whatsapp/conversations/{conversation_id}")
def get_conversation(conversation_id: int, user: User = CurrentUser, db: Session = Depends(get_db)):
    c = get_owned(db, Conversation, conversation_id, user, "Conversation")
    return _conv(c, db, with_messages=True)


@router.post("/whatsapp/simulate/inbound")
def simulate_inbound(body: SimulateInboundIn, request: Request, user: User = AgentUser, db: Session = Depends(get_db)):
    """Runs the exact production inbound pipeline, with outbound replies marked 'simulated'."""
    enforce(request, "ai", get_settings().rate_limit_ai_per_minute, identity=f"u{user.id}")
    wa_id = body.from_number.lstrip("+")
    try:
        conv, inbound, outbound = process_inbound(db, user.workspace_id, wa_id, body.name, body.text, mode="simulation")
    except AIProviderError as exc:
        db.rollback()
        raise HTTPException(502, f"AI provider error: {exc}")
    db.commit()
    return _conv(conv, db, with_messages=True)


@router.post("/whatsapp/conversations/{conversation_id}/messages")
def agent_send(conversation_id: int, body: AgentMessageIn, user: User = AgentUser, db: Session = Depends(get_db)):
    c = get_owned(db, Conversation, conversation_id, user, "Conversation")
    if c.channel != "whatsapp":
        raise HTTPException(422, "Not a WhatsApp conversation")
    msg = send_message(db, c, body.body, sender="agent", payload={"agent_id": user.id, "agent": user.full_name})
    if c.lead_id:
        log_activity(db, user.workspace_id, "whatsapp_outbound", f"WhatsApp message by {user.full_name} ({msg.status})",
                     lead_id=c.lead_id, actor_type="user", actor_id=user.id, description=body.body[:200])
    audit(db, user.workspace_id, "whatsapp.send", user_id=user.id, entity_type="message", entity_id=msg.id,
          details={"status": msg.status})
    db.commit()
    return {"id": msg.id, "status": msg.status, "error": msg.error, "external_id": msg.external_id}


@router.post("/whatsapp/conversations/{conversation_id}/template")
def template_send(conversation_id: int, body: TemplateMessageIn, user: User = AgentUser, db: Session = Depends(get_db)):
    c = get_owned(db, Conversation, conversation_id, user, "Conversation")
    tpl = {"name": body.template_name, "language": body.language, "body_params": body.body_params}
    msg = send_message(db, c, body.preview_text or f"[Template: {body.template_name}]", sender="agent", template=tpl)
    audit(db, user.workspace_id, "whatsapp.template", user_id=user.id, entity_type="message", entity_id=msg.id)
    db.commit()
    return {"id": msg.id, "status": msg.status, "error": msg.error, "external_id": msg.external_id}


class HandoffIn(BaseModel):
    handled_by: str


@router.post("/whatsapp/conversations/{conversation_id}/handoff")
def handoff(conversation_id: int, body: HandoffIn, user: User = AgentUser, db: Session = Depends(get_db)):
    if body.handled_by not in ("ai", "human"):
        raise HTTPException(422, "handled_by must be 'ai' or 'human'")
    c = get_owned(db, Conversation, conversation_id, user, "Conversation")
    c.handled_by = body.handled_by
    if c.lead_id:
        log_activity(db, user.workspace_id, "handoff",
                     f"{'Agent took over conversation' if body.handled_by == 'human' else 'Conversation returned to AI'} ({user.full_name})",
                     lead_id=c.lead_id, actor_type="user", actor_id=user.id)
    db.commit()
    return _conv(c, db)


@router.post("/whatsapp/conversations/{conversation_id}/close")
def close(conversation_id: int, user: User = AgentUser, db: Session = Depends(get_db)):
    c = get_owned(db, Conversation, conversation_id, user, "Conversation")
    c.status = "closed"
    db.commit()
    return _conv(c, db)
