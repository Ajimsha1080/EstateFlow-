"""Demo workspace seed. All people, buildings and listings are FICTIONAL (DEMO DATA).

Usage:  python -m app.seed            (idempotent: skips if demo workspace exists)
        python -m app.seed --reset    (drops and recreates the demo workspaces)
"""
from __future__ import annotations

import random
import sys
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    Activity, Appointment, Conversation, GeneratedContent, KnowledgeChunk, Lead, Message, Property, User, Workflow,
    WorkflowExecution, Workspace, utcnow,
)
from app.services.ai.provider import hash_embed
from app.services.appointments import GST
from app.services.automation import install_workflows
from app.services.leads import apply_qualification
from app.services.property_search import property_text

DEMO_PASSWORD = "EstateFlow2026!"
DEMO_SLUG = "demo"

AREAS = {
    "Dubai Marina": {"code": "DM", "psf": 1950, "comms": ["Marina Crest Residences", "Harbourline Tower", "Seabreeze Heights"],
                     "types": ["apartment", "apartment", "apartment", "penthouse"], "views": ["Marina view", "Sea view"]},
    "Downtown Dubai": {"code": "DT", "psf": 2600, "comms": ["Boulevard Vista", "Fountain View Residences", "Opera Lane Tower"],
                       "types": ["apartment", "apartment", "penthouse"], "views": ["Burj Khalifa view", "Boulevard view"]},
    "Business Bay": {"code": "BB", "psf": 1750, "comms": ["Canal Edge Residences", "Bay Square Lofts"],
                     "types": ["apartment", "apartment", "duplex", "office"], "views": ["Canal view"]},
    "Palm Jumeirah": {"code": "PJ", "psf": 3300, "comms": ["Frond Villas", "Crescent Shore Residences"],
                      "types": ["villa", "apartment", "penthouse"], "views": ["Sea view", "Beach access"]},
    "Jumeirah Village Circle": {"code": "JVC", "psf": 1050, "comms": ["Circle Park Residences", "Greenline Court"],
                                "types": ["apartment", "apartment", "townhouse"], "views": ["Community view"]},
    "Dubai Hills Estate": {"code": "DH", "psf": 1950, "comms": ["Parkside Villas", "Hills Crest Apartments"],
                           "types": ["villa", "townhouse", "apartment"], "views": ["Golf course view", "Park view"]},
    "Arabian Ranches": {"code": "AR", "psf": 1450, "comms": ["Desert Rose Villas", "Oasis Townhouses"],
                        "types": ["villa", "townhouse"], "views": ["Community view"]},
    "Dubai Creek Harbour": {"code": "DCH", "psf": 2050, "comms": ["Creek Horizon Tower", "Island Edge Residences"],
                            "types": ["apartment", "apartment"], "views": ["Creek view", "Skyline view"]},
    "Jumeirah Beach Residence": {"code": "JBR", "psf": 2150, "comms": ["Sandside Tower"],
                                 "types": ["apartment"], "views": ["Sea view", "Beach access"]},
    "Jumeirah Lake Towers": {"code": "JLT", "psf": 1300, "comms": ["Lakeview Cluster T"],
                             "types": ["apartment", "office"], "views": ["Lake view"]},
    "Mohammed Bin Rashid City": {"code": "MBR", "psf": 1800, "comms": ["Lagoon Villas"],
                                 "types": ["villa", "townhouse"], "views": ["Lagoon view"]},
    "Al Barsha": {"code": "ALB", "psf": 1150, "comms": ["Barsha Gardens"], "types": ["apartment", "villa"],
                  "views": ["Community view"]},
}
COMMON = ["Swimming pool", "Gym", "Covered parking", "Balcony", "Concierge", "Built-in wardrobes",
          "Children's play area", "24/7 security", "Smart home", "Study", "Maid's room"]
VILLA = ["Private garden", "Private pool", "Maid's room", "Driver's room", "Covered parking", "Landscaped terrace"]
SIZES = {0: (420, 520), 1: (720, 920), 2: (1100, 1450), 3: (1550, 2100), 4: (2600, 3800), 5: (4200, 6500), 6: (6500, 9000)}

AGENTS = [
    ("Layla Haddad", "admin", "layla.haddad@estateflow.demo"),
    ("Omar Siddiqui", "manager", "omar.siddiqui@estateflow.demo"),
    ("Priya Nair", "agent", "priya.nair@estateflow.demo"),
    ("James Whitfield", "agent", "james.whitfield@estateflow.demo"),
    ("Aisha Rahman", "agent", "aisha.rahman@estateflow.demo"),
    ("Daniel Costa", "viewer", "daniel.costa@estateflow.demo"),
]

FIRST = ["Ahmed", "Fatima", "Rahul", "Sophie", "Dmitri", "Mei", "Khalid", "Hannah", "Arjun", "Noura", "Lucas", "Ananya",
         "Yusuf", "Elena", "Chen", "Mariam", "Oliver", "Sana", "Viktor", "Grace", "Hamza", "Isabella", "Ravi", "Leila",
         "Thomas", "Zara", "Mohammed", "Emily", "Sergei", "Reem", "Kenji", "Amira", "Patrick", "Divya", "Faisal",
         "Charlotte", "Imran", "Nadia", "Marco", "Hessa", "Ethan", "Shreya", "Tariq", "Olga", "Daniel"]
LAST = ["Al Suwaidi", "Kapoor", "Bennett", "Volkov", "Zhang", "Al Hashimi", "Fischer", "Menon", "Al Marri", "Rossi",
        "Iyer", "Demir", "Petrova", "Wang", "Al Qasimi", "Hughes", "Qureshi", "Ivanov", "O'Connor", "Al Nuaimi",
        "Haddad", "Silva", "Sharma", "Karimi", "Murphy", "Tanaka", "Al Falasi", "Nasser", "Gallagher", "Pillai"]

KNOWLEDGE = [
    ("Transfer fees when buying in Dubai",
     "Buyers in Dubai typically pay a Dubai Land Department (DLD) transfer fee of 4% of the purchase price, plus title "
     "deed issuance and trustee office fees. Exact amounts should be confirmed by the conveyancing trustee at the time of transfer."),
    ("Agency commission",
     "Agency commission in Dubai is commonly around 2% of the purchase price for sales (plus 5% VAT) and around 5% of the "
     "annual rent for rentals. The exact rate is agreed in the agency agreement before any viewing."),
    ("UAE Golden Visa for property investors",
     "Property investors may be eligible for a 10-year UAE Golden Visa when they own property worth at least AED 2 million, "
     "subject to the criteria published by the UAE authorities at the time of application. Rules change, so eligibility "
     "should always be confirmed through official government channels."),
    ("Mortgages for buyers",
     "UAE Central Bank rules cap mortgage loan-to-value ratios. Typically expatriate first-time buyers can borrow up to 80% "
     "on properties up to AED 5 million (UAE nationals up to 85%), with lower limits for higher-value homes, second homes "
     "and off-plan properties. A bank pre-approval is recommended before making an offer."),
    ("Renting: Ejari registration and deposits",
     "Residential tenancy contracts in Dubai must be registered with Ejari, the RERA registration system. Security deposits "
     "are commonly about 5% of the annual rent for unfurnished and 10% for furnished properties, and rent is often paid "
     "in 1 to 4 cheques as agreed with the landlord."),
    ("Off-plan purchases and escrow",
     "Off-plan properties are paid according to the developer's payment plan, and buyer payments are deposited into a "
     "project escrow account regulated under Dubai law. Buyers should check the project is registered with DLD/RERA."),
    ("Service charges",
     "Owners pay annual service charges set per square foot for their building or community. Approved service charge "
     "rates are published through the DLD/RERA service charge index, so they can be checked before buying."),
    ("How viewings work at EstateFlow Realty (workspace policy)",
     "Viewings run daily between 9:00 and 20:00 Gulf Standard Time. Your consultant confirms the slot by WhatsApp or "
     "phone; please bring a copy of your Emirates ID or passport. You can reschedule by replying to the confirmation."),
]


def _phone(rng: random.Random) -> str:
    return f"+97150555{rng.randint(1000, 9999)}"


def _describe(rng, area, comm, ptype, beds, size, amen, view, listing):
    bed_txt = "studio" if beds == 0 else f"{beds}-bedroom"
    opener = rng.choice(["Bright", "Well-presented", "Spacious", "Upgraded", "Contemporary", "Elegant"])
    return (f"{opener} {bed_txt} {ptype} in {comm}, {area}, offering {size:,} sq ft of living space with {view.lower()}. "
            f"Features include {', '.join(a.lower() for a in amen[:4])}. "
            f"{'Available for immediate move-in.' if listing == 'rent' else 'Vacant on transfer.'}")


def _properties(rng: random.Random, ws: int, agent_ids: list[int]) -> list[Property]:
    props: list[Property] = []
    seq = 1001

    def make(area, comm, ptype, beds, price, listing="sale", size=None, status="available", furnished=None, days_ago=None):
        nonlocal seq
        a = AREAS[area]
        size = size or rng.randint(*SIZES[min(beds, 6)])
        view = rng.choice(a["views"])
        pool = (VILLA + COMMON[:3]) if ptype in ("villa", "townhouse") else COMMON
        amen = [view] + rng.sample(pool, k=min(len(pool), rng.randint(4, 7)))
        if ptype == "office":
            amen = [view, "Covered parking", "Fitted office", "24/7 security", "Meeting rooms access"]
        fur = furnished if furnished is not None else (listing == "rent" and rng.random() < 0.4)
        title = (f"{'Studio' if beds == 0 else f'{beds} BR'} {ptype.title()} · {comm}" if ptype != "office"
                 else f"Fitted Office · {comm}")
        p = Property(workspace_id=ws, reference=f"EF-{a['code']}-{seq}", title=title, location=area, community=comm,
                     property_type=ptype, bedrooms=beds, bathrooms=max(1, beds + (1 if beds >= 2 else 0)),
                     price_aed=price, size_sqft=size, amenities=list(dict.fromkeys(amen)), images=[],
                     description=_describe(rng, area, comm, ptype, beds, size, amen, view, listing),
                     status=status, listing_type=listing, furnished=fur, created_by_id=rng.choice(agent_ids))
        p.created_at = utcnow() - timedelta(days=days_ago if days_ago is not None else rng.randint(3, 90))
        seq += 1
        props.append(p)
        return p

    # Hand-picked inventory so the guided demo query has genuine matches and a near-miss.
    make("Dubai Marina", "Marina Crest Residences", "apartment", 2, 1_850_000, size=1_240, days_ago=12)
    make("Dubai Marina", "Harbourline Tower", "apartment", 2, 1_690_000, size=1_180, days_ago=20)
    make("Dubai Marina", "Seabreeze Heights", "apartment", 2, 1_975_000, size=1_330, days_ago=5)
    make("Dubai Marina", "Harbourline Tower", "apartment", 2, 2_250_000, size=1_420, days_ago=30)
    make("Dubai Marina", "Seabreeze Heights", "apartment", 2, 1_780_000, size=1_200, status="reserved", days_ago=40)
    make("Dubai Marina", "Marina Crest Residences", "apartment", 1, 1_150_000, size=820)
    make("Dubai Marina", "Seabreeze Heights", "penthouse", 4, 8_900_000, size=4_100)
    make("Dubai Marina", "Harbourline Tower", "apartment", 2, 165_000, listing="rent", size=1_210)
    make("Dubai Marina", "Marina Crest Residences", "apartment", 1, 110_000, listing="rent", size=790)

    for area, a in AREAS.items():
        for _ in range(rng.randint(2, 4)):
            ptype = rng.choice(a["types"])
            if ptype in ("villa",):
                beds = rng.choice([3, 4, 4, 5, 6])
            elif ptype == "townhouse":
                beds = rng.choice([3, 3, 4])
            elif ptype == "penthouse":
                beds = rng.choice([3, 4, 5])
            elif ptype == "office":
                beds = 0
            elif ptype == "duplex":
                beds = rng.choice([2, 3])
            else:
                beds = rng.choice([0, 1, 1, 2, 2, 3])
            size = rng.randint(*SIZES[min(beds, 6)]) if ptype != "office" else rng.randint(800, 2500)
            listing = "rent" if rng.random() < 0.3 else "sale"
            psf = a["psf"] * (1.35 if ptype == "penthouse" else 1.0) * rng.uniform(0.88, 1.12)
            price = int(size * psf / 5000) * 5000
            if listing == "rent":
                price = int(price * rng.uniform(0.055, 0.07) / 1000) * 1000
            status = rng.choices(["available", "reserved", "sold", "rented"], [0.8, 0.08, 0.06, 0.06])[0]
            if status == "sold" and listing == "rent":
                status = "rented"
            if status == "rented" and listing == "sale":
                status = "sold"
            make(area, rng.choice(a["comms"]), ptype, beds, price, listing=listing, size=size, status=status)
    for p in props:
        p.embedding, p.embedding_model = hash_embed(property_text(p)), "hash-256"
    return props


def seed(db: Session, reset: bool = False) -> Workspace:
    existing = db.scalars(select(Workspace).where(Workspace.slug == DEMO_SLUG)).first()
    if existing and not reset:
        print("Demo workspace already exists — skipping (use --reset to recreate).")
        return existing
    for slug in (DEMO_SLUG, "isolation-test"):
        ws = db.scalars(select(Workspace).where(Workspace.slug == slug)).first()
        if ws:
            db.delete(ws)
    db.flush()

    rng = random.Random(2026)
    now = utcnow()
    ws = Workspace(name="EstateFlow Demo Realty", slug=DEMO_SLUG, is_demo=True, timezone="Asia/Dubai",
                   settings={"seeded_at": now.isoformat()})
    db.add(ws)
    db.flush()

    pw = hash_password(DEMO_PASSWORD)
    users = []
    for name, role, email in AGENTS:
        u = User(workspace_id=ws.id, email=email, full_name=name, role=role, password_hash=pw,
                 phone=_phone(rng))
        db.add(u)
        users.append(u)
    db.flush()
    sales = [u for u in users if u.role in ("agent", "manager")]

    props = _properties(rng, ws.id, [u.id for u in sales])
    db.add_all(props)
    for title, content in KNOWLEDGE:
        db.add(KnowledgeChunk(workspace_id=ws.id, title=title, content=content, source="EstateFlow knowledge base (demo)",
                              embedding=hash_embed(f"{title}. {content}"), embedding_model="hash-256"))
    install_workflows(db, ws.id)
    db.flush()

    # ---------------------------------------------------------------- leads
    statuses = ["new"] * 9 + ["contacted"] * 9 + ["qualified"] * 8 + ["viewing_scheduled"] * 6 + ["negotiation"] * 4 + \
               ["converted"] * 5 + ["lost"] * 4
    sources = ["property_portal"] * 10 + ["website"] * 8 + ["whatsapp"] * 7 + ["instagram"] * 5 + ["referral"] * 4 + \
              ["facebook"] * 3 + ["walk_in"] * 2 + ["linkedin"] * 2 + ["ai_assistant"] * 4
    avail = [p for p in props if p.status == "available"]
    leads: list[Lead] = []
    used_names = set()
    for i, status in enumerate(statuses):
        while True:
            name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            if name not in used_names:
                used_names.add(name)
                break
        target = rng.choice(avail)
        days = int(rng.triangular(0, 60, 4))
        created = now - timedelta(days=days, hours=rng.randint(0, 20))
        budget = int(target.price_aed * rng.uniform(1.0, 1.2) / 50_000) * 50_000 if target.listing_type == "sale" \
            else int(target.price_aed * rng.uniform(1.0, 1.15) / 5_000) * 5_000
        has_email = rng.random() < 0.8
        phone = _phone(rng)
        src = sources[i % len(sources)]
        beds_txt = "studio" if target.bedrooms == 0 else f"{target.bedrooms}-bed"
        lead = Lead(
            workspace_id=ws.id, name=name,
            email=f"{name.lower().replace(' ', '.').replace(chr(39), '')}@example.com" if has_email else None,
            phone=phone, whatsapp_number=phone if rng.random() < 0.75 else None,
            budget_max=budget if rng.random() < 0.9 else None, preferred_location=target.location,
            property_type=target.property_type, bedrooms=target.bedrooms if target.property_type != "office" else None,
            listing_type=target.listing_type,
            requirements=f"{beds_txt} {target.property_type} in {target.location}"
                         + rng.choice(["", ", ready to move", ", cash buyer", ", needs parking", ", sea view preferred",
                                       ", moving within 3 months", ", investment, rental yield focus"]),
            source=src, status="new", assigned_agent_id=rng.choice(sales).id,
            whatsapp_opt_in=rng.random() < 0.7, email_opt_in=has_email and rng.random() < 0.6, is_demo=True,
        )
        lead.created_at = lead.updated_at = created
        db.add(lead)
        db.flush()
        apply_qualification(db, lead)
        lead.status = status
        if status not in ("new",):
            lead.last_contact_at = created + timedelta(hours=rng.randint(1, 48))
        if status in ("new", "contacted", "qualified", "viewing_scheduled", "negotiation"):
            lead.next_follow_up_at = now + timedelta(hours=rng.randint(-30, 96))
        leads.append(lead)
        _act(db, ws.id, lead.id, "lead_created", f"Lead captured from {src.replace('_', ' ')}", created, "system")
        if status != "new":
            _act(db, ws.id, lead.id, "status_changed", f"Status: new → {status.replace('_', ' ')}",
                 created + timedelta(hours=rng.randint(2, 72)), "user")
    db.flush()

    # ---------------------------------------------------------------- appointments
    for lead in [l for l in leads if l.status in ("viewing_scheduled", "negotiation", "converted", "lost")]:
        prop = rng.choice([p for p in props if p.location == lead.preferred_location] or props)
        future = lead.status == "viewing_scheduled"
        day = now + timedelta(days=rng.randint(1, 9)) if future else now - timedelta(days=rng.randint(2, 25))
        start = day.astimezone(GST).replace(hour=rng.choice([10, 11, 14, 16, 17, 18]), minute=0, second=0, microsecond=0)
        status = rng.choice(["confirmed", "requested"]) if future else rng.choice(["completed", "completed", "no_show"])
        a = Appointment(workspace_id=ws.id, lead_id=lead.id, property_id=prop.id, agent_id=lead.assigned_agent_id,
                        starts_at=start, ends_at=start + timedelta(hours=1), status=status, customer_name=lead.name,
                        customer_phone=lead.phone, customer_email=lead.email, is_demo=True,
                        confirmation_status="simulated" if status != "requested" else None,
                        notes="Seeded demo viewing")
        db.add(a)
        _act(db, ws.id, lead.id, "viewing_requested", f"Viewing {'booked' if future else status} for {prop.reference}",
             start - timedelta(days=2), "user")

    # ---------------------------------------------------------------- conversations (seeded, simulation)
    convs = [
        (leads[3], "Hi, I'm looking for a 2 bedroom apartment in Dubai Marina, budget around 1.9M",
         "I found 3 available 2-bedroom apartments in Dubai Marina within AED 1.9M in our listings. Would you like to arrange a viewing?"),
        (leads[7], "Do you have villas in Dubai Hills for rent?",
         "Yes — I can help with that. What is your annual budget in AED, and how many bedrooms do you need?"),
        (leads[12], "Can someone call me about the JVC apartment?",
         "Of course — I'm connecting you with one of our property consultants now."),
    ]
    for i, (lead, q, a) in enumerate(convs):
        t = now - timedelta(days=i * 2 + 1, hours=3)
        c = Conversation(workspace_id=ws.id, lead_id=lead.id, channel="whatsapp", external_id=lead.phone.lstrip("+"),
                         customer_name=lead.name, mode="simulation", handled_by="human" if i == 2 else "ai",
                         extracted={}, last_message_at=t + timedelta(seconds=4), last_inbound_at=t, is_demo=True)
        db.add(c)
        db.flush()
        db.add(Message(workspace_id=ws.id, conversation_id=c.id, direction="inbound", sender="customer", body=q,
                       status="received", created_at=t))
        db.add(Message(workspace_id=ws.id, conversation_id=c.id, direction="outbound", sender="ai", body=a,
                       status="simulated", created_at=t + timedelta(seconds=4)))

    # ---------------------------------------------------------------- execution history (seeded)
    wfs = {w.key: w for w in db.scalars(select(Workflow).where(Workflow.workspace_id == ws.id))}
    for i in range(26):
        key = rng.choices(list(wfs), [5, 3, 2, 2, 1, 1])[0]
        wf = wfs[key]
        t = now - timedelta(days=rng.uniform(0.3, 21))
        failed = rng.random() < 0.1
        steps = []
        for j, st in enumerate(wf.steps):
            if failed and j == len(wf.steps) - 1:
                steps.append({"id": st["id"], "name": st["name"], "status": "failed",
                              "detail": "SMTP not reachable (seeded example failure)", "duration_ms": 1200})
            else:
                steps.append({"id": st["id"], "name": st["name"],
                              "status": "simulated" if "Send" in st["name"] or "Notify" in st["name"] else "success",
                              "detail": "Seeded demo execution", "duration_ms": rng.randint(20, 900)})
        dur = sum(s["duration_ms"] for s in steps)
        ent_type = {"new_lead": "lead", "whatsapp_followup": "lead", "property_matching": "lead",
                    "appointment": None, "marketing_content": "property", "daily_report": None}[key]
        ex = WorkflowExecution(workspace_id=ws.id, workflow_id=wf.id, status="failed" if failed else "succeeded",
                               engine_used="local_simulation", trigger_event=wf.trigger_event,
                               triggered_by="schedule" if key == "daily_report" else "event",
                               entity_type=ent_type,
                               entity_id=(rng.choice(leads).id if ent_type == "lead" else rng.choice(props).id if ent_type else None),
                               input={"seed": True}, output={}, steps=steps,
                               error=f"Step '{steps[-1]['name']}' failed: SMTP not reachable (seeded example failure)" if failed else None,
                               created_at=t, started_at=t, finished_at=t + timedelta(milliseconds=dur), duration_ms=dur,
                               is_demo=True)
        db.add(ex)
        wf.last_run_at = max(wf.last_run_at or t, t)

    # ---------------------------------------------------------------- marketing content (seeded)
    from app.services.marketing import _mock
    for p, ct, tone, status in [(props[0], "instagram_caption", "luxury", "approved"),
                                (props[2], "property_description", "professional", "draft"),
                                (props[6], "video_script", "luxury", "draft"),
                                (props[1], "linkedin_post", "investor", "approved")]:
        out = _mock(p, ct, tone, "en")
        db.add(GeneratedContent(workspace_id=ws.id, property_id=p.id, content_type=ct, platform=ct.split("_")[0],
                                tone=tone, language="en", title=out.title, body=out.body, status=status,
                                provider="mock", details={"hashtags": out.hashtags}, is_demo=True,
                                created_at=now - timedelta(days=rng.randint(1, 10))))

    # ---------------------------------------------------------------- isolation workspace
    other = Workspace(name="Isolation Test Realty", slug="isolation-test", is_demo=True, settings={})
    db.add(other)
    db.flush()
    db.add(User(workspace_id=other.id, email="admin@isolation.demo", full_name="Isolation Admin", role="admin",
                password_hash=pw))
    db.add(Lead(workspace_id=other.id, name="Hidden Customer", email="hidden@example.com", phone="+971505550000",
                source="website", status="new", is_demo=True))
    install_workflows(db, other.id)
    db.commit()
    print(f"Seeded demo workspace: {len(props)} properties, {len(leads)} leads, {len(users)} users.")
    print(f"Login: layla.haddad@estateflow.demo / {DEMO_PASSWORD}")
    return ws


def _act(db, ws, lead_id, type_, title, when, actor):
    db.add(Activity(workspace_id=ws, lead_id=lead_id, type=type_, title=title, actor_type=actor, created_at=when,
                    is_demo=True, details={}))


if __name__ == "__main__":
    s = SessionLocal()
    try:
        seed(s, reset="--reset" in sys.argv)
    finally:
        s.close()
