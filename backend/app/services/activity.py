from sqlalchemy.orm import Session

from app.models import Activity, AuditLog


def log_activity(
    db: Session,
    workspace_id: int,
    type: str,
    title: str,
    *,
    description: str | None = None,
    lead_id: int | None = None,
    property_id: int | None = None,
    actor_type: str = "system",
    actor_id: int | None = None,
    details: dict | None = None,
) -> Activity:
    act = Activity(
        workspace_id=workspace_id, type=type, title=title, description=description, lead_id=lead_id,
        property_id=property_id, actor_type=actor_type, actor_id=actor_id, details=details or {},
    )
    db.add(act)
    db.flush()
    return act


def audit(
    db: Session,
    workspace_id: int,
    action: str,
    *,
    user_id: int | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    ip: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(AuditLog(
        workspace_id=workspace_id, user_id=user_id, action=action, entity_type=entity_type,
        entity_id=entity_id, ip_address=ip, details=details or {},
    ))
