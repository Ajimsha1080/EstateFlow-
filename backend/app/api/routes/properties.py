import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AgentUser, CurrentUser, ManagerUser, get_owned
from app.core.config import get_settings
from app.core.ratelimit import enforce
from app.db.session import get_db
from app.models import Property, User
from app.schemas import PropertyCreate, PropertyOut, PropertyUpdate
from app.services import automation
from app.services.activity import audit, log_activity
from app.services.ai.provider import AIProviderError
from app.services.marketing import generate_content
from app.services.property_search import property_card, similar_properties

router = APIRouter(prefix="/properties", tags=["properties"])

SORTS = {
    "newest": Property.created_at.desc(), "price_asc": Property.price_aed.asc(),
    "price_desc": Property.price_aed.desc(), "size_desc": Property.size_sqft.desc(),
    "beds_desc": Property.bedrooms.desc(),
}


def _area_code(location: str) -> str:
    words = re.findall(r"[A-Za-z]+", location)
    return ("".join(w[0] for w in words[:3]) or "XX").upper()


def _next_reference(db: Session, ws: int, location: str) -> str:
    code = _area_code(location)
    n = db.scalar(select(func.count()).select_from(Property).where(Property.workspace_id == ws)) or 0
    while True:
        ref = f"EF-{code}-{1001 + n}"
        if not db.scalars(select(Property.id).where(Property.workspace_id == ws, Property.reference == ref)).first():
            return ref
        n += 1


@router.get("")
def list_properties(
    user: User = CurrentUser, db: Session = Depends(get_db),
    q: str | None = Query(None, max_length=120), location: str | None = None, property_type: str | None = None,
    bedrooms: int | None = Query(None, ge=0), min_price: int | None = Query(None, ge=0),
    max_price: int | None = Query(None, ge=0), status: str | None = None, listing_type: str | None = None,
    sort: str = "newest", page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=100),
):
    conds = [Property.workspace_id == user.workspace_id]
    if q:
        like = f"%{q.lower()}%"
        conds.append(or_(func.lower(Property.title).like(like), func.lower(Property.reference).like(like),
                         func.lower(Property.location).like(like), func.lower(Property.community).like(like)))
    if location:
        conds.append(Property.location == location)
    if property_type:
        conds.append(Property.property_type == property_type)
    if bedrooms is not None:
        conds.append(Property.bedrooms == bedrooms)
    if min_price is not None:
        conds.append(Property.price_aed >= min_price)
    if max_price is not None:
        conds.append(Property.price_aed <= max_price)
    if status:
        conds.append(Property.status == status)
    if listing_type:
        conds.append(Property.listing_type == listing_type)
    total = db.scalar(select(func.count()).select_from(Property).where(*conds)) or 0
    rows = db.scalars(select(Property).where(*conds).order_by(SORTS.get(sort, SORTS["newest"]), Property.id.desc())
                      .offset((page - 1) * page_size).limit(page_size))
    return {"items": [PropertyOut.model_validate(p) for p in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/locations")
def locations(user: User = CurrentUser, db: Session = Depends(get_db)):
    rows = db.execute(select(Property.location, func.count()).where(Property.workspace_id == user.workspace_id)
                      .group_by(Property.location).order_by(Property.location)).all()
    return [{"location": l, "count": c} for l, c in rows]


@router.post("", status_code=201)
def create_property(body: PropertyCreate, request: Request, user: User = AgentUser, db: Session = Depends(get_db)):
    data = body.model_dump()
    ref = (data.pop("reference") or "").upper() or _next_reference(db, user.workspace_id, body.location)
    if db.scalars(select(Property.id).where(Property.workspace_id == user.workspace_id, Property.reference == ref)).first():
        raise HTTPException(409, f"Reference {ref} already exists")
    p = Property(workspace_id=user.workspace_id, reference=ref, created_by_id=user.id, **data)
    db.add(p)
    db.flush()
    log_activity(db, user.workspace_id, "property_created", f"Listing {ref} created", property_id=p.id,
                 actor_type="user", actor_id=user.id, description=p.title)
    audit(db, user.workspace_id, "property.create", user_id=user.id, entity_type="property", entity_id=p.id)
    automation.emit(db, user.workspace_id, "property.created", "property", p.id, {"reference": ref})
    db.commit()
    return PropertyOut.model_validate(p)


@router.get("/{property_id}")
def get_property(property_id: int, user: User = CurrentUser, db: Session = Depends(get_db)):
    return PropertyOut.model_validate(get_owned(db, Property, property_id, user, "Property"))


@router.patch("/{property_id}")
def update_property(property_id: int, body: PropertyUpdate, user: User = AgentUser, db: Session = Depends(get_db)):
    p = get_owned(db, Property, property_id, user, "Property")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(p, k, v)
    if set(changes) & {"title", "description", "amenities", "location", "community", "bedrooms", "property_type"}:
        p.embedding = None  # re-embed lazily
    audit(db, user.workspace_id, "property.update", user_id=user.id, entity_type="property", entity_id=p.id,
          details={"fields": sorted(changes)})
    db.commit()
    return PropertyOut.model_validate(p)


@router.delete("/{property_id}", status_code=204)
def delete_property(property_id: int, user: User = ManagerUser, db: Session = Depends(get_db)):
    p = get_owned(db, Property, property_id, user, "Property")
    audit(db, user.workspace_id, "property.delete", user_id=user.id, entity_type="property", entity_id=p.id,
          details={"reference": p.reference})
    db.delete(p)
    db.commit()


@router.get("/{property_id}/similar")
def similar(property_id: int, user: User = CurrentUser, db: Session = Depends(get_db)):
    p = get_owned(db, Property, property_id, user, "Property")
    out = [{**property_card(m.property), "similarity": m.score, "reasons": m.reasons} for m in similar_properties(db, p)]
    db.commit()  # persist any lazily computed embeddings
    return out


class DescribeIn(BaseModel):
    tone: str = "professional"
    language: str = "en"
    apply: bool = False


@router.post("/{property_id}/ai-description")
def ai_description(property_id: int, body: DescribeIn, request: Request, user: User = AgentUser, db: Session = Depends(get_db)):
    enforce(request, "ai", get_settings().rate_limit_ai_per_minute, identity=f"u{user.id}")
    p = get_owned(db, Property, property_id, user, "Property")
    try:
        gc = generate_content(db, user.workspace_id, p, "property_description", body.tone, body.language, user_id=user.id)
    except AIProviderError as exc:
        raise HTTPException(502, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if body.apply:
        p.description = gc.body
        p.embedding = None
        gc.status = "approved"
        gc.reviewed_by_id = user.id
    db.commit()
    return {"content_id": gc.id, "description": gc.body, "applied": body.apply, "provider": gc.provider}
