from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

COOKIE_NAME = "ef_session"

# Role hierarchy: admin > manager > agent > viewer
_RANK = {"viewer": 0, "agent": 1, "manager": 2, "admin": 3}


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        claims = decode_access_token(token)
        user_id = int(claims["sub"])
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session")
    user = db.get(User, user_id)
    if not user or not user.is_active or user.workspace_id != claims.get("ws"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")
    request.state.user = user
    return user


def require_role(minimum: str) -> Callable[..., User]:
    def checker(user: User = Depends(get_current_user)) -> User:
        if _RANK.get(user.role, -1) < _RANK[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {minimum} role or higher")
        return user

    return checker


def get_owned(db: Session, model, obj_id: int, user: User, label: str = "Resource"):
    """Fetch a tenant-scoped row; 404 (not 403) for other workspaces to avoid leaking existence."""
    obj = db.get(model, obj_id)
    if obj is None or obj.workspace_id != user.workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found")
    return obj


CurrentUser = Depends(get_current_user)
AgentUser = Depends(require_role("agent"))
ManagerUser = Depends(require_role("manager"))
AdminUser = Depends(require_role("admin"))
