import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from app.api.routes import appointments, assistant, auth, leads, marketing, misc, properties, whatsapp, workflows
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import SessionLocal
from app.models import Workflow, WorkflowExecution, utcnow
from app.services import automation
from app.services.appointments import GST

settings = get_settings()
configure_logging(settings.log_level)
log = get_logger("estateflow")
_stop = threading.Event()


def _scheduler_loop() -> None:
    """Fires the Daily Sales Report once per GST day after the configured hour."""
    while not _stop.wait(60):
        db = SessionLocal()
        try:
            now_gst = utcnow().astimezone(GST)
            if now_gst.hour < settings.daily_report_hour_gst:
                continue
            day_start = now_gst.replace(hour=0, minute=0, second=0, microsecond=0)
            for wf in db.scalars(select(Workflow).where(Workflow.key == "daily_report", Workflow.enabled.is_(True))):
                ran = db.scalars(select(WorkflowExecution.id).where(
                    WorkflowExecution.workflow_id == wf.id, WorkflowExecution.triggered_by == "schedule",
                    WorkflowExecution.created_at >= day_start)).first()
                if not ran:
                    automation.create_execution(db, wf, None, None, {"scheduled_for": now_gst.date().isoformat()},
                                                triggered_by="schedule")
                    log.info("Scheduled daily report for workspace %s", wf.workspace_id)
            db.commit()
        except Exception:
            db.rollback()
            log.exception("Scheduler tick failed")
        finally:
            db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.jwt_secret.startswith("change-me") and settings.environment == "production":
        raise RuntimeError("JWT_SECRET must be set in production")
    t = None
    if settings.scheduler_enabled:
        t = threading.Thread(target=_scheduler_loop, name="scheduler", daemon=True)
        t.start()
    log.info("EstateFlow API started", extra={"ctx": {"ai_provider": settings.ai_provider, "env": settings.environment}})
    yield
    _stop.set()


app = FastAPI(
    title="EstateFlow AI API",
    version="1.0.0",
    description="AI real estate sales & automation platform. Interactive docs at /docs.",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("Unhandled error", extra={"ctx": {"rid": rid, "path": request.url.path}})
        response = JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500)
    ms = int((time.perf_counter() - t0) * 1000)
    response.headers["x-request-id"] = rid
    response.headers["x-content-type-options"] = "nosniff"
    response.headers["x-frame-options"] = "DENY"
    response.headers["referrer-policy"] = "strict-origin-when-cross-origin"
    response.headers["permissions-policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path not in ("/health",):
        log.info("%s %s %s", request.method, request.url.path, response.status_code,
                 extra={"ctx": {"rid": rid, "ms": ms}})
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": "Validation failed", "errors": errors}, status_code=422)


@app.get("/health", tags=["system"])
def health():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}
    except Exception:
        return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
    finally:
        db.close()


API = "/api/v1"
for r in (auth, properties, leads, assistant, whatsapp, workflows, marketing, appointments, misc):
    app.include_router(r.router, prefix=API)
