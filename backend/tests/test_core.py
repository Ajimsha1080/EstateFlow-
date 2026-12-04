"""Auth, RBAC, tenant isolation, properties, leads, dashboard."""
import io

from app.core.logging import redact


def test_health(app):
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/health").json()["database"] == "ok"


def test_login_and_me(app, admin):
    me = admin.get("/api/v1/auth/me").json()
    assert me["user"]["role"] == "admin"
    assert me["workspace"]["is_demo"] is True
    assert me["ai"]["provider"] == "mock"


def test_bad_login_and_rate_limit(app):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    codes = [c.post("/api/v1/auth/login", json={"email": "layla.haddad@estateflow.demo", "password": "nope"}).status_code
             for _ in range(12)]
    assert codes[0] == 401
    assert 429 in codes


def test_demo_auto_login_opens_only_the_demo_workspace(app, monkeypatch):
    from fastapi.testclient import TestClient
    from app.core.config import get_settings
    c = TestClient(app)
    r = c.post("/api/v1/auth/demo")
    assert r.status_code == 200
    me = c.get("/api/v1/auth/me").json()  # cookie session set by the endpoint
    assert me["workspace"]["slug"] == "demo" and me["user"]["role"] == "admin"

    for env, flag in (("production", "true"), ("development", "false")):
        monkeypatch.setenv("ENVIRONMENT", env)
        monkeypatch.setenv("DEMO_AUTO_LOGIN", flag)
        monkeypatch.setenv("JWT_SECRET", "x" * 40)
        get_settings.cache_clear()
        assert TestClient(app).post("/api/v1/auth/demo").status_code == 403
    monkeypatch.undo()
    get_settings.cache_clear()


def test_unauthenticated_rejected(app):
    from fastapi.testclient import TestClient
    assert TestClient(app).get("/api/v1/leads").status_code == 401


def test_cookie_session(app):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    r = c.post("/api/v1/auth/login", json={"email": "priya.nair@estateflow.demo", "password": "EstateFlow2026!"})
    assert "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/api/v1/auth/me").status_code == 200


def test_tenant_isolation(admin, outsider):
    demo_lead = admin.get("/api/v1/leads").json()["items"][0]
    assert outsider.get(f"/api/v1/leads/{demo_lead['id']}").status_code == 404
    assert outsider.patch(f"/api/v1/leads/{demo_lead['id']}", json={"name": "Hacked"}).status_code == 404
    names = [l["name"] for l in outsider.get("/api/v1/leads").json()["items"]]
    assert names == ["Hidden Customer"]
    assert "Hidden Customer" not in [l["name"] for l in admin.get("/api/v1/leads?page_size=200").json()["items"]]
    prop = admin.get("/api/v1/properties").json()["items"][0]
    assert outsider.get(f"/api/v1/properties/{prop['id']}").status_code == 404


def test_rbac(viewer, agent):
    assert viewer.get("/api/v1/properties").status_code == 200
    body = {"title": "Viewer listing", "location": "Dubai Marina", "property_type": "apartment", "bedrooms": 1,
            "bathrooms": 1, "price_aed": 900000, "size_sqft": 700}
    assert viewer.post("/api/v1/properties", json=body).status_code == 403
    pid = agent.get("/api/v1/properties").json()["items"][0]["id"]
    assert agent.delete(f"/api/v1/properties/{pid}").status_code == 403
    assert agent.get("/api/v1/audit-logs").status_code == 403


def test_property_crud_and_search(agent, manager):
    body = {"title": "Test 3 BR Townhouse", "location": "Arabian Ranches", "community": "Oasis Townhouses",
            "property_type": "townhouse", "bedrooms": 3, "bathrooms": 4, "price_aed": 3_100_000, "size_sqft": 2400,
            "amenities": ["Private garden", "Covered parking"], "listing_type": "sale"}
    r = agent.post("/api/v1/properties", json=body)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["reference"].startswith("EF-AR-")
    # property.created triggered the marketing workflow (local engine) → drafts exist
    drafts = agent.get(f"/api/v1/marketing/content?property_id={p['id']}").json()
    assert {d["content_type"] for d in drafts} >= {"property_description", "instagram_caption", "video_script"}
    assert all(d["status"] == "draft" for d in drafts)

    r = agent.patch(f"/api/v1/properties/{p['id']}", json={"price_aed": 2_950_000})
    assert r.json()["price_aed"] == 2_950_000
    res = agent.get("/api/v1/properties?location=Arabian%20Ranches&bedrooms=3&max_price=3000000&sort=price_asc").json()
    assert any(x["id"] == p["id"] for x in res["items"])
    assert all(x["price_aed"] <= 3_000_000 and x["bedrooms"] == 3 for x in res["items"])
    assert agent.get(f"/api/v1/properties/{p['id']}/similar").status_code == 200
    d = agent.post(f"/api/v1/properties/{p['id']}/ai-description", json={"tone": "luxury"}).json()
    assert "2,400" in d["description"] and "EF-AR-" in d["description"]
    assert manager.delete(f"/api/v1/properties/{p['id']}").status_code == 204
    assert agent.get(f"/api/v1/properties/{p['id']}").status_code == 404


def test_property_validation(agent):
    r = agent.post("/api/v1/properties", json={"title": "x", "location": "Dubai", "property_type": "castle",
                                               "bedrooms": -1, "bathrooms": 1, "price_aed": 0, "size_sqft": 1})
    assert r.status_code == 422
    fields = {e["field"] for e in r.json()["errors"]}
    assert {"title", "property_type", "bedrooms", "price_aed"} <= fields


def test_lead_crud_duplicates_csv(agent, manager):
    body = {"name": "Test Buyer", "email": "test.buyer@example.com", "phone": "+971 50 555 7788",
            "budget_max": 2_000_000, "preferred_location": "Dubai Marina", "bedrooms": 2, "property_type": "apartment",
            "listing_type": "sale", "source": "referral", "whatsapp_opt_in": True}
    r = agent.post("/api/v1/leads", json=body)
    assert r.status_code == 201, r.text
    lead = r.json()
    assert lead["score"] >= 60 and lead["status"] == "qualified"  # auto-qualification
    assert any("matching listing" in x["reason"] for x in lead["score_reasons"])
    # duplicate by phone in different format
    dup = agent.post("/api/v1/leads", json={**body, "email": None, "phone": "0505557788"})
    assert dup.status_code == 409
    assert dup.json()["detail"]["duplicates"][0]["id"] == lead["id"]
    # timeline shows automation activity (new lead workflow ran on local engine)
    detail = agent.get(f"/api/v1/leads/{lead['id']}").json()
    types = {a["type"] for a in detail["activities"]}
    assert {"lead_created", "lead_scored", "agent_notified"} <= types
    # status change + note
    agent.patch(f"/api/v1/leads/{lead['id']}", json={"status": "negotiation"})
    agent.post(f"/api/v1/leads/{lead['id']}/activities", json={"text": "Discussed offer", "type": "call"})
    detail = agent.get(f"/api/v1/leads/{lead['id']}").json()
    assert detail["lead"]["status"] == "negotiation"
    # AI summary
    s = agent.post(f"/api/v1/leads/{lead['id']}/summary").json()
    assert "Test Buyer" in s["summary"]
    # pipeline + export
    cols = agent.get("/api/v1/leads/pipeline").json()
    assert [c["status"] for c in cols][0] == "new" and len(cols) == 7
    csv_text = agent.get("/api/v1/leads/export.csv").text
    assert "test.buyer@example.com" in csv_text
    # import: 1 good, 1 duplicate, 1 invalid
    csv_in = ("name,email,phone,budget_max,preferred_location\n"
              "Imported Person,imported@example.com,+971505551212,1500000,JVC\n"
              "Dup Person,test.buyer@example.com,,,\n"
              "Bad Person,not-an-email,,,\n")
    res = agent.post("/api/v1/leads/import", files={"file": ("leads.csv", io.BytesIO(csv_in.encode()), "text/csv")}).json()
    assert res["created"] == 1 and len(res["duplicates_skipped"]) == 1 and len(res["errors"]) == 1
    assert agent.delete(f"/api/v1/leads/{lead['id']}").status_code == 403
    assert manager.delete(f"/api/v1/leads/{lead['id']}").status_code == 204


def test_dashboard_reflects_database(admin):
    before = admin.get("/api/v1/dashboard").json()["kpis"]["total_leads"]
    admin.post("/api/v1/leads", json={"name": "Dashboard Count", "source": "website"})
    after = admin.get("/api/v1/dashboard").json()
    assert after["kpis"]["total_leads"] == before + 1
    assert len(after["leads_over_time"]) == 30
    assert sum(s["count"] for s in after["lead_sources"]) == after["kpis"]["total_leads"]


def test_redaction():
    assert "sk-abc" not in redact("Authorization: Bearer sk-abcdefghijklmnop")
    assert "SECRETKEY123456" not in redact("https://x/y?key=SECRETKEY123456")


def test_n8n_dispatch_commits_state_before_calling_n8n(admin, monkeypatch):
    """n8n calls the step endpoints as soon as it gets the webhook, so 'dispatched' must already be committed."""
    import httpx
    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.models import WorkflowExecution
    monkeypatch.setenv("N8N_WEBHOOK_BASE_URL", "http://n8n.invalid/webhook")
    monkeypatch.setenv("N8N_SHARED_SECRET", "s" * 32)
    get_settings.cache_clear()
    seen = {}

    real_post = httpx.Client.post

    def fake_post(self, url, content=None, headers=None, **kw):
        if "n8n.invalid" not in str(url):
            return real_post(self, url, content=content, headers=headers, **kw)
        eid = __import__("json").loads(content)["execution_id"]
        with SessionLocal() as other:  # a separate connection, like n8n's callback request
            seen["status"] = other.get(WorkflowExecution, eid).status
        return httpx.Response(200, text="ok", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    try:
        wf = next(w for w in admin.get("/api/v1/workflows").json()["items"] if w["key"] == "daily_report")
        r = admin.post(f"/api/v1/workflows/{wf['id']}/run", json={"entity_id": None}).json()
        assert r["engine_used"] == "n8n"
        assert seen["status"] == "dispatched"
        ex = admin.get(f"/api/v1/workflow-executions/{r['execution_id']}").json()
        assert ex["status"] == "dispatched" and ex["steps"][0]["detail"].endswith("HTTP 200")
    finally:
        get_settings.cache_clear()
