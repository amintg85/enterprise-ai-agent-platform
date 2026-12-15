from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..db import get_session, utcnow
from ..models import Approval, Run, RunStep, User, Workflow
from ..orchestrator import TERMINAL, execute_run, validate_definition
from ..schemas import RunCreate
from ..security import current_user, require
from ..serializers import approval_out, run_summary, step_out
from .workflows import get_workflow, org_agents

router = APIRouter(prefix="/api/runs", tags=["executions"])


async def start_run(session: AsyncSession, user: User, workflow: Workflow, payload: dict, trigger: str, background: BackgroundTasks) -> Run:
    if workflow.status == "archived":
        raise HTTPException(409, "Archived workflows cannot be executed")
    issues = validate_definition(workflow.definition or {}, await org_agents(session, user.organization_id))
    if issues:
        raise HTTPException(422, {"message": "Workflow is not runnable", "issues": issues})
    run = Run(
        organization_id=user.organization_id,
        workflow_id=workflow.id,
        workflow_version=workflow.version,
        status="queued",
        trigger=trigger,
        input=payload,
        created_by=user.id,
    )
    session.add(run)
    await session.flush()
    record(
        session,
        org_id=user.organization_id,
        action="run.started",
        subject_type="run",
        subject_id=run.id,
        summary=f"{user.name} started '{workflow.name}' (run #{run.id})",
        actor=user,
        detail={"workflow_id": workflow.id},
    )
    await session.commit()
    background.add_task(execute_run, run.id)
    return run


@router.post("", status_code=202)
async def create_run(
    body: RunCreate,
    background: BackgroundTasks,
    user: User = Depends(require("runs:execute")),
    session: AsyncSession = Depends(get_session),
):
    workflow = await get_workflow(session, user, body.workflow_id)
    run = await start_run(session, user, workflow, body.input, "manual", background)
    return run_summary(run, workflow.name)


@router.get("")
async def list_runs(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    status: str | None = None,
    workflow_id: int | None = None,
    limit: int = Query(25, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    query = select(Run, Workflow.name).join(Workflow, Workflow.id == Run.workflow_id).where(Run.organization_id == user.organization_id)
    if status:
        query = query.where(Run.status == status)
    if workflow_id:
        query = query.where(Run.workflow_id == workflow_id)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (await session.execute(query.order_by(Run.created_at.desc(), Run.id.desc()).limit(limit).offset(offset))).all()
    return {"items": [run_summary(r, name) for r, name in rows], "total": total, "limit": limit, "offset": offset}


async def _get_run(session: AsyncSession, user: User, run_id: int) -> Run:
    run = await session.scalar(select(Run).where(Run.id == run_id, Run.organization_id == user.organization_id))
    if not run:
        raise HTTPException(404, "Run not found")
    return run


@router.get("/{run_id}")
async def get_run(run_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    run = await _get_run(session, user, run_id)
    workflow = await session.get(Workflow, run.workflow_id)
    steps = (await session.scalars(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.started_at, RunStep.id))).all()
    approvals = (
        await session.execute(
            select(Approval, User.name)
            .outerjoin(User, User.id == Approval.decided_by)
            .where(Approval.run_id == run.id)
            .order_by(Approval.id)
        )
    ).all()
    return {
        **run_summary(run, workflow.name if workflow else None),
        "output": run.output,
        "definition": workflow.definition if workflow else None,
        "steps": [step_out(s) for s in steps],
        "approvals": [approval_out(a, decided_by_name=name) for a, name in approvals],
    }


@router.post("/{run_id}/retry", status_code=202)
async def retry_run(
    run_id: int, background: BackgroundTasks, user: User = Depends(require("runs:execute")), session: AsyncSession = Depends(get_session)
):
    run = await _get_run(session, user, run_id)
    if run.status not in TERMINAL:
        raise HTTPException(409, "Only finished runs can be retried")
    workflow = await get_workflow(session, user, run.workflow_id)
    new_run = await start_run(session, user, workflow, run.input, f"retry:{run.id}", background)
    return run_summary(new_run, workflow.name)


@router.post("/{run_id}/cancel")
async def cancel_run(run_id: int, user: User = Depends(require("runs:execute")), session: AsyncSession = Depends(get_session)):
    run = await _get_run(session, user, run_id)
    if run.status != "waiting_approval":
        raise HTTPException(409, "Only runs waiting for approval can be cancelled")
    run.status, run.finished_at, run.error, run.pending_node_id = "cancelled", utcnow(), f"Cancelled by {user.name}", None
    for approval in (await session.scalars(select(Approval).where(Approval.run_id == run.id, Approval.status == "pending"))).all():
        approval.status, approval.decided_by, approval.decided_at = "cancelled", user.id, utcnow()
    for step in (await session.scalars(select(RunStep).where(RunStep.run_id == run.id, RunStep.status == "waiting"))).all():
        step.status, step.finished_at = "cancelled", utcnow()
    record(
        session,
        org_id=user.organization_id,
        action="run.cancelled",
        subject_type="run",
        subject_id=run.id,
        summary=f"Run #{run.id} cancelled",
        actor=user,
    )
    await session.commit()
    return {"id": run.id, "status": run.status}
