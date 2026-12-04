"""EstateFlow AI assistant — orchestrated tool use over the real database.

Pipeline per customer message:
  1. extract   — structured output (intent + requirements + contact) from the LLM (or deterministic parser)
  2. merge     — accumulate requirements in conversation state
  3. tools     — search_properties / retrieve_knowledge / upsert_lead / request_viewing / handoff, executed
                 by our code against PostgreSQL; the model never fabricates inventory
  4. respond   — grounded reply composed from tool results; a guard rejects replies that cite
                 property references not returned by the search
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Appointment, Conversation, Lead, Message, Property, User, utcnow
from app.services import automation
from app.services.activity import log_activity
from app.services.ai.provider import AIProviderError, get_provider
from app.services.appointments import fmt_gst, next_free_slot
from app.services.leads import apply_qualification, find_duplicates, normalize_phone, pick_agent
from app.services.property_search import (
    Match, SearchCriteria, fmt_aed, property_card, retrieve_knowledge, search_properties,
)

Intent = Literal["property_search", "provide_contact", "schedule_viewing", "general_question",
                 "human_agent", "greeting", "other"]

LOCATION_ALIASES = {
    "dubai marina": "Dubai Marina", "marina": "Dubai Marina",
    "downtown": "Downtown Dubai", "downtown dubai": "Downtown Dubai", "burj khalifa": "Downtown Dubai",
    "business bay": "Business Bay", "palm jumeirah": "Palm Jumeirah", "the palm": "Palm Jumeirah", "palm": "Palm Jumeirah",
    "jvc": "Jumeirah Village Circle", "jumeirah village circle": "Jumeirah Village Circle",
    "jbr": "Jumeirah Beach Residence", "jumeirah beach residence": "Jumeirah Beach Residence",
    "jlt": "Jumeirah Lake Towers", "jumeirah lake towers": "Jumeirah Lake Towers",
    "dubai hills": "Dubai Hills Estate", "dubai hills estate": "Dubai Hills Estate",
    "arabian ranches": "Arabian Ranches", "creek harbour": "Dubai Creek Harbour", "dubai creek": "Dubai Creek Harbour",
    "difc": "DIFC", "city walk": "City Walk", "bluewaters": "Bluewaters Island",
    "mbr city": "Mohammed Bin Rashid City", "mohammed bin rashid city": "Mohammed Bin Rashid City",
    "emaar beachfront": "Emaar Beachfront", "dubai south": "Dubai South", "al barsha": "Al Barsha",
}
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
_TYPES = {"apartment": "apartment", "apartments": "apartment", "flat": "apartment", "villa": "villa",
          "villas": "villa", "townhouse": "townhouse", "town house": "townhouse", "penthouse": "penthouse",
          "duplex": "duplex", "office": "office"}
_AMENITIES = ["pool", "gym", "sea view", "marina view", "burj view", "balcony", "maid", "parking",
              "garden", "beach", "furnished", "study", "golf"]
_REF_RE = re.compile(r"\bEF-[A-Z]{2,4}-\d{3,5}\b", re.I)


class Extraction(BaseModel):
    intent: Intent = "other"
    location: str | None = None
    property_type: Literal["apartment", "villa", "townhouse", "penthouse", "duplex", "office"] | None = None
    bedrooms: int | None = Field(default=None, description="0 means studio")
    budget_min: int | None = None
    budget_max: int | None = Field(default=None, description="AED. Sale price, or annual rent if renting")
    listing_type: Literal["sale", "rent"] | None = None
    amenities: list[str] = Field(default_factory=list)
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    property_reference: str | None = Field(default=None, description="e.g. EF-DM-1021 if mentioned")
    selection_index: int | None = Field(default=None, description="1-based index if user picks 'the first/second one'")


class ComposedReply(BaseModel):
    reply: str


# ---------------------------------------------------------------- deterministic extraction (demo / mock mode)

def _parse_money(text: str) -> tuple[int | None, int | None]:
    t = text.lower().replace(",", "")
    vals = []
    for m in re.finditer(r"(aed|dhs?|budget|under|below|up to|max(?:imum)?|around|about|between|to|-)?\s*"
                         r"(\d+(?:\.\d+)?)\s*(m\b|mn\b|million|k\b|thousand)?", t):
        prefix, num, unit = m.group(1), float(m.group(2)), m.group(3)
        after = t[m.end():m.end() + 12]
        if unit in ("m", "mn", "million"):
            vals.append(int(num * 1_000_000))
        elif unit in ("k", "thousand"):
            vals.append(int(num * 1_000))
        elif prefix in ("aed", "dh", "dhs", "budget") or (num >= 10_000 and not re.match(r"\s*(sq|ft|sqft)", after)):
            if num >= 10_000:
                vals.append(int(num))
    if not vals:
        return None, None
    if len(vals) >= 2 and re.search(r"between|\d\s*(-|to)\s*\d", t):
        return min(vals[:2]), max(vals[:2])
    return None, max(vals)


def mock_extract(text: str) -> Extraction:
    low = text.lower()
    e = Extraction()
    for alias in sorted(LOCATION_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", low):
            e.location = LOCATION_ALIASES[alias]
            break
    if re.search(r"\bstudio\b", low):
        e.bedrooms = 0
    else:
        m = re.search(r"(\d+|one|two|three|four|five|six|seven)\s*[- ]?\s*(?:bed(?:room)?s?|br|bhk)\b", low)
        if m:
            e.bedrooms = int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS[m.group(1)]
    for word, ptype in _TYPES.items():
        if re.search(rf"\b{word}\b", low):
            e.property_type = ptype
            break
    if re.search(r"\b(rent|rental|lease|per year|yearly|annual)\b", low):
        e.listing_type = "rent"
    elif re.search(r"\b(buy|purchase|invest|investment|own|for sale)\b", low):
        e.listing_type = "sale"
    money_text = re.sub(r"(\d+|one|two|three|four|five|six)\s*[- ]?\s*(bed(room)?s?|br|bhk)", " ", low)
    e.budget_min, e.budget_max = _parse_money(money_text)
    e.amenities = [a for a in _AMENITIES if a in low]
    em = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)  # no trailing sentence punctuation
    if em:
        e.email = em.group(0)
    ph = re.search(r"(\+?\d[\d\s-]{7,}\d)", text.replace(e.email or "\0", ""))
    if ph and len(re.sub(r"\D", "", ph.group(1))) >= 9:
        e.phone = ph.group(1).strip()
    nm = re.search(r"(?:[Mm]y name is|[Nn]ame:|[Tt]his is|I am|I'm)\s+([A-Z][a-zA-Z'-]+(?:\s+[A-Z][a-zA-Z'-]+){0,2})", text)
    if nm:
        e.name = nm.group(1).strip()
    ref = _REF_RE.search(text)
    if ref:
        e.property_reference = ref.group(0).upper()
    for word, idx in (("first", 1), ("second", 2), ("third", 3), ("1st", 1), ("2nd", 2), ("3rd", 3)):
        if re.search(rf"\b{word}\b", low):
            e.selection_index = idx
            break

    if re.search(r"\b(human|real person|agent|call me|speak to|talk to someone|representative)\b", low):
        e.intent = "human_agent"
    elif re.search(r"\b(view|viewing|visit|see it|see the|book|schedule|appointment)\b", low):
        e.intent = "schedule_viewing"
    elif (e.email or e.phone or e.name) and not (e.location or e.budget_max or e.bedrooms is not None):
        e.intent = "provide_contact"
    elif e.location or e.budget_max or e.bedrooms is not None or e.property_type:
        e.intent = "property_search"
    elif re.search(r"\b(fee|fees|golden visa|visa|mortgage|process|dld|service charge|off[- ]plan|how|what|why|can i|commission)\b", low):
        e.intent = "general_question"
    elif re.fullmatch(r"\s*(hi|hello|hey|salam|salaam|marhaba|good (morning|afternoon|evening))[\s!.]*", low):
        e.intent = "greeting"
    return e


# ---------------------------------------------------------------- orchestration

class AssistantResult(BaseModel):
    reply: str
    intent: str
    requirements: dict
    missing_fields: list[str]
    recommendations: list[dict]
    relaxed_search: bool = False
    knowledge_sources: list[dict] = Field(default_factory=list)
    lead: dict | None = None
    appointment: dict | None = None
    actions: list[dict] = Field(default_factory=list)
    next_action: str
    provider: str
    handoff: bool = False


def _merge(state: dict, e: Extraction) -> dict:
    s = dict(state)
    for k in ("location", "property_type", "bedrooms", "budget_min", "budget_max", "listing_type", "name", "email", "phone"):
        v = getattr(e, k)
        if v is not None and v != "":
            s[k] = v
    if e.amenities:
        s["amenities"] = sorted(set(s.get("amenities", []) + e.amenities))
    if s.get("budget_max") and not s.get("listing_type") and s["budget_max"] >= 1_000_000:
        s["listing_type"] = "sale"
        s["listing_type_inferred"] = True
    return s


def _missing(s: dict) -> list[str]:
    missing = []
    if not s.get("location"):
        missing.append("location")
    if not s.get("budget_max"):
        missing.append("budget")
    if s.get("bedrooms") is None and s.get("property_type") not in ("office",):
        missing.append("bedrooms")
    if not s.get("listing_type"):
        missing.append("listing_type")
    return missing


_QUESTIONS = {
    "location": "Which area of Dubai do you prefer (e.g. Dubai Marina, Downtown, Dubai Hills)?",
    "budget": "What is your budget in AED?",
    "bedrooms": "How many bedrooms do you need?",
    "listing_type": "Are you looking to buy or to rent?",
}


def _next_action(s: dict, lead: Lead | None, recs: list[Match], appt: Appointment | None, handoff: bool) -> str:
    if handoff:
        return "Customer requested a human — the assigned agent should reply in this conversation now."
    if appt:
        return f"Confirm viewing of {appt.property.reference if appt.property else 'property'} and send the location pin."
    refs = [m.property.reference for m in recs] or s.get("last_recommendations", [])
    if lead and lead.status == "qualified":
        return (f"Qualified lead (score {lead.score}). Call within 1 hour"
                + (f" and offer viewings for {', '.join(refs[:2])}." if refs else " to confirm requirements."))
    if lead:
        return f"Lead captured (score {lead.score}). Confirm budget and timeline on first call."
    if recs:
        return "Customer is browsing matches — capture name and phone to qualify the lead."
    return "Collect location, budget and bedroom requirements."


def _upsert_lead(db: Session, conv: Conversation, s: dict, source: str, actor_user: User | None) -> tuple[Lead, bool, bool]:
    raw_phone = s.get("phone") or (conv.external_id if conv.channel == "whatsapp" else None)
    phone = "+" + normalize_phone(raw_phone) if normalize_phone(raw_phone) else None
    existing = conv.lead or next(iter(find_duplicates(db, conv.workspace_id, s.get("email"), phone)), None)
    created = existing is None
    lead = existing or Lead(workspace_id=conv.workspace_id, name=s.get("name") or conv.customer_name or "Unknown",
                            source=source, status="new")
    if created:
        db.add(lead)
    lead.name = s.get("name") or lead.name
    lead.email = s.get("email") or lead.email
    if phone:
        lead.phone = lead.phone or phone
    if conv.channel == "whatsapp":
        lead.whatsapp_number = lead.whatsapp_number or phone
        lead.whatsapp_opt_in = True  # customer-initiated WhatsApp conversation
    lead.budget_min = s.get("budget_min") or lead.budget_min
    lead.budget_max = s.get("budget_max") or lead.budget_max
    lead.preferred_location = s.get("location") or lead.preferred_location
    lead.property_type = s.get("property_type") or lead.property_type
    if s.get("bedrooms") is not None:
        lead.bedrooms = s["bedrooms"]
    lead.listing_type = s.get("listing_type") or lead.listing_type
    beds = s.get("bedrooms")
    lead.requirements = "; ".join(filter(None, [
        f"{'Studio' if beds == 0 else f'{beds}-bed' if beds is not None else ''} {s.get('property_type') or 'property'}".strip(),
        f"in {s['location']}" if s.get("location") else None,
        f"budget up to {fmt_aed(s['budget_max'])}" if s.get("budget_max") else None,
        f"to {'rent' if s.get('listing_type') == 'rent' else 'buy'}" if s.get("listing_type") else None,
        f"wants: {', '.join(s['amenities'])}" if s.get("amenities") else None,
    ]))
    lead.last_contact_at = utcnow()
    if not lead.assigned_agent_id:
        agent = pick_agent(db, conv.workspace_id)
        lead.assigned_agent_id = agent.id if agent else None
    db.flush()
    newly_qualified = apply_qualification(db, lead)
    conv.lead_id = lead.id
    conv.lead = lead
    db.flush()
    log_activity(db, conv.workspace_id, "lead_created" if created else "lead_updated",
                 f"Lead {'created' if created else 'updated'} from {conv.channel} conversation",
                 lead_id=lead.id, actor_type="ai",
                 description=lead.requirements, details={"conversation_id": conv.id, "score": lead.score})
    return lead, created, newly_qualified


def _compose(provider, user_text: str, s: dict, missing: list[str], recs: list[Match], relaxed: bool,
             knowledge, lead: Lead | None, lead_created: bool, appt: Appointment | None, handoff: bool,
             intent: str, viewing_blocker: str | None) -> tuple[str, bool]:
    """Returns (reply, grounded_fallback_used)."""
    def mock() -> ComposedReply:
        parts: list[str] = []
        if handoff:
            parts.append("Of course — I'm connecting you with one of our property consultants now. "
                         "They will reply in this conversation shortly.")
        elif intent == "greeting" and not s:
            parts.append("Hello! I'm the EstateFlow AI property assistant. Tell me what you're looking for — "
                         "area, budget, number of bedrooms, and whether you want to buy or rent.")
        if knowledge and intent == "general_question":
            top = knowledge[0][0]
            parts.append(f"{top.content}\n\n(Source: {top.title} — general guidance, not legal or financial advice.)")
        elif intent == "general_question" and not knowledge:
            parts.append("I don't have verified information on that in our knowledge base, so I'd rather not guess. "
                         "A consultant can confirm the details for you.")
        if appt:
            parts.append(f"I've requested a viewing of {appt.property.title} ({appt.property.reference}) for "
                         f"{fmt_gst(appt.starts_at)}. {appt.agent.full_name if appt.agent else 'Our team'} will confirm shortly.")
        elif viewing_blocker:
            parts.append(viewing_blocker)
        if recs and not appt:
            beds = s.get("bedrooms")
            desc = " ".join(filter(None, [
                ("studio" if beds == 0 else f"{beds}-bedroom") if beds is not None else None,
                (s["property_type"] + ("es" if s["property_type"].endswith("ouse") else "s")) if s.get("property_type") and len(recs) != 1
                else (s.get("property_type") or "properties"),
            ]))
            where = f" in {s['location']}" if s.get("location") else ""
            budget = f" within {fmt_aed(s['budget_max'])}" if s.get("budget_max") else ""
            head = (f"I couldn't find an exact match for {desc}{where}{budget}, but these are the closest available options:"
                    if relaxed else f"I found {len(recs)} available {desc}{where}{budget} in our listings:")
            lines = [head]
            for i, m in enumerate(recs, 1):
                p = m.property
                lines.append(f"{i}. {p.title} ({p.reference}) — {fmt_aed(p.price_aed)}"
                             f"{'/yr' if p.listing_type == 'rent' else ''}, "
                             f"{'Studio' if p.bedrooms == 0 else f'{p.bedrooms} bed'}, {p.size_sqft:,} sqft"
                             f"\n   Why: {'; '.join(m.reasons[:3])}")
            parts.append("\n".join(lines))
        elif s and not recs and intent == "property_search" and not missing[:1] == ["location"]:
            parts.append("I checked our current listings and there are no available properties matching those "
                         "criteria right now. Would you consider a different area or budget?")
        if lead and lead_created:
            agent = lead.assigned_agent.full_name if lead.assigned_agent else "a consultant"
            parts.append(f"Thank you{', ' + lead.name.split()[0] if lead.name and lead.name != 'Unknown' else ''}! "
                         f"I've shared your requirements with {agent}, who will be in touch.")
        q = [_QUESTIONS[f] for f in missing[:2]]
        if q and not handoff and intent not in ("general_question",):
            parts.append(("To narrow it down: " if recs else "") + " ".join(q))
        elif recs and not lead and not handoff:
            parts.append("Would you like to arrange a viewing? Please share your name and phone number or email.")
        if not parts:
            parts.append("Could you tell me a little more about the property you're looking for — area, budget and bedrooms?")
        return ComposedReply(reply="\n\n".join(parts))

    if not provider.is_live:
        return mock().reply, False

    facts = {
        "customer_message": user_text, "known_requirements": s, "missing_fields": missing,
        "search_results": [{**property_card(m.property), "why_it_matches": m.reasons} for m in recs],
        "results_are_close_alternatives": relaxed,
        "knowledge_snippets": [{"title": c.title, "content": c.content} for c, _ in knowledge],
        "lead_created": bool(lead and lead_created),
        "assigned_agent": lead.assigned_agent.full_name if lead and lead.assigned_agent else None,
        "viewing_requested": {"property": appt.property.reference, "time": fmt_gst(appt.starts_at)} if appt else None,
        "viewing_blocker": viewing_blocker, "handoff_to_human": handoff,
    }
    allowed = {m.property.reference.upper() for m in recs} | ({appt.property.reference.upper()} if appt else set())
    try:
        out = provider.structured(
            "You are EstateFlow AI, a professional Dubai real estate assistant on chat/WhatsApp. "
            "Write a concise, warm reply (max 120 words, plain text, numbered list for properties). "
            "STRICT RULES: mention ONLY properties in search_results, with their exact reference, price and "
            "bedrooms; never invent availability, prices, features, fees or legal facts. If no results, say so. "
            "Use knowledge_snippets for general questions and add that it is general guidance. "
            "Ask for up to two missing_fields. If results exist and no lead is created, ask for name and phone.",
            f"Facts (JSON): {facts}", ComposedReply, mock,
        )
        cited = {r.upper() for r in _REF_RE.findall(out.reply)}
        if not cited <= allowed:
            return mock().reply, True  # model cited a property we did not retrieve: reject
        return out.reply, False
    except AIProviderError:
        raise


def handle_message(db: Session, conv: Conversation, text: str, *, actor_user: User | None = None) -> AssistantResult:
    provider = get_provider()
    ws = conv.workspace_id
    state = dict(conv.extracted or {})
    actions: list[dict] = []

    # 1. structured extraction
    known_locations = sorted({l for (l,) in db.execute(select(Property.location).where(Property.workspace_id == ws).distinct())})
    e = provider.structured(
        "Extract the customer's real estate intent and requirements from their latest message. "
        "Budgets are in AED: '2M' = 2000000, '150k' = 150000. Map areas to one of the known locations when possible. "
        "Studio = 0 bedrooms. Only fill fields the customer actually stated; leave others null.",
        f"Known locations: {known_locations}\nPrevious requirements: {state}\nCustomer message: {text}",
        Extraction, lambda: mock_extract(text),
    )
    actions.append({"tool": "extract_requirements", "result": e.model_dump(exclude_none=True, exclude_defaults=True)})
    s = _merge(state, e)
    missing = _missing(s)

    recs: list[Match] = []
    relaxed = False
    knowledge = []
    lead: Lead | None = conv.lead
    lead_created = False
    appt: Appointment | None = None
    handoff = False
    viewing_blocker: str | None = None

    # 2. tools
    if e.intent == "human_agent":
        conv.handled_by = "human"
        handoff = True
        actions.append({"tool": "handoff_to_human", "result": "AI paused for this conversation"})
        if conv.lead_id:
            log_activity(db, ws, "handoff", "Customer requested a human agent", lead_id=conv.lead_id, actor_type="ai")

    if e.intent == "general_question":
        knowledge = retrieve_knowledge(db, ws, text)
        actions.append({"tool": "retrieve_knowledge", "result": [{"title": c.title, "similarity": round(sc, 3)} for c, sc in knowledge]})

    criteria = SearchCriteria(
        location=s.get("location"), property_type=s.get("property_type"), bedrooms=s.get("bedrooms"),
        budget_min=s.get("budget_min"), budget_max=s.get("budget_max"), listing_type=s.get("listing_type"),
        amenities=s.get("amenities", []), query_text=text if e.intent == "property_search" else None,
    )
    enough = sum([bool(s.get("location")), bool(s.get("budget_max")), s.get("bedrooms") is not None,
                  bool(s.get("property_type"))]) >= 2
    if e.intent == "property_search" and enough:
        recs, relaxed = search_properties(db, ws, criteria, limit=3)
        s["last_recommendations"] = [m.property.reference for m in recs]
        actions.append({"tool": "search_properties", "result": {
            "filters": {k: v for k, v in criteria.__dict__.items() if v not in (None, [], "") and k != "query_text"},
            "relaxed": relaxed, "matches": [m.property.reference for m in recs]}})
        if recs:  # logged even before a lead exists, so analytics counts every recommendation made
            log_activity(db, ws, "recommendation", f"AI recommended {len(recs)} properties",
                         lead_id=conv.lead_id, actor_type="ai",
                         details={"refs": s["last_recommendations"], "conversation_id": conv.id, "channel": conv.channel})

    # Lead capture: name + phone/email, or any WhatsApp customer once requirements are known
    has_contact = bool(s.get("phone") or s.get("email") or conv.channel == "whatsapp")
    has_reqs = bool(s.get("location") or s.get("budget_max"))
    if has_contact and (s.get("name") or conv.customer_name) and has_reqs:
        before_status = lead.status if lead else None
        lead, lead_created, newly_qualified = _upsert_lead(
            db, conv, s, "whatsapp" if conv.channel == "whatsapp" else "ai_assistant", actor_user)
        actions.append({"tool": "upsert_lead", "result": {"lead_id": lead.id, "created": lead_created,
                                                          "score": lead.score, "status": lead.status}})
        if lead_created:
            automation.emit(db, ws, "lead.created", "lead", lead.id, {"source": lead.source})
        if newly_qualified and before_status != "qualified":
            log_activity(db, ws, "lead_qualified", f"Lead auto-qualified (score {lead.score})",
                         lead_id=lead.id, actor_type="ai")
            automation.emit(db, ws, "lead.qualified", "lead", lead.id, {"score": lead.score})

    # Viewing request
    if e.intent == "schedule_viewing":
        ref = e.property_reference
        last = s.get("last_recommendations", [])
        if not ref and e.selection_index and 0 < e.selection_index <= len(last):
            ref = last[e.selection_index - 1]
        if not ref and len(last) == 1:
            ref = last[0]
        prop = db.scalars(select(Property).where(Property.workspace_id == ws, Property.reference == ref)).first() if ref else None
        if not prop:
            viewing_blocker = "Which property would you like to view? You can reply with its reference (e.g. EF-DM-1021) or 'the first one'."
        elif not lead:
            viewing_blocker = (f"I'd be happy to arrange a viewing of {prop.reference}. "
                               "Could you share your name and phone number so the agent can confirm?")
        else:
            start = next_free_slot(db, ws, lead.assigned_agent_id)
            appt = Appointment(workspace_id=ws, lead_id=lead.id, property_id=prop.id, agent_id=lead.assigned_agent_id,
                               starts_at=start, ends_at=start + timedelta(hours=1), status="requested",
                               customer_name=lead.name, customer_phone=lead.phone or lead.whatsapp_number,
                               customer_email=lead.email, notes=f"Requested via {conv.channel}")
            db.add(appt)
            db.flush()
            db.refresh(appt)
            if lead.status in ("new", "contacted", "qualified"):
                lead.status = "viewing_scheduled"
            log_activity(db, ws, "viewing_requested", f"Viewing requested for {prop.reference}",
                         lead_id=lead.id, property_id=prop.id, actor_type="ai", details={"appointment_id": appt.id})
            actions.append({"tool": "request_viewing", "result": {"appointment_id": appt.id, "property": prop.reference}})
            automation.emit(db, ws, "viewing.requested", "appointment", appt.id, {})

    # 3. grounded response
    reply, guarded = _compose(provider, text, s, missing, recs, relaxed, knowledge, lead, lead_created, appt,
                              handoff, e.intent, viewing_blocker)
    if guarded:
        actions.append({"tool": "grounding_guard", "result": "Model reply cited unretrieved properties; replaced with grounded template"})
    conv.extracted = {k: v for k, v in s.items()}
    conv.last_message_at = utcnow()
    db.flush()

    return AssistantResult(
        reply=reply, intent=e.intent,
        requirements={k: v for k, v in s.items() if k not in ("last_recommendations",)},
        missing_fields=missing,
        recommendations=[{**property_card(m.property), "match_score": m.score, "reasons": m.reasons, "exact": m.exact} for m in recs],
        relaxed_search=relaxed,
        knowledge_sources=[{"title": c.title, "similarity": round(sc, 3)} for c, sc in knowledge],
        lead={"id": lead.id, "name": lead.name, "status": lead.status, "score": lead.score,
              "created": lead_created, "assigned_agent": lead.assigned_agent.full_name if lead.assigned_agent else None} if lead else None,
        appointment={"id": appt.id, "starts_at": appt.starts_at.isoformat(), "property": appt.property.reference,
                     "status": appt.status} if appt else None,
        actions=actions, next_action=_next_action(s, lead, recs, appt, handoff), provider=provider.name, handoff=handoff,
    )


def record_turn(db: Session, conv: Conversation, user_text: str, result: AssistantResult | None, *,
                outbound_status: str) -> tuple[Message, Message | None]:
    inbound = Message(workspace_id=conv.workspace_id, conversation_id=conv.id, direction="inbound",
                      sender="customer", body=user_text, status="received")
    db.add(inbound)
    out = None
    if result is not None:
        out = Message(workspace_id=conv.workspace_id, conversation_id=conv.id, direction="outbound", sender="ai",
                      body=result.reply, status=outbound_status,
                      message_type="property_recommendation" if result.recommendations else "text",
                      payload={"recommendations": [r["reference"] for r in result.recommendations],
                               "intent": result.intent})
        db.add(out)
    conv.last_inbound_at = utcnow()
    db.flush()
    return inbound, out
