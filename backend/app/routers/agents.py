from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..db import get_session
from ..models import Agent, RunStep, User, Workflow
from ..providers import PROVIDER_MODELS, pricing_table, provider_status
from ..schemas import AgentIn, AgentOut
from ..security import current_user, require

router = APIRouter(prefix="/api/agents", tags=["agents"])

CAPABILITIES = {
    "classifier": "Categorises and prioritises incoming requests",
    "researcher": "Grounds answers in knowledge-base passages",
    "writer": "Drafts customer- or stakeholder-ready responses",
    "reviewer": "Scores risk and decides when a human must approve",
    "general": "General-purpose instruction following",
}


async def _usage(session: AsyncSession, org_id: int) -> dict[int, dict]:
    rows = await session.execute(
        select(
            RunStep.agent_id,
            func.count(RunStep.id),
            func.sum(RunStep.prompt_tokens + RunStep.completion_tokens),
            func.sum(RunStep.cost_usd),
            func.avg(RunStep.latency_ms),
            func.max(RunStep.started_at),
            func.sum(case((RunStep.status == "failed", 1), else_=0)),
        )
        .where(RunStep.organization_id == org_id, RunStep.agent_id.is_not(None))
        .group_by(RunStep.agent_id)
    )
    return {
        r[0]: {
            "calls": r[1],
            "tokens": int(r[2] or 0),
            "cost_usd": round(float(r[3] or 0), 6),
            "avg_latency_ms": int(r[4] or 0),
            "last_used_at": r[5],
            "failures": int(r[6] or 0),
        }
        for r in rows
    }


@router.get("/catalog")
async def catalog(_: User = Depends(current_user)):
    prices = pricing_table()
    return {
        "capabilities": CAPABILITIES,
        **provider_status(),
        "models": {
            p: [
                {"id": m, "input_per_mtok": prices.get(m, (None, None))[0], "output_per_mtok": prices.get(m, (None, None))[1]}
                for m in models
            ]
            for p, models in PROVIDER_MODELS.items()
        },
    }


@router.get("")
async def list_agents(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    agents = (await session.scalars(select(Agent).where(Agent.organization_id == user.organization_id).order_by(Agent.name))).all()
    usage = await _usage(session, user.organization_id)
    empty = {"calls": 0, "tokens": 0, "cost_usd": 0.0, "avg_latency_ms": 0, "last_used_at": None, "failures": 0}
    return {"items": [{**AgentOut.model_validate(a).model_dump(), "usage": usage.get(a.id, empty)} for a in agents]}


async def _get(session: AsyncSession, user: User, agent_id: int) -> Agent:
    agent = await session.scalar(select(Agent).where(Agent.id == agent_id, Agent.organization_id == user.organization_id))
    if not agent:
        raise HTTPException(404, "Agent not found")
    return agent


@router.get("/{agent_id}", response_model=AgentOut)
async def get_agent(agent_id: int, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await _get(session, user, agent_id)


@router.post("", response_model=AgentOut, status_code=201)
async def create_agent(body: AgentIn, user: User = Depends(require("agents:write")), session: AsyncSession = Depends(get_session)):
    agent = Agent(organization_id=user.organization_id, **body.model_dump())
    session.add(agent)
    try:
        await session.flush()
    except IntegrityError:
        raise HTTPException(409, "An agent with this name already exists")
    record(
        session,
        org_id=user.organization_id,
        action="agent.created",
        subject_type="agent",
        subject_id=agent.id,
        summary=f"Agent '{agent.name}' created ({agent.provider}/{agent.model})",
        actor=user,
    )
    await session.commit()
    return agent


@router.put("/{agent_id}", response_model=AgentOut)
async def update_agent(
    agent_id: int, body: AgentIn, user: User = Depends(require("agents:write")), session: AsyncSession = Depends(get_session)
):
    agent = await _get(session, user, agent_id)
    before = AgentIn.model_validate(agent, from_attributes=True).model_dump()
    for key, value in body.model_dump().items():
        setattr(agent, key, value)
    changed = sorted(k for k, v in body.model_dump().items() if before.get(k) != v)
    record(
        session,
        org_id=user.organization_id,
        action="agent.updated",
        subject_type="agent",
        subject_id=agent.id,
        summary=f"Agent '{agent.name}' updated ({', '.join(changed) or 'no changes'})",
        actor=user,
        detail={"changed": changed},
    )
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(409, "An agent with this name already exists")
    await session.refresh(agent)
    return agent


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(agent_id: int, user: User = Depends(require("agents:write")), session: AsyncSession = Depends(get_session)):
    agent = await _get(session, user, agent_id)
    workflows = (await session.scalars(select(Workflow).where(Workflow.organization_id == user.organization_id))).all()
    using = [
        w.name
        for w in workflows
        if any(str((n.get("data") or {}).get("agentId")) == str(agent.id) for n in (w.definition or {}).get("nodes", []))
    ]
    if using:
        raise HTTPException(409, f"Agent is used by: {', '.join(using)}. Remove it from those workflows or disable it instead.")
    record(
        session,
        org_id=user.organization_id,
        action="agent.deleted",
        subject_type="agent",
        subject_id=agent.id,
        summary=f"Agent '{agent.name}' deleted",
        actor=user,
    )
    await session.delete(agent)
    await session.commit()
