"""WhatsApp Business Cloud API (Meta Graph API).

Live mode requires WHATSAPP_ACCESS_TOKEN + WHATSAPP_PHONE_NUMBER_ID. Conversations started from the
in-app simulator have mode='simulation': their outbound messages get status 'simulated' and are never
sent to Meta nor shown as delivered.

Policy enforced in code: free-form messages only inside the 24-hour customer-service window that opens
with the customer's last inbound message; outside it, only approved template messages may be sent.
"""
from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import Conversation, Lead, Message, Workspace, utcnow
from app.services.activity import log_activity

log = get_logger(__name__)
SERVICE_WINDOW = timedelta(hours=24)


def live_configured() -> bool:
    s = get_settings()
    return bool(s.whatsapp_access_token and s.whatsapp_phone_number_id)


def within_service_window(conv: Conversation) -> bool:
    return bool(conv.last_inbound_at and utcnow() - conv.last_inbound_at < SERVICE_WINDOW)


def _graph_send(to: str, body: dict) -> tuple[str, str | None, str | None]:
    """POST /{phone-number-id}/messages. Returns (status, wamid, error)."""
    s = get_settings()
    url = f"https://graph.facebook.com/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}/messages"
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, **body}
    try:
        with httpx.Client(timeout=20) as c:
            r = c.post(url, json=payload, headers={"Authorization": f"Bearer {s.whatsapp_access_token}"})
        data = r.json() if r.content else {}
        if r.status_code >= 400:
            err = data.get("error", {})
            return "failed", None, f"Meta API {r.status_code}: {err.get('message') or r.text[:200]}"
        return "sent", data.get("messages", [{}])[0].get("id"), None
    except httpx.HTTPError as exc:
        return "failed", None, f"Network error contacting Meta: {type(exc).__name__}"


def send_message(db: Session, conv: Conversation, body: str, *, sender: str = "agent",
                 template: dict | None = None, message_type: str | None = None, payload: dict | None = None) -> Message:
    """Send text (or an approved template) to the conversation's customer and record it.

    template = {"name": "...", "language": "en", "body_params": ["..."]}
    """
    msg = Message(workspace_id=conv.workspace_id, conversation_id=conv.id, direction="outbound", sender=sender,
                  body=body, message_type=message_type or ("template" if template else "text"),
                  payload={**(payload or {}), **({"template": template} if template else {})}, status="queued")
    db.add(msg)
    if conv.mode == "simulation" or not live_configured():
        msg.status = "simulated"
    elif not template and not within_service_window(conv):
        msg.status = "failed"
        msg.error = ("Outside the 24-hour customer service window — WhatsApp policy requires an approved "
                     "template message.")
    else:
        if template:
            req = {"type": "template", "template": {
                "name": template["name"], "language": {"code": template.get("language", "en")},
                **({"components": [{"type": "body", "parameters": [
                    {"type": "text", "text": str(p)} for p in template.get("body_params", [])]}]}
                   if template.get("body_params") else {}),
            }}
        else:
            req = {"type": "text", "text": {"preview_url": False, "body": body[:4096]}}
        msg.status, msg.external_id, msg.error = _graph_send(conv.external_id, req)
    msg.status_updated_at = utcnow()
    conv.last_message_at = utcnow()
    db.flush()
    return msg


def get_or_create_conversation(db: Session, workspace_id: int, wa_id: str, name: str | None, mode: str) -> Conversation:
    conv = db.scalars(select(Conversation).where(
        Conversation.workspace_id == workspace_id, Conversation.channel == "whatsapp",
        Conversation.external_id == wa_id, Conversation.mode == mode, Conversation.status == "open",
    )).first()
    if conv:
        if name and not conv.customer_name:
            conv.customer_name = name
        return conv
    conv = Conversation(workspace_id=workspace_id, channel="whatsapp", external_id=wa_id, customer_name=name,
                        mode=mode, handled_by="ai", extracted={})
    if name:
        conv.extracted = {"name": name}
    tail = wa_id[-9:]
    lead = db.scalars(select(Lead).where(Lead.workspace_id == workspace_id,
                                         (Lead.whatsapp_number.like(f"%{tail}")) | (Lead.phone.like(f"%{tail}")))).first()
    if lead:
        conv.lead_id = lead.id
    db.add(conv)
    db.flush()
    return conv


def process_inbound(db: Session, workspace_id: int, wa_id: str, name: str | None, text: str, *,
                    mode: str, external_id: str | None = None) -> tuple[Conversation, Message, list[Message]]:
    """Full inbound pipeline: store → (AI) understand → search → reply → CRM → notify."""
    from app.services import assistant  # local import: assistant imports automation which imports us

    if external_id and db.scalars(select(Message).where(Message.external_id == external_id)).first():
        raise ValueError("duplicate")  # Meta retries webhooks; process each message once
    conv = get_or_create_conversation(db, workspace_id, wa_id, name, mode)
    inbound = Message(workspace_id=workspace_id, conversation_id=conv.id, direction="inbound", sender="customer",
                      body=text, status="received", external_id=external_id)
    db.add(inbound)
    conv.last_inbound_at = conv.last_message_at = utcnow()
    db.flush()
    if conv.lead_id:
        log_activity(db, workspace_id, "whatsapp_inbound", "WhatsApp message received", lead_id=conv.lead_id,
                     actor_type="customer", description=text[:200])

    outbound: list[Message] = []
    if conv.handled_by == "ai":
        result = assistant.handle_message(db, conv, text)
        outbound.append(send_message(
            db, conv, result.reply, sender="ai",
            message_type="property_recommendation" if result.recommendations else "text",
            payload={"recommendations": [r["reference"] for r in result.recommendations], "intent": result.intent,
                     "actions": [a["tool"] for a in result.actions]},
        ))
        if result.handoff and conv.lead and conv.lead.assigned_agent:
            log_activity(db, workspace_id, "agent_notified", f"{conv.lead.assigned_agent.full_name} notified of handoff",
                         lead_id=conv.lead_id, actor_type="system")
    return conv, inbound, outbound


def apply_status_update(db: Session, wamid: str, status: str, error: str | None = None) -> bool:
    msg = db.scalars(select(Message).where(Message.external_id == wamid)).first()
    if not msg:
        return False
    order = {"queued": 0, "sent": 1, "delivered": 2, "read": 3}
    if status == "failed" or order.get(status, -1) > order.get(msg.status, -1):
        msg.status = status
        msg.error = error or msg.error
        msg.status_updated_at = utcnow()
    return True


def resolve_workspace(db: Session) -> Workspace | None:
    slug = get_settings().whatsapp_workspace_slug
    return db.scalars(select(Workspace).where(Workspace.slug == slug)).first()


def handle_webhook_payload(db: Session, payload: dict) -> dict:
    """Parse a Meta webhook body (object=whatsapp_business_account)."""
    ws = resolve_workspace(db)
    stats = {"messages": 0, "statuses": 0, "ignored": 0}
    if not ws:
        return {**stats, "error": "No workspace mapped to WhatsApp"}
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for m in value.get("messages", []):
                if m.get("type") == "text":
                    text = m["text"]["body"]
                elif m.get("type") == "interactive":
                    inter = m.get("interactive", {})
                    text = (inter.get("button_reply") or inter.get("list_reply") or {}).get("title", "")
                elif m.get("type") == "button":
                    text = m.get("button", {}).get("text", "")
                else:
                    text = f"[{m.get('type')} message received]"
                try:
                    process_inbound(db, ws.id, m["from"], names.get(m["from"]), text, mode="live", external_id=m.get("id"))
                    stats["messages"] += 1
                except ValueError:
                    stats["ignored"] += 1
            for st in value.get("statuses", []):
                err = (st.get("errors") or [{}])[0].get("title")
                if apply_status_update(db, st.get("id"), st.get("status"), err):
                    stats["statuses"] += 1
    db.commit()
    return stats
