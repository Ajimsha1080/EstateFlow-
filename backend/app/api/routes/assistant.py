from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AgentUser, CurrentUser, get_owned
from app.core.config import get_settings
from app.core.ratelimit import enforce
from app.db.session import get_db
from app.models import Conversation, Message, User, utcnow
from app.schemas import ChatIn
from app.services.ai.provider import AIProviderError, provider_status
from app.services.assistant import handle_message

router = APIRouter(prefix="/assistant", tags=["assistant"])


def _msg(m: Message) -> dict:
    return {"id": m.id, "direction": m.direction, "sender": m.sender, "body": m.body, "status": m.status,
            "message_type": m.message_type, "payload": m.payload, "created_at": m.created_at}


@router.post("/chat")
def chat(body: ChatIn, request: Request, user: User = AgentUser, db: Session = Depends(get_db)):
    enforce(request, "ai", get_settings().rate_limit_ai_per_minute, identity=f"u{user.id}")
    if body.conversation_id:
        conv = get_owned(db, Conversation, body.conversation_id, user, "Conversation")
        if conv.channel != "assistant":
            raise HTTPException(422, "Not an assistant conversation")
    else:
        conv = Conversation(workspace_id=user.workspace_id, channel="assistant", mode="web", handled_by="ai", extracted={})
        db.add(conv)
        db.flush()
    db.add(Message(workspace_id=user.workspace_id, conversation_id=conv.id, direction="inbound", sender="customer",
                   body=body.message, status="received"))
    conv.last_inbound_at = utcnow()
    try:
        result = handle_message(db, conv, body.message, actor_user=user)
    except AIProviderError as exc:
        db.rollback()
        raise HTTPException(502, f"AI provider error: {exc}")
    if result.lead and not conv.customer_name:
        conv.customer_name = result.lead["name"]
    out = Message(workspace_id=user.workspace_id, conversation_id=conv.id, direction="outbound", sender="ai",
                  body=result.reply, status="sent",
                  message_type="property_recommendation" if result.recommendations else "text",
                  payload=result.model_dump(exclude={"reply"}, mode="json"))
    db.add(out)
    db.commit()
    return {"conversation_id": conv.id, "message_id": out.id, **result.model_dump(mode="json")}


@router.get("/conversations")
def conversations(user: User = CurrentUser, db: Session = Depends(get_db)):
    rows = db.scalars(select(Conversation).where(Conversation.workspace_id == user.workspace_id,
                                                 Conversation.channel == "assistant")
                      .order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.id.desc()).limit(30))
    out = []
    for c in rows:
        first = db.scalars(select(Message).where(Message.conversation_id == c.id, Message.direction == "inbound")
                           .order_by(Message.id).limit(1)).first()
        n = db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == c.id))
        out.append({"id": c.id, "customer_name": c.customer_name, "lead_id": c.lead_id, "is_demo": c.is_demo,
                    "last_message_at": c.last_message_at, "preview": first.body[:90] if first else "", "messages": n})
    return out


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: int, user: User = CurrentUser, db: Session = Depends(get_db)):
    c = get_owned(db, Conversation, conversation_id, user, "Conversation")
    return {"id": c.id, "channel": c.channel, "lead_id": c.lead_id, "extracted": c.extracted,
            "messages": [_msg(m) for m in c.messages]}


@router.get("/status")
def status(user: User = CurrentUser):
    return provider_status()
