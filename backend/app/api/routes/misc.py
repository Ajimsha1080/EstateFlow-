"""Dashboard, analytics, integrations, users, settings, audit log."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import AdminUser, CurrentUser, ManagerUser, get_owned
from app.core.security import hash_password
from app.db.session import get_db
from app.models import AuditLog, Lead, User
from app.schemas import UserCreate, UserOut, UserUpdate, WorkspaceSettingsIn
from app.services import analytics as an
from app.services import integrations as integ
from app.services.activity import audit

router = APIRouter(tags=["workspace"])


@router.get("/dashboard")
def dashboard(user: User = CurrentUser, db: Session = Depends(get_db)):
    return an.dashboard(db, user.workspace_id)


@router.get("/analytics")
def analytics(user: User = CurrentUser, db: Session = Depends(get_db), start: str | None = None, end: str | None = None,
              scope: str = Query("all", pattern="^(all|recorded)$")):
    try:
        s, e = an.parse_range(start, end)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return an.analytics(db, user.workspace_id, s, e, scope)


@router.get("/analytics/export.csv")
def analytics_csv(user: User = CurrentUser, db: Session = Depends(get_db), start: str | None = None, end: str | None = None,
                  scope: str = Query("all", pattern="^(all|recorded)$")):
    try:
        s, e = an.parse_range(start, end)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    d = an.analytics(db, user.workspace_id, s, e, scope)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "dimension", "metric", "value"])
    w.writerow(["range", "start", "", s.isoformat()])
    w.writerow(["range", "end", "", e.isoformat()])
    w.writerow(["range", "scope", "", scope])
    for k, v in d["summary"].items():
        w.writerow(["summary", "", k, v])
    for r in d["lead_sources"]:
        w.writerow(["lead_sources", r["source"], "leads", r["leads"]])
        w.writerow(["lead_sources", r["source"], "qualified", r["qualified"]])
    for r in d["lead_statuses"]:
        w.writerow(["lead_statuses", r["status"], "count", r["count"]])
    for r in d["recommendations"]["series"]:
        w.writerow(["recommendations", r["date"], "count", r["count"]])
    for k, v in d["followups"].items():
        w.writerow(["followups", "", k, v])
    for k, v in d["appointments"]["by_status"].items():
        w.writerow(["appointments", k, "count", v])
    w.writerow(["appointments", "", "viewing_conversion_rate", d["appointments"]["viewing_conversion_rate"]])
    for r in d["workflows"]["by_workflow"]:
        w.writerow(["workflows", r["workflow"], "succeeded", r["succeeded"]])
        w.writerow(["workflows", r["workflow"], "failed", r["failed"]])
    for r in d["conversations"]["series"]:
        w.writerow(["conversations", r["date"], "inbound", r["inbound"]])
        w.writerow(["conversations", r["date"], "ai_replies", r["ai_replies"]])
    for r in d["content"]:
        w.writerow(["content", r["content_type"], r["status"], r["count"]])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=estateflow-analytics-{scope}.csv"})


@router.get("/integrations")
def integrations(user: User = CurrentUser, db: Session = Depends(get_db)):
    out = [integ.describe(db, user.workspace_id, p) for p in integ.PROVIDERS]
    db.commit()
    return out


@router.post("/integrations/{provider}/test")
def test_integration(provider: str, user: User = ManagerUser, db: Session = Depends(get_db)):
    if provider not in integ.PROVIDERS:
        raise HTTPException(404, "Unknown integration")
    res = integ.test_connection(db, user.workspace_id, provider)
    audit(db, user.workspace_id, "integration.test", user_id=user.id, details={"provider": provider, "ok": res["ok"]})
    db.commit()
    return {**res, "integration": integ.describe(db, user.workspace_id, provider)}


@router.get("/users")
def users(user: User = CurrentUser, db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.workspace_id == user.workspace_id).order_by(User.id))
    loads = dict(db.execute(select(Lead.assigned_agent_id, func.count()).where(
        Lead.workspace_id == user.workspace_id, Lead.status.not_in(("converted", "lost"))).group_by(Lead.assigned_agent_id)).all())
    return [{**UserOut.model_validate(u).model_dump(), "open_leads": loads.get(u.id, 0)} for u in rows]


@router.post("/users", status_code=201)
def create_user(body: UserCreate, user: User = AdminUser, db: Session = Depends(get_db)):
    if db.scalars(select(User).where(func.lower(User.email) == body.email)).first():
        raise HTTPException(409, "A user with this email already exists")
    u = User(workspace_id=user.workspace_id, email=body.email, full_name=body.full_name, role=body.role,
             phone=body.phone, password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    audit(db, user.workspace_id, "user.create", user_id=user.id, entity_type="user", entity_id=u.id, details={"role": u.role})
    db.commit()
    return UserOut.model_validate(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, user: User = AdminUser, db: Session = Depends(get_db)):
    u = get_owned(db, User, user_id, user, "User")
    ch = body.model_dump(exclude_unset=True)
    if u.id == user.id and (ch.get("role", "admin") != "admin" or ch.get("is_active") is False):
        raise HTTPException(422, "You cannot demote or deactivate yourself")
    for k, v in ch.items():
        setattr(u, k, v)
    audit(db, user.workspace_id, "user.update", user_id=user.id, entity_type="user", entity_id=u.id, details=ch)
    db.commit()
    return UserOut.model_validate(u)


@router.get("/settings")
def get_settings_(user: User = CurrentUser):
    ws = user.workspace
    return {"name": ws.name, "slug": ws.slug, "timezone": ws.timezone, "is_demo": ws.is_demo}


@router.patch("/settings")
def update_settings(body: WorkspaceSettingsIn, user: User = AdminUser, db: Session = Depends(get_db)):
    ws = user.workspace
    ws.name = body.name
    audit(db, user.workspace_id, "settings.update", user_id=user.id, details={"name": body.name})
    db.commit()
    return {"name": ws.name}


@router.get("/audit-logs")
def audit_logs(user: User = ManagerUser, db: Session = Depends(get_db), limit: int = Query(100, le=500)):
    rows = db.scalars(select(AuditLog).options(selectinload(AuditLog.user)).where(AuditLog.workspace_id == user.workspace_id)
                      .order_by(AuditLog.id.desc()).limit(limit))
    return [{"id": r.id, "action": r.action, "entity_type": r.entity_type, "entity_id": r.entity_id,
             "user": r.user.full_name if r.user else None, "ip_address": r.ip_address, "details": r.details,
             "created_at": r.created_at} for r in rows]
