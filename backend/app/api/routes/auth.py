from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_NAME, get_current_user
from app.core.config import get_settings
from app.core.ratelimit import client_ip, enforce
from app.core.security import create_access_token, verify_password
from app.db.session import get_db
from app.models import User, Workspace, utcnow
from app.schemas import LoginIn, UserOut
from app.services.activity import audit
from app.services.ai.provider import provider_status

router = APIRouter(prefix="/auth", tags=["auth"])
DEMO_WORKSPACE_SLUG = "demo"  # matches app.seed.DEMO_SLUG


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    enforce(request, "login", s.rate_limit_login_per_minute)
    user = db.scalars(select(User).where(func.lower(User.email) == body.email.lower().strip())).first()
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        if user:
            audit(db, user.workspace_id, "auth.login_failed", user_id=user.id, ip=client_ip(request))
            db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    token = _issue_session(db, request, response, user, "auth.login")
    return {"user": UserOut.model_validate(user), "access_token": token, "token_type": "bearer"}


def _issue_session(db: Session, request: Request, response: Response, user: User, action: str) -> str:
    s = get_settings()
    token = create_access_token(user.id, user.workspace_id, user.role)
    user.last_login_at = utcnow()
    audit(db, user.workspace_id, action, user_id=user.id, ip=client_ip(request))
    db.commit()
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=s.cookie_secure, samesite="strict",
                        max_age=s.jwt_expire_minutes * 60, path="/")
    return token


@router.post("/demo")
def demo_login(request: Request, response: Response, db: Session = Depends(get_db)):
    """Open the seeded demo workspace as its admin, without a password.

    Only for the portfolio demo: refused in production or when DEMO_AUTO_LOGIN=false, and it can
    only ever reach a workspace flagged is_demo (never a real customer workspace)."""
    s = get_settings()
    if not s.demo_auto_login or s.environment == "production":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Demo auto sign-in is disabled")
    enforce(request, "login", s.rate_limit_login_per_minute)
    user = db.scalars(
        select(User).join(Workspace, Workspace.id == User.workspace_id)
        .where(Workspace.is_demo.is_(True), Workspace.slug == DEMO_WORKSPACE_SLUG,
               User.role == "admin", User.is_active.is_(True))
        .order_by(User.id)
    ).first()
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No demo workspace is seeded")
    token = _issue_session(db, request, response, user, "auth.demo_login")
    return {"user": UserOut.model_validate(user), "access_token": token, "token_type": "bearer"}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    ws = user.workspace
    return {
        "user": UserOut.model_validate(user),
        "workspace": {"id": ws.id, "name": ws.name, "slug": ws.slug, "is_demo": ws.is_demo, "timezone": ws.timezone},
        "ai": provider_status(),
    }
