"""Marketing content generation, grounded strictly in the property record. Output is saved as a draft
and requires human approval; nothing is ever auto-published."""
from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.models import GeneratedContent, Property
from app.services.ai.provider import get_provider
from app.services.property_search import fmt_aed

CONTENT_TYPES = {
    "property_description": ("website", "Property description"),
    "instagram_caption": ("instagram", "Instagram caption"),
    "linkedin_post": ("linkedin", "LinkedIn post"),
    "facebook_ad": ("facebook", "Facebook ad copy"),
    "video_script": ("video", "Property video script"),
    "email_campaign": ("email", "Email campaign draft"),
    "seo_metadata": ("website", "SEO metadata"),
}
TONES = ("professional", "luxury", "friendly", "investor")
LANGUAGES = {"en": "English", "ar": "Arabic"}


class MarketingOutput(BaseModel):
    title: str
    body: str
    hashtags: list[str] = Field(default_factory=list)
    seo_title: str | None = None
    meta_description: str | None = None
    keywords: list[str] = Field(default_factory=list)


def _facts(p: Property) -> dict:
    return {
        "reference": p.reference, "title": p.title, "location": p.location, "community": p.community,
        "type": p.property_type, "bedrooms": p.bedrooms, "bathrooms": p.bathrooms, "size_sqft": p.size_sqft,
        "price": fmt_aed(p.price_aed) + ("/year" if p.listing_type == "rent" else ""),
        "listing": p.listing_type, "furnished": p.furnished, "amenities": p.amenities, "description": p.description,
    }


_OPENERS = {
    "professional": "Now available:",
    "luxury": "Experience refined living —",
    "friendly": "Your new home is waiting!",
    "investor": "Investment opportunity:",
}
_AR_OPENERS = {
    "professional": "متوفر الآن:",
    "luxury": "عِش الفخامة —",
    "friendly": "منزلك الجديد بانتظارك!",
    "investor": "فرصة استثمارية:",
}
_AR_TYPES = {"apartment": "شقة", "villa": "فيلا", "townhouse": "تاون هاوس", "penthouse": "بنتهاوس",
             "duplex": "دوبلكس", "office": "مكتب"}


def _mock(p: Property, content_type: str, tone: str, language: str) -> MarketingOutput:
    beds_en = "Studio" if p.bedrooms == 0 else f"{p.bedrooms}-Bedroom"
    price = fmt_aed(p.price_aed) + ("/year" if p.listing_type == "rent" else "")
    where = f"{p.community}, {p.location}" if p.community else p.location
    am = list(p.amenities or [])
    am3 = ", ".join(am[:3]) if am else "quality finishes"
    loc_tag = "#" + p.location.replace(" ", "")
    tags = [loc_tag, "#DubaiRealEstate", "#DubaiProperty", f"#{p.property_type.title()}",
            "#ForRent" if p.listing_type == "rent" else "#ForSale"]
    action = "rent" if p.listing_type == "rent" else "sale"

    if language == "ar":
        typ = _AR_TYPES.get(p.property_type, "عقار")
        beds_ar = "استوديو" if p.bedrooms == 0 else f"{p.bedrooms} غرف نوم"
        kind = "للإيجار" if p.listing_type == "rent" else "للبيع"
        title = f"{typ} {beds_ar} {kind} في {p.location}"
        lines = {
            "property_description": f"{_AR_OPENERS[tone]} {typ} بمساحة {p.size_sqft:,} قدم مربع تضم {beds_ar} و{p.bathrooms} حمامات في {where}.\n"
                                    f"المرافق: {am3}.\nالسعر: {price}.\nالرقم المرجعي: {p.reference}.",
            "instagram_caption": f"{_AR_OPENERS[tone]} {title} ✨\n📍 {where}\n🛏 {beds_ar} | 📐 {p.size_sqft:,} قدم²\n💰 {price}\n"
                                 f"تواصلوا معنا عبر الرسائل لحجز معاينة. المرجع: {p.reference}",
            "linkedin_post": f"{_AR_OPENERS[tone]} {title}.\nالمساحة {p.size_sqft:,} قدم مربع، {am3}.\nالسعر {price}. للاستفسار والمعاينة تواصلوا مع فريقنا. ({p.reference})",
            "facebook_ad": f"{title} 🏙\n{am3}\n{price}\nاحجز معاينتك اليوم! المرجع {p.reference}",
            "video_script": f"[المشهد 1 — لقطة خارجية لـ{where}]\nالتعليق: {_AR_OPENERS[tone]} {title}.\n"
                            f"[المشهد 2 — غرفة المعيشة]\nالتعليق: مساحة {p.size_sqft:,} قدم مربع.\n"
                            f"[المشهد 3 — المرافق]\nالتعليق: {am3}.\n[الختام]\nالتعليق: السعر {price}. احجز معاينتك الآن — {p.reference}.",
            "email_campaign": f"الموضوع: {title}\n\nعزيزي العميل،\n\nيسعدنا أن نقدم لكم {typ} {beds_ar} في {where} بمساحة {p.size_sqft:,} قدم مربع.\n"
                              f"المرافق: {am3}.\nالسعر: {price}.\n\nللحجز أو الاستفسار يرجى الرد على هذه الرسالة.\nالمرجع: {p.reference}",
            "seo_metadata": f"{title} | {price}",
        }
        out = MarketingOutput(title=title, body=lines[content_type], hashtags=["#عقارات_دبي", "#دبي", *tags[:2]])
        if content_type == "seo_metadata":
            out.seo_title = f"{title} | {p.reference}"[:60]
            out.meta_description = f"{typ} {beds_ar} {kind} في {where}، {p.size_sqft:,} قدم مربع، {price}."[:160]
            out.keywords = [p.location, typ, "عقارات دبي", kind]
        return out

    title = f"{beds_en} {p.property_type.title()} for {action.title()} in {p.location}"
    opener = _OPENERS[tone]
    investor_line = (" Strong rental demand in the area — speak to us about yields." if tone == "investor" else "")
    bodies = {
        "property_description": (
            f"{opener} this {p.size_sqft:,} sq ft {beds_en.lower()} {p.property_type} in {where} offers "
            f"{p.bedrooms if p.bedrooms else 'an open-plan'} {'bedrooms' if p.bedrooms > 1 else 'bedroom' if p.bedrooms == 1 else 'layout'} "
            f"and {p.bathrooms} bathroom{'s' if p.bathrooms != 1 else ''}"
            f"{', fully furnished' if p.furnished else ''}.\n\n"
            f"Highlights: {', '.join(am[:6]) if am else 'quality finishes throughout'}.\n\n"
            f"Price: {price}. Reference: {p.reference}.{investor_line}"),
        "instagram_caption": (
            f"{opener} {title} ✨\n\n📍 {where}\n🛏 {beds_en} · 🛁 {p.bathrooms} Bath · 📐 {p.size_sqft:,} sq ft\n"
            f"✅ {am3}\n💰 {price}\n\nDM us to book a private viewing. Ref: {p.reference}"),
        "linkedin_post": (
            f"{opener} {title}.\n\nA {p.size_sqft:,} sq ft {p.property_type} in {where} featuring {am3}. "
            f"Listed at {price}.{investor_line}\n\nFor details or a viewing, message our team. (Ref {p.reference})"),
        "facebook_ad": (
            f"🏙 {title}\n{am3}\n{price}\n👉 Book your viewing today — limited availability. Ref {p.reference}"),
        "video_script": (
            f"[Scene 1 — 0:00-0:05 | Aerial/exterior of {where}]\nVO: \"{opener} {title}.\"\n\n"
            f"[Scene 2 — 0:05-0:15 | Living area walkthrough]\nVO: \"{p.size_sqft:,} square feet of living space"
            f"{', fully furnished' if p.furnished else ''}.\"\n\n"
            f"[Scene 3 — 0:15-0:25 | Amenities montage]\nVO: \"Featuring {am3}.\"\n\n"
            f"[Scene 4 — 0:25-0:30 | End card with price & reference]\nVO: \"{price}. Book your viewing — reference {p.reference}.\""),
        "email_campaign": (
            f"Subject: {title} — {price}\n\nHi {{first_name}},\n\nBased on your search, we thought you'd like this "
            f"{beds_en.lower()} {p.property_type} in {where}:\n\n• {p.size_sqft:,} sq ft · {p.bathrooms} bathrooms\n"
            f"• {am3}\n• {price}\n\nReply to this email or WhatsApp us to arrange a viewing.\n\nRef: {p.reference}\n\n"
            f"You're receiving this because you opted in to property updates. Unsubscribe anytime."),
        "seo_metadata": f"{title} | {price}",
    }
    out = MarketingOutput(title=title, body=bodies[content_type], hashtags=tags)
    if content_type == "seo_metadata":
        out.seo_title = f"{title} | {p.reference}"[:60]
        out.meta_description = (f"{beds_en} {p.property_type} for {action} in {where}. {p.size_sqft:,} sq ft, "
                                f"{am3}. {price}.")[:160]
        out.keywords = [p.location, f"{p.location} {p.property_type}", f"{beds_en.lower()} {p.property_type} dubai",
                        f"dubai property for {action}"]
        out.body = f"SEO title: {out.seo_title}\nMeta description: {out.meta_description}\nKeywords: {', '.join(out.keywords)}"
    if content_type in ("email_campaign", "seo_metadata", "property_description", "video_script"):
        out.hashtags = []
    return out


def generate_content(db: Session, workspace_id: int, prop: Property, content_type: str, tone: str, language: str,
                     user_id: int | None = None, execution_id: int | None = None) -> GeneratedContent:
    if content_type not in CONTENT_TYPES:
        raise ValueError(f"Unknown content type {content_type}")
    if tone not in TONES:
        raise ValueError(f"Unknown tone {tone}")
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language {language}")
    platform, label = CONTENT_TYPES[content_type]
    provider = get_provider()
    out = provider.structured(
        f"You are a senior real estate copywriter in Dubai. Write a {label} in {LANGUAGES[language]} with a {tone} "
        "tone. Use ONLY the facts provided — do not invent views, distances, amenities, yields, payment plans or "
        "awards. Include the price and reference exactly as given. Comply with RERA advertising norms: no "
        "guaranteed returns. For seo_metadata: seo_title <= 60 chars, meta_description <= 160 chars.",
        f"Content type: {content_type}\nProperty facts (JSON): {_facts(prop)}",
        MarketingOutput, lambda: _mock(prop, content_type, tone, language),
    )
    gc = GeneratedContent(
        workspace_id=workspace_id, property_id=prop.id, content_type=content_type, platform=platform, tone=tone,
        language=language, title=out.title[:255], body=out.body, status="draft", provider=provider.name,
        details={"hashtags": out.hashtags, "seo_title": out.seo_title, "meta_description": out.meta_description,
                 "keywords": out.keywords},
        created_by_id=user_id, workflow_execution_id=execution_id,
    )
    db.add(gc)
    db.flush()
    return gc
