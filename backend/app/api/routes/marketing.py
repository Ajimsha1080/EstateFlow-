from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import AgentUser, CurrentUser, ManagerUser, get_owned
from app.core.config import get_settings
from app.core.ratelimit import enforce
from app.db.session import get_db
from app.models import GeneratedContent, Property, User, utcnow
from app.schemas import ContentOut, ContentReview, ContentUpdate, GenerateIn
from app.services.activity import audit, log_activity
from app.services.ai.provider import AIProviderError
from app.services.marketing import CONTENT_TYPES, LANGUAGES, TONES, generate_content

router = APIRouter(prefix="/marketing", tags=["marketing"])


@router.get("/options")
def options(user: User = CurrentUser):
    return {"content_types": [{"key": k, "platform": v[0], "label": v[1]} for k, v in CONTENT_TYPES.items()],
            "tones": list(TONES), "languages": [{"code": k, "label": v} for k, v in LANGUAGES.items()],
            "publishing": "Manual — no social publishing integrations are connected; approved content is copied by a user."}


@router.post("/generate", status_code=201)
def generate(body: GenerateIn, request: Request, user: User = AgentUser, db: Session = Depends(get_db)):
    enforce(request, "ai", get_settings().rate_limit_ai_per_minute, identity=f"u{user.id}")
    p = get_owned(db, Property, body.property_id, user, "Property")
    try:
        gc = generate_content(db, user.workspace_id, p, body.content_type, body.tone, body.language, user_id=user.id)
    except AIProviderError as exc:
        raise HTTPException(502, f"AI provider error: {exc}")
    log_activity(db, user.workspace_id, "content_generated", f"{CONTENT_TYPES[body.content_type][1]} drafted for {p.reference}",
                 property_id=p.id, actor_type="ai", details={"content_id": gc.id})
    db.commit()
    db.refresh(gc)
    return ContentOut.model_validate(gc)


@router.get("/content")
def list_content(user: User = CurrentUser, db: Session = Depends(get_db), status: str | None = None,
                 property_id: int | None = None, content_type: str | None = None, limit: int = Query(60, le=200)):
    conds = [GeneratedContent.workspace_id == user.workspace_id]
    if status:
        conds.append(GeneratedContent.status == status)
    if property_id:
        conds.append(GeneratedContent.property_id == property_id)
    if content_type:
        conds.append(GeneratedContent.content_type == content_type)
    rows = db.scalars(select(GeneratedContent).options(selectinload(GeneratedContent.property)).where(*conds)
                      .order_by(GeneratedContent.id.desc()).limit(limit))
    return [ContentOut.model_validate(r) for r in rows]


@router.patch("/content/{content_id}")
def edit_content(content_id: int, body: ContentUpdate, user: User = AgentUser, db: Session = Depends(get_db)):
    gc = get_owned(db, GeneratedContent, content_id, user, "Content")
    if gc.status == "approved":
        raise HTTPException(409, "Approved content is locked; move it back to draft to edit")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(gc, k, v)
    db.commit()
    return ContentOut.model_validate(gc)


@router.post("/content/{content_id}/review")
def review(content_id: int, body: ContentReview, user: User = ManagerUser, db: Session = Depends(get_db)):
    gc = get_owned(db, GeneratedContent, content_id, user, "Content")
    gc.status = body.decision
    gc.review_note = body.note
    gc.reviewed_by_id = user.id
    gc.reviewed_at = utcnow()
    audit(db, user.workspace_id, f"content.{body.decision}", user_id=user.id, entity_type="generated_content", entity_id=gc.id)
    db.commit()
    return ContentOut.model_validate(gc)


@router.delete("/content/{content_id}", status_code=204)
def delete_content(content_id: int, user: User = AgentUser, db: Session = Depends(get_db)):
    gc = get_owned(db, GeneratedContent, content_id, user, "Content")
    db.delete(gc)
    db.commit()
