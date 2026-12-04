"""Assistant, WhatsApp, workflows, n8n bridge, marketing, appointments, analytics, integrations."""
import json
from datetime import datetime, timedelta

import pytest

from app.core.config import get_settings
from app.core.security import hmac_sha256_hex
from app.services.appointments import GST
from app.services.assistant import mock_extract


@pytest.mark.parametrize("text,expected", [
    ("I need a 2-bedroom apartment in Dubai Marina with a budget of AED 2 million.",
     dict(location="Dubai Marina", bedrooms=2, property_type="apartment", budget_max=2_000_000)),
    ("studio in JVC to rent, max 60k per year", dict(location="Jumeirah Village Circle", bedrooms=0, listing_type="rent",
                                                     budget_max=60_000)),
    ("3 bed villa dubai hills budget 5.5M", dict(location="Dubai Hills Estate", bedrooms=3, property_type="villa",
                                                 budget_max=5_500_000)),
    ("looking for something between 1.2m and 1.6m in downtown", dict(location="Downtown Dubai", budget_min=1_200_000,
                                                                     budget_max=1_600_000)),
    ("AED 1,750,000 two bedroom flat in the marina", dict(bedrooms=2, budget_max=1_750_000, property_type="apartment")),
])
def test_mock_extraction(text, expected):
    e = mock_extract(text)
    for k, v in expected.items():
        assert getattr(e, k) == v, (k, getattr(e, k))


def test_assistant_end_to_end(agent, admin):
    r = agent.post("/api/v1/assistant/chat", json={
        "message": "I need a 2-bedroom apartment in Dubai Marina with a budget of AED 2 million."}).json()
    assert r["intent"] == "property_search"
    assert r["requirements"]["budget_max"] == 2_000_000 and r["requirements"]["location"] == "Dubai Marina"
    recs = r["recommendations"]
    assert 1 <= len(recs) <= 3
    # every recommendation is a real, available DB listing satisfying the hard filters
    for rec in recs:
        p = agent.get(f"/api/v1/properties/{rec['id']}").json()
        assert p["reference"] == rec["reference"] and p["status"] == "available"
        assert p["location"] == "Dubai Marina" and p["bedrooms"] == 2 and p["price_aed"] <= 2_000_000
        assert p["listing_type"] == "sale"
        assert rec["reference"] in r["reply"]
        assert rec["reasons"]
    assert r["lead"] is None
    assert any(a["tool"] == "search_properties" for a in r["actions"])

    cid = r["conversation_id"]
    r2 = agent.post("/api/v1/assistant/chat", json={
        "conversation_id": cid, "message": "Great. My name is Sarah Thompson, my number is +971 50 555 1234"}).json()
    lead = r2["lead"]
    assert lead and lead["created"] and lead["status"] == "qualified" and lead["score"] >= 60

    # new-lead + whatsapp follow-up workflows ran (local engine) and are visible
    ex = admin.get("/api/v1/workflow-executions?limit=20").json()
    keys = {e["workflow_key"] for e in ex if not e["is_demo"]}
    assert "new_lead" in keys
    new_lead_ex = next(e for e in ex if e["workflow_key"] == "new_lead" and not e["is_demo"])
    full = admin.get(f"/api/v1/workflow-executions/{new_lead_ex['id']}").json()
    assert full["status"] == "succeeded" and full["engine_used"] == "local_simulation"
    assert [s["status"] for s in full["steps"]][:3] == ["success", "success", "success"]
    assert full["steps"][3]["status"] == "simulated"  # SMTP not configured → never reported as sent

    r3 = agent.post("/api/v1/assistant/chat", json={"conversation_id": cid, "message": "I'd like to view the first one"}).json()
    assert r3["appointment"] and r3["appointment"]["property"] == recs[0]["reference"]
    crm = agent.get(f"/api/v1/leads/{lead['id']}").json()
    assert crm["lead"]["status"] == "viewing_scheduled"
    assert crm["appointments"][0]["status"] == "confirmed"  # appointment workflow confirmed it


def test_assistant_asks_follow_up_and_rag(agent):
    r = agent.post("/api/v1/assistant/chat", json={"message": "Hi, I want to buy a villa"}).json()
    assert not r["recommendations"]
    assert "location" in r["missing_fields"] and "budget" in r["missing_fields"]
    assert "budget" in r["reply"].lower()
    q = agent.post("/api/v1/assistant/chat", json={"message": "What are the transfer fees when buying?"}).json()
    assert q["intent"] == "general_question"
    assert q["knowledge_sources"] and "4%" in q["reply"]


def test_assistant_no_invented_inventory(agent):
    r = agent.post("/api/v1/assistant/chat", json={
        "message": "5 bedroom penthouse in Al Barsha under 500k"}).json()
    for rec in r["recommendations"]:
        assert not rec["exact"] or rec["price_aed"] <= 500_000
    if not r["recommendations"]:
        assert "no available properties" in r["reply"].lower()


def test_whatsapp_simulation_pipeline(agent):
    r = agent.post("/api/v1/whatsapp/simulate/inbound", json={
        "from_number": "+971505559876", "name": "Ali Test",
        "text": "Hello, looking for 1 bed apartment to rent in Dubai Marina, budget 120k"}).json()
    msgs = r["messages"]
    assert msgs[0]["direction"] == "inbound"
    outbound = [m for m in msgs if m["direction"] == "outbound"]
    assert outbound and all(m["status"] == "simulated" for m in outbound)  # never "delivered"
    assert r["lead"] and r["mode"] == "simulation"
    assert r["lead"]["status"] in ("qualified", "new")
    # human handoff
    r2 = agent.post("/api/v1/whatsapp/simulate/inbound", json={
        "from_number": "+971505559876", "text": "Can I speak to a real agent please"}).json()
    assert r2["handled_by"] == "human"
    n_before = len(r2["messages"])
    r3 = agent.post("/api/v1/whatsapp/simulate/inbound", json={"from_number": "+971505559876", "text": "hello?"}).json()
    assert len(r3["messages"]) == n_before + 1  # AI paused: no auto reply
    sent = agent.post(f"/api/v1/whatsapp/conversations/{r3['id']}/messages", json={"body": "Hi Ali, Priya here."}).json()
    assert sent["status"] == "simulated"


def test_whatsapp_webhook_security(app, admin, monkeypatch):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_verify_token", "verify-me")
    monkeypatch.setattr(s, "whatsapp_app_secret", "app-secret")
    ok = c.get("/api/v1/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me",
                                                    "hub.challenge": "12345"})
    assert ok.status_code == 200 and ok.text == "12345"
    assert c.get("/api/v1/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "bad",
                                                      "hub.challenge": "1"}).status_code == 403
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": "971505554321", "profile": {"name": "Webhook User"}}],
        "messages": [{"from": "971505554321", "id": "wamid.TEST1", "type": "text",
                      "text": {"body": "2 bed apartment in Downtown budget 3M"}}]}}]}]}
    raw = json.dumps(payload).encode()
    assert c.post("/api/v1/webhooks/whatsapp", content=raw, headers={"x-hub-signature-256": "sha256=bad"}).status_code == 401
    sig = "sha256=" + hmac_sha256_hex("app-secret", raw)
    r = c.post("/api/v1/webhooks/whatsapp", content=raw, headers={"x-hub-signature-256": sig, "content-type": "application/json"})
    assert r.status_code == 200 and r.json()["messages"] == 1
    # Meta retries: same wamid is ignored
    r = c.post("/api/v1/webhooks/whatsapp", content=raw, headers={"x-hub-signature-256": sig, "content-type": "application/json"})
    assert r.json()["ignored"] == 1
    convs = admin.get("/api/v1/whatsapp/conversations?mode=live").json()["items"]
    conv = next(x for x in convs if x["external_id"] == "971505554321")
    assert conv["mode"] == "live"
    # live mode but no access token → outbound recorded as simulated, not delivered
    assert conv["last_message"]["status"] == "simulated"


def test_workflows_manual_run_failure_and_retry(admin, manager, agent):
    wfs = admin.get("/api/v1/workflows").json()
    assert wfs["engine"]["default_engine"] == "local_simulation"
    assert len(wfs["items"]) == 6
    report = next(w for w in wfs["items"] if w["key"] == "daily_report")
    r = agent.post(f"/api/v1/workflows/{report['id']}/run", json={}).json()
    ex = admin.get(f"/api/v1/workflow-executions/{r['execution_id']}").json()
    assert ex["status"] == "succeeded" and "summary" in ex["output"]

    new_lead = next(w for w in wfs["items"] if w["key"] == "new_lead")
    assert agent.post(f"/api/v1/workflows/{new_lead['id']}/run", json={}).status_code == 422  # needs a lead
    # force n8n engine without configuration → honest failure, then retry after switching back
    assert agent.patch(f"/api/v1/workflows/{new_lead['id']}", json={"engine": "n8n"}).status_code == 403
    manager.patch(f"/api/v1/workflows/{new_lead['id']}", json={"engine": "n8n"})
    lead_id = admin.get("/api/v1/leads").json()["items"][0]["id"]
    r = agent.post(f"/api/v1/workflows/{new_lead['id']}/run", json={"entity_id": lead_id}).json()
    failed = admin.get(f"/api/v1/workflow-executions/{r['execution_id']}").json()
    assert failed["status"] == "failed" and "N8N_WEBHOOK_BASE_URL" in failed["error"]
    manager.patch(f"/api/v1/workflows/{new_lead['id']}", json={"engine": "auto"})
    retry = agent.post(f"/api/v1/workflow-executions/{failed['id']}/retry").json()
    again = admin.get(f"/api/v1/workflow-executions/{retry['execution_id']}").json()
    assert again["status"] == "succeeded" and again["attempt"] == 2 and again["retry_of_id"] == failed["id"]
    # disable stops event triggering
    manager.patch(f"/api/v1/workflows/{new_lead['id']}", json={"enabled": False})
    n = len(admin.get(f"/api/v1/workflow-executions?workflow_id={new_lead['id']}").json())
    agent.post("/api/v1/leads", json={"name": "No Automation", "source": "website"})
    assert len(admin.get(f"/api/v1/workflow-executions?workflow_id={new_lead['id']}").json()) == n
    manager.patch(f"/api/v1/workflows/{new_lead['id']}", json={"enabled": True})


def test_whatsapp_followup_respects_consent(admin, agent):
    lead = agent.post("/api/v1/leads", json={"name": "No Consent", "phone": "+971505553333", "email": "nc@example.com",
                                             "budget_max": 1_900_000, "preferred_location": "Dubai Marina",
                                             "bedrooms": 2, "property_type": "apartment", "listing_type": "sale",
                                             "source": "referral", "whatsapp_opt_in": False}).json()
    assert lead["status"] == "qualified"
    ex = [e for e in admin.get("/api/v1/workflow-executions").json() if e["workflow_key"] == "whatsapp_followup"
          and e["entity_id"] == lead["id"]]
    full = admin.get(f"/api/v1/workflow-executions/{ex[0]['id']}").json()
    statuses = {s["name"]: s["status"] for s in full["steps"]}
    assert statuses["Check consent & messaging permissions"] == "halted"
    assert statuses["Send via WhatsApp Cloud API"] == "skipped"


def test_n8n_bridge(app, admin, manager, monkeypatch):
    from fastapi.testclient import TestClient
    s = get_settings()
    monkeypatch.setattr(s, "n8n_shared_secret", "n8n-secret")
    c = TestClient(app)
    body = json.dumps({"execution_id": 1}).encode()
    assert c.post("/api/v1/automation/n8n/actions/analyze_lead", content=body,
                  headers={"x-estateflow-signature": "sha256=wrong"}).status_code == 401
    # simulate a dispatched execution and have "n8n" drive its steps
    from app.db.session import SessionLocal
    from app.models import Workflow, WorkflowExecution
    db = SessionLocal()
    wf = db.query(Workflow).filter_by(key="new_lead").first()
    lead_id = admin.get("/api/v1/leads").json()["items"][0]["id"]
    ex = WorkflowExecution(workspace_id=wf.workspace_id, workflow_id=wf.id, status="dispatched", engine_used="n8n",
                           trigger_event="lead.created", entity_type="lead", entity_id=lead_id, input={}, output={}, steps=[])
    db.add(ex)
    db.commit()
    for step in wf.steps:
        raw = json.dumps({"execution_id": ex.id}).encode()
        r = c.post(f"/api/v1/automation/n8n/actions/{step['action']}", content=raw,
                   headers={"x-estateflow-signature": "sha256=" + hmac_sha256_hex("n8n-secret", raw)})
        assert r.status_code == 200, r.text
    raw = json.dumps({"status": "succeeded"}).encode()
    r = c.post(f"/api/v1/automation/n8n/executions/{ex.id}/complete", content=raw,
               headers={"x-estateflow-signature": "sha256=" + hmac_sha256_hex("n8n-secret", raw)})
    assert r.json()["status"] == "succeeded"
    done = admin.get(f"/api/v1/workflow-executions/{ex.id}").json()
    assert len(done["steps"]) == 4 and all(s["engine"] == "n8n" for s in done["steps"])
    db.close()


def test_marketing_generation_and_approval(agent, manager):
    pid = agent.get("/api/v1/properties?location=Dubai%20Marina").json()["items"][0]["id"]
    en = agent.post("/api/v1/marketing/generate", json={"property_id": pid, "content_type": "instagram_caption",
                                                        "tone": "luxury", "language": "en"}).json()
    assert en["status"] == "draft" and en["details"]["hashtags"]
    ar = agent.post("/api/v1/marketing/generate", json={"property_id": pid, "content_type": "property_description",
                                                        "tone": "professional", "language": "ar"}).json()
    assert any("؀" <= ch <= "ۿ" for ch in ar["body"])
    seo = agent.post("/api/v1/marketing/generate", json={"property_id": pid, "content_type": "seo_metadata"}).json()
    assert len(seo["details"]["seo_title"]) <= 60 and len(seo["details"]["meta_description"]) <= 160
    assert agent.post(f"/api/v1/marketing/content/{en['id']}/review", json={"decision": "approved"}).status_code == 403
    ok = manager.post(f"/api/v1/marketing/content/{en['id']}/review", json={"decision": "approved"}).json()
    assert ok["status"] == "approved"
    assert agent.patch(f"/api/v1/marketing/content/{en['id']}", json={"body": "edit"}).status_code == 409


def test_appointments(agent):
    leads = agent.get("/api/v1/leads?status=qualified").json()["items"]
    pid = agent.get("/api/v1/properties").json()["items"][0]["id"]
    day = (datetime.now(GST) + timedelta(days=20)).replace(hour=11, minute=0, second=0, microsecond=0)
    body = {"lead_id": leads[0]["id"], "property_id": pid, "starts_at": day.isoformat(), "duration_minutes": 60}
    a = agent.post("/api/v1/appointments", json=body)
    assert a.status_code == 201, a.text
    appt = a.json()
    clash = agent.post("/api/v1/appointments", json={**body, "agent_id": appt["agent_id"]})
    assert clash.status_code == 409 and "next free slot" in clash.json()["detail"]
    late = agent.post("/api/v1/appointments", json={**body, "starts_at": day.replace(hour=22).isoformat()})
    assert late.status_code == 422
    moved = agent.patch(f"/api/v1/appointments/{appt['id']}", json={"starts_at": day.replace(hour=15).isoformat()}).json()
    assert datetime.fromisoformat(moved["starts_at"]).astimezone(GST).hour == 15
    cancelled = agent.patch(f"/api/v1/appointments/{appt['id']}", json={"status": "cancelled"}).json()
    assert cancelled["status"] == "cancelled"
    assert agent.get("/api/v1/appointments/next-slot").json()["label"]


def test_analytics_and_scope(admin):
    all_ = admin.get("/api/v1/analytics?scope=all").json()
    rec = admin.get("/api/v1/analytics?scope=recorded").json()
    assert all_["summary"]["leads"] > rec["summary"]["leads"] > 0
    assert rec["workflows"]["succeeded"] >= 1
    assert all_["workflows"]["succeeded"] > rec["workflows"]["succeeded"]
    csv_text = admin.get("/api/v1/analytics/export.csv?scope=recorded").text
    assert csv_text.startswith("section,dimension,metric,value")
    assert admin.get("/api/v1/analytics?start=2026-05-01&end=2026-04-01").status_code == 422


def test_integrations_never_expose_secrets(admin, manager, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "openai_api_key", "sk-test-SUPERSECRET-VALUE-123")
    body = admin.get("/api/v1/integrations").text
    assert "SUPERSECRET" not in body
    data = json.loads(body)
    oa = next(i for i in data if i["provider"] == "openai")
    assert oa["configured"] is True and oa["credentials"]["OPENAI_API_KEY"] is True
    wa = next(i for i in data if i["provider"] == "whatsapp")
    assert wa["configured"] is False and wa["mode"] == "simulation"
    r = manager.post("/api/v1/integrations/whatsapp/test").json()
    assert r["ok"] is False and "Missing environment variables" in r["detail"]
    pg = manager.post("/api/v1/integrations/postgres/test").json()
    assert pg["ok"] is True


def test_email_extraction_ignores_sentence_punctuation():
    from app.services.assistant import mock_extract
    e = mock_extract("I'm Karim Haddad, karim@example.com. Ready to buy.")
    assert e.email == "karim@example.com"
