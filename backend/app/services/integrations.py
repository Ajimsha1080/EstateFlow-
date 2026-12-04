"""Integration registry + real connection tests. Credentials are read from environment variables only and are
never returned to the client: responses expose booleans ("credential present") and env var names."""
from __future__ import annotations

import smtplib
import time
from collections.abc import Callable

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import Integration, utcnow

TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def _get(url: str, headers: dict | None = None) -> httpx.Response:
    with httpx.Client(timeout=TIMEOUT) as c:
        return c.get(url, headers=headers or {})


def _ok(r: httpx.Response, what: str) -> str:
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {})
            msg = msg.get("message") if isinstance(msg, dict) else str(msg)
        except Exception:
            msg = r.text[:150]
        raise RuntimeError(f"{what} responded HTTP {r.status_code}: {msg}")
    return f"{what} responded HTTP {r.status_code}"


def t_gemini(s: Settings) -> str:
    return _ok(_get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                    {"x-goog-api-key": s.gemini_api_key}), "Gemini API")


def t_openai(s: Settings) -> str:
    return _ok(_get("https://api.openai.com/v1/models", {"authorization": f"Bearer {s.openai_api_key}"}), "OpenAI API")


def t_whatsapp(s: Settings) -> str:
    r = _get(f"https://graph.facebook.com/{s.whatsapp_api_version}/{s.whatsapp_phone_number_id}"
             "?fields=display_phone_number,verified_name,quality_rating",
             {"authorization": f"Bearer {s.whatsapp_access_token}"})
    _ok(r, "Meta Graph API")
    d = r.json()
    return f"Phone number {d.get('display_phone_number')} ({d.get('verified_name')}), quality {d.get('quality_rating', 'n/a')}"


def t_n8n(s: Settings) -> str:
    base = (s.n8n_base_url or "").rstrip("/")
    r = _get(f"{base}/healthz")
    _ok(r, "n8n /healthz")
    if s.n8n_api_key:
        r2 = _get(f"{base}/api/v1/workflows?limit=1", {"X-N8N-API-KEY": s.n8n_api_key})
        _ok(r2, "n8n REST API")
        return "n8n healthy; API key accepted"
    return "n8n healthy (no API key set — workflow listing unavailable)"


def t_smtp(s: Settings) -> str:
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
        smtp.ehlo()
        if s.smtp_use_tls:
            smtp.starttls()
            smtp.ehlo()
        if s.smtp_username and s.smtp_password:
            smtp.login(s.smtp_username, s.smtp_password)
    return f"SMTP handshake{' and login' if s.smtp_username else ''} succeeded with {s.smtp_host}:{s.smtp_port}"


def t_sheets(s: Settings) -> str:
    r = _get(f"https://sheets.googleapis.com/v4/spreadsheets/{s.google_sheets_spreadsheet_id}"
             f"?fields=properties.title&key={s.google_sheets_api_key}")
    _ok(r, "Google Sheets API")
    return f"Spreadsheet '{r.json().get('properties', {}).get('title')}' reachable"


def t_hubspot(s: Settings) -> str:
    return _ok(_get("https://api.hubapi.com/crm/v3/objects/contacts?limit=1",
                    {"authorization": f"Bearer {s.hubspot_access_token}"}), "HubSpot CRM API")


PROVIDERS: dict[str, dict] = {
    "gemini": {"name": "Google Gemini", "category": "AI", "env": ["GEMINI_API_KEY"], "optional_env": ["GEMINI_MODEL"],
               "description": "LLM for the assistant, lead summaries and marketing copy; embeddings for semantic search.",
               "test": t_gemini},
    "openai": {"name": "OpenAI", "category": "AI", "env": ["OPENAI_API_KEY"], "optional_env": ["OPENAI_MODEL"],
               "description": "Alternative LLM + embeddings provider behind the same abstraction.", "test": t_openai},
    "whatsapp": {"name": "WhatsApp Business Cloud API", "category": "Messaging",
                 "env": ["WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET"],
                 "optional_env": ["WHATSAPP_BUSINESS_ACCOUNT_ID", "WHATSAPP_FOLLOWUP_TEMPLATE"],
                 "description": "Official Meta Cloud API: inbound webhook, AI replies, templates, delivery receipts.",
                 "test": t_whatsapp},
    "n8n": {"name": "n8n", "category": "Automation", "env": ["N8N_BASE_URL", "N8N_WEBHOOK_BASE_URL", "N8N_SHARED_SECRET"],
            "optional_env": ["N8N_API_KEY"],
            "description": "Workflow execution engine. Without it, workflows run on the labelled local simulation runner.",
            "test": t_n8n},
    "postgres": {"name": "PostgreSQL", "category": "Data", "env": ["DATABASE_URL"], "optional_env": [],
                 "description": "Primary database.", "test": None},
    "smtp": {"name": "SMTP Email", "category": "Messaging", "env": ["SMTP_HOST", "SMTP_FROM"],
             "optional_env": ["SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_PORT"],
             "description": "Agent notifications, confirmations and daily reports by email.", "test": t_smtp},
    "google_sheets": {"name": "Google Sheets", "category": "Data", "env": ["GOOGLE_SHEETS_API_KEY", "GOOGLE_SHEETS_SPREADSHEET_ID"],
                      "optional_env": [], "description": "Read access check for a reporting spreadsheet (connection test only).",
                      "test": t_sheets},
    "hubspot": {"name": "HubSpot CRM", "category": "CRM", "env": ["HUBSPOT_ACCESS_TOKEN"], "optional_env": [],
                "description": "Private-app token check for future contact sync (connection test only).", "test": t_hubspot},
}


def _present(s: Settings, env: str) -> bool:
    return bool(getattr(s, env.lower(), None))


def credential_status(provider: str) -> dict[str, bool]:
    s = get_settings()
    meta = PROVIDERS[provider]
    return {e: _present(s, e) for e in meta["env"] + meta["optional_env"]}


def is_configured(provider: str) -> bool:
    s = get_settings()
    return all(_present(s, e) for e in PROVIDERS[provider]["env"])


def get_row(db: Session, workspace_id: int, provider: str) -> Integration:
    row = db.scalars(select(Integration).where(Integration.workspace_id == workspace_id,
                                               Integration.provider == provider)).first()
    if not row:
        row = Integration(workspace_id=workspace_id, provider=provider, config={}, status="not_configured")
        db.add(row)
        db.flush()
    return row


def describe(db: Session, workspace_id: int, provider: str) -> dict:
    meta = PROVIDERS[provider]
    row = get_row(db, workspace_id, provider)
    configured = is_configured(provider)
    status = row.status
    if not configured:
        status = "not_configured"
    elif status == "not_configured":
        status = "configured"
    extra = {}
    s = get_settings()
    if provider in ("gemini", "openai"):
        extra["active_provider"] = s.ai_provider == provider and configured
        extra["model"] = s.gemini_model if provider == "gemini" else s.openai_model
    if provider == "whatsapp":
        extra["mode"] = "live" if configured else "simulation"
        extra["webhook_path"] = "/api/v1/webhooks/whatsapp"
        extra["api_version"] = s.whatsapp_api_version
    if provider == "n8n":
        extra["engine"] = "n8n" if s.n8n_webhook_base_url else "local_simulation"
    if provider == "postgres":
        extra["dialect"] = s.database_url.split(":")[0].split("+")[0]
    return {
        "provider": provider, "name": meta["name"], "category": meta["category"], "description": meta["description"],
        "configured": configured, "status": status, "credentials": credential_status(provider),
        "last_tested_at": row.last_tested_at, "last_success_at": row.last_success_at, "last_error": row.last_error,
        "enabled": row.enabled, **extra,
    }


def test_connection(db: Session, workspace_id: int, provider: str) -> dict:
    row = get_row(db, workspace_id, provider)
    row.last_tested_at = utcnow()
    t0 = time.perf_counter()
    if provider == "postgres":
        fn: Callable | None = lambda s: (db.execute(text("SELECT 1")), f"Database query OK ({s.database_url.split(':')[0]})")[1]
    else:
        fn = PROVIDERS[provider]["test"]
    if not is_configured(provider):
        row.status = "not_configured"
        missing = [e for e, ok in credential_status(provider).items() if not ok and e in PROVIDERS[provider]["env"]]
        row.last_error = f"Missing environment variables: {', '.join(missing)}"
        return {"ok": False, "status": row.status, "detail": row.last_error, "latency_ms": 0}
    try:
        detail = fn(get_settings())
        row.status, row.last_success_at, row.last_error = "connected", utcnow(), None
        ok = True
    except Exception as exc:
        from app.core.logging import redact
        row.status, row.last_error = "error", redact(str(exc))[:500] or type(exc).__name__
        detail, ok = row.last_error, False
    return {"ok": ok, "status": row.status, "detail": detail, "latency_ms": int((time.perf_counter() - t0) * 1000)}
