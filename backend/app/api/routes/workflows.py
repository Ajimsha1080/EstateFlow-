import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import AgentUser, CurrentUser, ManagerUser, get_owned
from app.core.config import get_settings
from app.core.security import verify_shared_signature
from app.db.session import get_db
from app.models import Appointment, Lead, Property, User, Workflow, WorkflowExecution, utcnow
from app.schemas import N8nCompleteIn, N8nStepIn, WorkflowRunIn, WorkflowUpdate
from app.services import automation
from app.services.activity import audit

router = APIRouter(tags=["automation"])


def _wf(w: Workflow, db: Session) -> dict:
    stats = dict(db.execute(select(WorkflowExecution.status, func.count()).where(WorkflowExecution.workflow_id == w.id)
                            .group_by(WorkflowExecution.status)).all())
    s = get_settings()
    return {"id": w.id, "key": w.key, "name": w.name, "description": w.description, "trigger_type": w.trigger_type,
            "trigger_event": w.trigger_event, "enabled": w.enabled, "engine": w.engine,
            "resolved_engine": automation.resolve_engine(w), "n8n_webhook_path": w.n8n_webhook_path,
            "n8n_webhook_url": f"{s.n8n_webhook_base_url.rstrip('/')}/{w.n8n_webhook_path}" if s.n8n_webhook_base_url and w.n8n_webhook_path else None,
            "steps": w.steps, "last_run_at": w.last_run_at, "stats": stats,
            "entity_type": automation.TRIGGER_ENTITY.get(w.trigger_event)}


def _ex(e: WorkflowExecution, full: bool = False) -> dict:
    d = {"id": e.id, "workflow_id": e.workflow_id, "workflow": e.workflow.name, "workflow_key": e.workflow.key,
         "status": e.status, "engine_used": e.engine_used, "trigger_event": e.trigger_event, "triggered_by": e.triggered_by,
         "entity_type": e.entity_type, "entity_id": e.entity_id, "error": e.error, "attempt": e.attempt,
         "retry_of_id": e.retry_of_id, "created_at": e.created_at, "started_at": e.started_at,
         "finished_at": e.finished_at, "duration_ms": e.duration_ms, "is_demo": e.is_demo,
         "step_summary": [{"name": s.get("name"), "status": s.get("status")} for s in e.steps]}
    if full:
        d.update(steps=e.steps, input=e.input, output=e.output)
    return d


@router.get("/workflows")
def list_workflows(user: User = CurrentUser, db: Session = Depends(get_db)):
    rows = db.scalars(select(Workflow).where(Workflow.workspace_id == user.workspace_id).order_by(Workflow.id))
    s = get_settings()
    return {"engine": {"n8n_configured": automation.n8n_configured(), "n8n_base_url_set": bool(s.n8n_base_url),
                       "shared_secret_set": bool(s.n8n_shared_secret),
                       "default_engine": "n8n" if automation.n8n_configured() else "local_simulation"},
            "items": [_wf(w, db) for w in rows]}


@router.get("/workflows/templates")
def templates(user: User = CurrentUser):
    return [{"key": d["key"], "name": d["name"], "description": d["description"], "trigger_event": d["trigger_event"],
             "steps": d["steps"], "n8n_export": f"n8n/workflows/{d['key']}.json"} for d in automation.WORKFLOW_DEFINITIONS]


@router.patch("/workflows/{workflow_id}")
def update_workflow(workflow_id: int, body: WorkflowUpdate, user: User = ManagerUser, db: Session = Depends(get_db)):
    w = get_owned(db, Workflow, workflow_id, user, "Workflow")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(w, k, v)
    audit(db, user.workspace_id, "workflow.update", user_id=user.id, entity_type="workflow", entity_id=w.id, details=changes)
    db.commit()
    return _wf(w, db)


@router.post("/workflows/{workflow_id}/run")
def run_workflow(workflow_id: int, body: WorkflowRunIn, user: User = AgentUser, db: Session = Depends(get_db)):
    w = get_owned(db, Workflow, workflow_id, user, "Workflow")
    entity_type = automation.TRIGGER_ENTITY.get(w.trigger_event)
    model = {"lead": Lead, "appointment": Appointment, "property": Property}.get(entity_type or "")
    if model:
        if not body.entity_id:
            raise HTTPException(422, f"This workflow needs a {entity_type} to run against")
        get_owned(db, model, body.entity_id, user, entity_type.title())
    ex = automation.create_execution(db, w, entity_type, body.entity_id, {"manual": True, "by": user.full_name},
                                     triggered_by="manual")
    audit(db, user.workspace_id, "workflow.run", user_id=user.id, entity_type="workflow", entity_id=w.id)
    db.commit()
    return {"execution_id": ex.id, "engine_used": ex.engine_used}


@router.get("/workflow-executions")
def list_executions(user: User = CurrentUser, db: Session = Depends(get_db), workflow_id: int | None = None,
                    status: str | None = None, limit: int = Query(50, ge=1, le=200)):
    conds = [WorkflowExecution.workspace_id == user.workspace_id]
    if workflow_id:
        conds.append(WorkflowExecution.workflow_id == workflow_id)
    if status:
        conds.append(WorkflowExecution.status == status)
    rows = db.scalars(select(WorkflowExecution).where(*conds).order_by(WorkflowExecution.id.desc()).limit(limit))
    return [_ex(e) for e in rows]


@router.get("/workflow-executions/{execution_id}")
def get_execution(execution_id: int, user: User = CurrentUser, db: Session = Depends(get_db)):
    return _ex(get_owned(db, WorkflowExecution, execution_id, user, "Execution"), full=True)


@router.post("/workflow-executions/{execution_id}/retry")
def retry(execution_id: int, user: User = AgentUser, db: Session = Depends(get_db)):
    old = get_owned(db, WorkflowExecution, execution_id, user, "Execution")
    if old.status not in ("failed",):
        raise HTTPException(409, "Only failed executions can be retried")
    ex = automation.create_execution(db, old.workflow, old.entity_type, old.entity_id, old.input,
                                     triggered_by="retry", retry_of=old)
    audit(db, user.workspace_id, "workflow.retry", user_id=user.id, entity_type="workflow_execution", entity_id=old.id)
    db.commit()
    return {"execution_id": ex.id, "attempt": ex.attempt}


# ---------------------------------------------------------------- n8n → EstateFlow (HMAC-signed, no user session)

async def _verified_body(request: Request) -> dict:
    secret = get_settings().n8n_shared_secret
    if not secret:
        raise HTTPException(503, "N8N_SHARED_SECRET is not configured")
    raw = await request.body()
    if not verify_shared_signature(secret, raw, request.headers.get("x-estateflow-signature")):
        raise HTTPException(401, "Invalid signature")
    try:
        return json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON")


@router.post("/automation/n8n/actions/{action}")
async def n8n_action(action: str, request: Request, db: Session = Depends(get_db)):
    body = N8nStepIn.model_validate(await _verified_body(request))
    ex = db.get(WorkflowExecution, body.execution_id)
    if not ex or ex.engine_used != "n8n" or ex.status not in ("dispatched", "running"):
        raise HTTPException(404, "Execution not found or not awaiting n8n steps")
    if action not in automation.ACTIONS or action not in [s["action"] for s in ex.workflow.steps]:
        raise HTTPException(422, f"Action {action} is not part of workflow {ex.workflow.key}")
    ex.status = "running"
    ctx = {"data": dict(ex.output.get("ctx", {}))}
    step = next(s for s in ex.workflow.steps if s["action"] == action)
    rec = automation.run_step(db, ex, action, ctx, step_id=step["id"], step_name=step["name"])
    rec["engine"] = "n8n"
    ex.steps = [*ex.steps, rec]
    ex.output = {**ex.output, "ctx": {k: v for k, v in ctx["data"].items() if automation._jsonable(v)}}
    db.commit()
    return rec


@router.post("/automation/n8n/executions/{execution_id}/complete")
async def n8n_complete(execution_id: int, request: Request, db: Session = Depends(get_db)):
    body = N8nCompleteIn.model_validate(await _verified_body(request))
    ex = db.get(WorkflowExecution, execution_id)
    if not ex or ex.engine_used != "n8n":
        raise HTTPException(404, "Execution not found")
    failed_steps = [s for s in ex.steps if s.get("status") == "failed"]
    status = "failed" if body.status == "failed" or failed_steps else "succeeded"
    error = body.error or (f"Step '{failed_steps[0]['name']}' failed: {failed_steps[0].get('detail')}" if failed_steps else None)
    ex.output = {**ex.output, **body.output}
    automation._finish(ex, status, error)
    db.commit()
    return {"ok": True, "status": status}
