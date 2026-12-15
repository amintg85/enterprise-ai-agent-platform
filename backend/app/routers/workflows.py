from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..db import get_session
from ..models import Agent, Run, User, Workflow
from ..orchestrator import validate_definition
from ..schemas import WorkflowIn, WorkflowOut
from ..security import current_user, require

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


async def org_agents(session: AsyncSession, org_id: int) -> dict[int, Agent]:
    return {a.id: a for a in (await session.scalars(select(Agent).where(Agent.organization_id == org_id))).all()}


async def get_workflow(session: AsyncSession, user: User, workflow_id: int) -> Workflow:
    workflow = await session.scalar(select(Workflow).where(Workflow.id == workflow_id, Workflow.organization_id == user.organization_id))
    if not workflow:
        raise HTTPException(404, "Workflow not found")
    return workflow


async def _serialize(session: AsyncSession, workflow: Workflow, agents: dict[int, Agent], stats: dict | None = None) -> dict:
    data = WorkflowOut.model_validate(workflow).model_dump()
    nodes = (workflow.definition or {}).get("nodes", [])
    data["agent_count"] = sum(1 for n in nodes if n.get("type") == "agent")
    data["node_count"] = len(nodes)
    data["issues"] = validate_definition(workflow.definition or {}, agents)
    data["stats"] = stats or {"runs": 0, "completed": 0, "last_run_at": None}
    return data


@router.get("")
async def list_workflows(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    workflows = (
        await session.scalars(select(Workflow).where(Workflow.organization_id == user.organization_id).order_by(Workflow.updated_at.desc()))
    ).all()
    agents = await org_agents(session, user.organization_id)
    rows = await session.execute(
        select(Run.workflow_id, func.count(Run.id), func.sum(case((Run.status == "completed", 1), else_=0)), func.max(Run.created_at))
        .where(Run.organization_id == user.organization_id)
        .group_by(Run.workflow_id)
    )
    stats = {r[0]: {"runs": r[1], "completed": int(r[2] or 0), "last_run_at": r[3]} for r in rows}
    return {"items": [await _serialize(session, w, agents, stats.get(w.id)) for w in workflows]}


@router.get("/{workflow_id}")
async def read_workflow(workflow_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    workflow = await get_workflow(session, user, workflow_id)
    return await _serialize(session, workflow, await org_agents(session, user.organization_id))


@router.post("", status_code=201)
async def create_workflow(body: WorkflowIn, user: User = Depends(require("workflows:write")), session: AsyncSession = Depends(get_session)):
    agents = await org_agents(session, user.organization_id)
    if body.status == "active" and (issues := validate_definition(body.definition, agents)):
        raise HTTPException(422, {"message": "Fix these issues before activating", "issues": issues})
    workflow = Workflow(organization_id=user.organization_id, created_by=user.id, **body.model_dump())
    session.add(workflow)
    await session.flush()
    record(
        session,
        org_id=user.organization_id,
        action="workflow.created",
        subject_type="workflow",
        subject_id=workflow.id,
        summary=f"Workflow '{workflow.name}' created",
        actor=user,
    )
    await session.commit()
    return await _serialize(session, workflow, agents)


@router.put("/{workflow_id}")
async def update_workflow(
    workflow_id: int, body: WorkflowIn, user: User = Depends(require("workflows:write")), session: AsyncSession = Depends(get_session)
):
    workflow = await get_workflow(session, user, workflow_id)
    agents = await org_agents(session, user.organization_id)
    if body.status == "active" and (issues := validate_definition(body.definition, agents)):
        raise HTTPException(422, {"message": "Fix these issues before activating", "issues": issues})
    graph_changed = _graph(body.definition) != _graph(workflow.definition or {})
    workflow.name, workflow.description, workflow.status, workflow.definition = body.name, body.description, body.status, body.definition
    if graph_changed:
        workflow.version += 1
    record(
        session,
        org_id=user.organization_id,
        action="workflow.updated",
        subject_type="workflow",
        subject_id=workflow.id,
        summary=f"Workflow '{workflow.name}' saved (v{workflow.version}, {workflow.status})",
        actor=user,
        detail={"version": workflow.version, "graph_changed": graph_changed},
    )
    await session.commit()
    await session.refresh(workflow)
    return await _serialize(session, workflow, agents)


def _graph(defn: dict) -> tuple:
    """Graph identity ignoring cosmetic changes (node positions, viewport, selection)."""
    nodes = sorted((str(n.get("id")), n.get("type"), repr(sorted((n.get("data") or {}).items()))) for n in defn.get("nodes", []))
    edges = sorted((str(e.get("source")), str(e.get("target")), str(e.get("sourceHandle"))) for e in defn.get("edges", []))
    return tuple(nodes), tuple(edges)


@router.post("/{workflow_id}/validate")
async def validate(workflow_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    workflow = await get_workflow(session, user, workflow_id)
    issues = validate_definition(workflow.definition or {}, await org_agents(session, user.organization_id))
    return {"valid": not issues, "issues": issues}


@router.post("/{workflow_id}/duplicate", status_code=201)
async def duplicate(workflow_id: int, user: User = Depends(require("workflows:write")), session: AsyncSession = Depends(get_session)):
    source = await get_workflow(session, user, workflow_id)
    copy = Workflow(
        organization_id=user.organization_id,
        created_by=user.id,
        name=f"{source.name} (copy)"[:120],
        description=source.description,
        status="draft",
        definition=source.definition,
    )
    session.add(copy)
    await session.flush()
    record(
        session,
        org_id=user.organization_id,
        action="workflow.created",
        subject_type="workflow",
        subject_id=copy.id,
        summary=f"Workflow '{copy.name}' duplicated from #{source.id}",
        actor=user,
    )
    await session.commit()
    return await _serialize(session, copy, await org_agents(session, user.organization_id))


@router.delete("/{workflow_id}", status_code=204)
async def delete_workflow(workflow_id: int, user: User = Depends(require("workflows:write")), session: AsyncSession = Depends(get_session)):
    workflow = await get_workflow(session, user, workflow_id)
    runs = await session.scalar(select(func.count(Run.id)).where(Run.workflow_id == workflow.id))
    if runs:
        raise HTTPException(409, f"Workflow has {runs} execution(s) in its history; archive it instead to preserve the audit trail.")
    record(
        session,
        org_id=user.organization_id,
        action="workflow.deleted",
        subject_type="workflow",
        subject_id=workflow.id,
        summary=f"Workflow '{workflow.name}' deleted",
        actor=user,
    )
    await session.delete(workflow)
    await session.commit()
