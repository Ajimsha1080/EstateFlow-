"""Property retrieval: structured SQL filtering + semantic re-ranking (embeddings) + explainable reasons.

All facts in recommendations (price, beds, location, amenities) come from database rows.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import KnowledgeChunk, Property
from app.services.ai.provider import AIProvider, cosine, get_provider


def property_text(p: Property) -> str:
    beds = "studio" if p.bedrooms == 0 else f"{p.bedrooms} bedroom"
    return (
        f"{p.title}. {beds} {p.property_type} for {p.listing_type} in {p.community or ''} {p.location}. "
        f"{p.size_sqft} sqft. Amenities: {', '.join(p.amenities or [])}. {p.description}"
    )


def ensure_embeddings(db: Session, rows: list, provider: AIProvider, text_fn) -> None:
    """(Re)embed rows whose stored vector came from a different embedding model."""
    stale = [r for r in rows if not r.embedding or r.embedding_model != provider.embedding_model]
    if not stale:
        return
    vectors = provider.embed([text_fn(r) for r in stale])
    for r, v in zip(stale, vectors):
        r.embedding, r.embedding_model = v, provider.embedding_model
    db.flush()


def fmt_aed(v: int | float | None) -> str:
    if v is None:
        return "-"
    if v >= 1_000_000:
        s = f"{v / 1_000_000:.3f}".rstrip("0").rstrip(".")
        return f"AED {s}M"
    if v >= 1_000:
        return f"AED {v / 1_000:.0f}K"
    return f"AED {v:,.0f}"


@dataclass
class SearchCriteria:
    location: str | None = None
    property_type: str | None = None
    bedrooms: int | None = None
    budget_min: int | None = None
    budget_max: int | None = None
    listing_type: str | None = None
    amenities: list[str] = field(default_factory=list)
    query_text: str | None = None

    def has_any(self) -> bool:
        return any([self.location, self.property_type, self.bedrooms is not None, self.budget_max])


@dataclass
class Match:
    property: Property
    score: float
    reasons: list[str]
    exact: bool


def _reasons(p: Property, c: SearchCriteria) -> tuple[list[str], bool]:
    reasons, exact = [], True
    if c.location:
        loc = c.location.lower()
        if loc in p.location.lower() or loc in (p.community or "").lower():
            reasons.append(f"Located in {p.community + ', ' if p.community else ''}{p.location} as requested")
        else:
            exact = False
    if c.budget_max:
        if p.price_aed <= c.budget_max:
            under = c.budget_max - p.price_aed
            reasons.append(
                f"{fmt_aed(p.price_aed)}{'/yr' if p.listing_type == 'rent' else ''} — within budget"
                + (f" ({fmt_aed(under)} under)" if under >= 50_000 else "")
            )
        else:
            exact = False
            over_pct = (p.price_aed - c.budget_max) / c.budget_max * 100
            reasons.append(f"{fmt_aed(p.price_aed)} — {over_pct:.0f}% above budget (close alternative)")
    if c.bedrooms is not None:
        if p.bedrooms == c.bedrooms:
            reasons.append("Studio as requested" if p.bedrooms == 0 else f"{p.bedrooms} bedrooms as requested")
        else:
            exact = False
            reasons.append(f"{p.bedrooms} bedrooms (you asked for {c.bedrooms})")
    if c.property_type:
        if p.property_type == c.property_type:
            reasons.append(f"{p.property_type.title()} as requested")
        else:
            exact = False
    matched_amenities = [a for a in (p.amenities or []) if any(w.lower() in a.lower() for w in c.amenities)]
    if matched_amenities:
        reasons.append("Has " + ", ".join(matched_amenities[:3]))
    return reasons, exact


def search_properties(
    db: Session, workspace_id: int, c: SearchCriteria, limit: int = 3, exclude_ids: set[int] | None = None,
) -> tuple[list[Match], bool]:
    """Returns (matches, relaxed). Hard filters first; if nothing fits, relax budget by 15% and
    bedrooms by ±1 and label results as close alternatives — never invent inventory."""
    provider = get_provider()

    def query(relax: bool):
        q = select(Property).where(Property.workspace_id == workspace_id, Property.status == "available")
        if c.listing_type:
            q = q.where(Property.listing_type == c.listing_type)
        if c.location:
            like = f"%{c.location.lower()}%"
            q = q.where((func.lower(Property.location).like(like)) | (func.lower(Property.community).like(like)))
        if c.property_type:
            q = q.where(Property.property_type == c.property_type)
        if c.bedrooms is not None:
            q = q.where(Property.bedrooms.between(c.bedrooms - 1, c.bedrooms + 1) if relax
                        else Property.bedrooms == c.bedrooms)
        if c.budget_max:
            q = q.where(Property.price_aed <= int(c.budget_max * (1.15 if relax else 1.0)))
        if c.budget_min:
            q = q.where(Property.price_aed >= int(c.budget_min * (0.85 if relax else 1.0)))
        if exclude_ids:
            q = q.where(Property.id.not_in(exclude_ids))
        return list(db.scalars(q.limit(200)))

    rows, relaxed = query(False), False
    if not rows:
        rows, relaxed = query(True), True
    if not rows:
        return [], relaxed

    ensure_embeddings(db, rows, provider, property_text)
    qtext = c.query_text or " ".join(filter(None, [
        c.location, c.property_type, f"{c.bedrooms} bedroom" if c.bedrooms is not None else None, *c.amenities,
    ]))
    qvec = provider.embed([qtext])[0] if qtext else None

    matches = []
    for p in rows:
        reasons, exact = _reasons(p, c)
        semantic = cosine(qvec, p.embedding) if qvec else 0.0
        budget_fit = 0.0
        if c.budget_max:
            ratio = p.price_aed / c.budget_max
            budget_fit = 1 - abs(0.9 - ratio)  # best value sits a little under the ceiling
        score = (0.5 if exact else 0.0) + 0.3 * max(semantic, 0) + 0.2 * budget_fit
        matches.append(Match(p, round(score, 4), reasons, exact))
    matches.sort(key=lambda m: m.score, reverse=True)
    return matches[:limit], relaxed


def similar_properties(db: Session, p: Property, limit: int = 4) -> list[Match]:
    provider = get_provider()
    rows = list(db.scalars(select(Property).where(
        Property.workspace_id == p.workspace_id, Property.id != p.id, Property.listing_type == p.listing_type,
    )))
    ensure_embeddings(db, rows + [p], provider, property_text)
    out = []
    for r in rows:
        sim = cosine(p.embedding, r.embedding)
        price_sim = 1 - min(abs(r.price_aed - p.price_aed) / max(p.price_aed, 1), 1)
        same_area = 1.0 if r.location == p.location else 0.0
        beds = 1.0 if r.bedrooms == p.bedrooms else 0.0
        score = 0.35 * sim + 0.25 * price_sim + 0.2 * same_area + 0.2 * beds
        reasons = []
        if same_area:
            reasons.append(f"Also in {r.location}")
        if beds:
            reasons.append(f"Same bedroom count ({r.bedrooms})")
        if price_sim > 0.8:
            reasons.append(f"Similar price ({fmt_aed(r.price_aed)})")
        out.append(Match(r, round(score, 4), reasons or ["Similar description and features"], False))
    out.sort(key=lambda m: m.score, reverse=True)
    return out[:limit]


def retrieve_knowledge(db: Session, workspace_id: int, question: str, k: int = 3) -> list[tuple[KnowledgeChunk, float]]:
    provider = get_provider()
    chunks = list(db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.workspace_id == workspace_id)))
    if not chunks:
        return []
    ensure_embeddings(db, chunks, provider, lambda c: f"{c.title}. {c.content}")
    qv = provider.embed([question])[0]
    scored = sorted(((c, cosine(qv, c.embedding)) for c in chunks), key=lambda t: t[1], reverse=True)
    return [(c, s) for c, s in scored[:k] if s > 0.05]


def property_card(p: Property) -> dict:
    return {
        "id": p.id, "reference": p.reference, "title": p.title, "location": p.location,
        "community": p.community, "property_type": p.property_type, "bedrooms": p.bedrooms,
        "bathrooms": p.bathrooms, "price_aed": p.price_aed, "size_sqft": p.size_sqft,
        "listing_type": p.listing_type, "status": p.status, "image": (p.images or [None])[0],
        "amenities": (p.amenities or [])[:6],
    }
