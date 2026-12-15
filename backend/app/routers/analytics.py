"""Operational analytics computed from recorded runs and steps (nothing here is hard-coded)."""

from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import cache
from ..db import get_session, utcnow
from ..models import Agent, Approval, AuditEvent, Document, Organization, Run, RunStep, User, Workflow
from ..security import current_user
from ..serializers import audit_out

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _percentile(values: list[int], pct: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(pct / 100 * (len(ordered) - 1))))
    return int(ordered[index])


@router.get("/overview")
async def overview(days: int = Query(14, ge=1, le=90), user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    org_id = user.organization_id
    cache_key = f"analytics:{org_id}:{days}"
    if (cached := await cache.cache_get(cache_key)) is not None:
        return {**cached, "cached": True}

    now = utcnow()
    since = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    runs = (
        await session.execute(
            select(
                Run.id,
                Run.workflow_id,
                Run.status,
                Run.created_at,
                Run.prompt_tokens,
                Run.completion_tokens,
                Run.cost_usd,
                Run.latency_ms,
                Run.simulated,
            ).where(Run.organization_id == org_id, Run.created_at >= since)
        )
    ).all()

    series = {
        (since + timedelta(days=i)).date().isoformat(): {
            "date": (since + timedelta(days=i)).date().isoformat(),
            "runs": 0,
            "completed": 0,
            "failed": 0,
            "tokens": 0,
            "cost_usd": 0.0,
        }
        for i in range(days)
    }
    status_counts: dict[str, int] = defaultdict(int)
    per_workflow: dict[int, dict] = defaultdict(lambda: {"runs": 0, "completed": 0, "failed": 0, "cost_usd": 0.0, "latencies": []})
    latencies = []
    for r in runs:
        created = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=now.tzinfo)
        bucket = series.get(created.date().isoformat())
        tokens = (r.prompt_tokens or 0) + (r.completion_tokens or 0)
        status_counts[r.status] += 1
        wf = per_workflow[r.workflow_id]
        wf["runs"] += 1
        wf["cost_usd"] += r.cost_usd or 0
        if r.status in ("completed", "failed"):
            wf[r.status] += 1
        if r.status == "completed" and r.latency_ms:
            latencies.append(r.latency_ms)
            wf["latencies"].append(r.latency_ms)
        if bucket:
            bucket["runs"] += 1
            bucket["tokens"] += tokens
            bucket["cost_usd"] = round(bucket["cost_usd"] + (r.cost_usd or 0), 6)
            if r.status in ("completed", "failed"):
                bucket[r.status] += 1

    finished = status_counts["completed"] + status_counts["failed"] + status_counts["rejected"]
    total_tokens = sum((r.prompt_tokens or 0) + (r.completion_tokens or 0) for r in runs)
    total_cost = round(sum(r.cost_usd or 0 for r in runs), 6)

    workflow_names = dict((await session.execute(select(Workflow.id, Workflow.name).where(Workflow.organization_id == org_id))).all())
    workflows = sorted(
        (
            {
                "workflow_id": wid,
                "name": workflow_names.get(wid, f"#{wid}"),
                "runs": v["runs"],
                "completed": v["completed"],
                "failed": v["failed"],
                "cost_usd": round(v["cost_usd"], 6),
                "p50_latency_ms": _percentile(v["latencies"], 50),
                "success_rate": round(v["completed"] / (v["completed"] + v["failed"]) * 100, 1) if v["completed"] + v["failed"] else None,
            }
            for wid, v in per_workflow.items()
        ),
        key=lambda w: w["runs"],
        reverse=True,
    )

    step_rows = (
        await session.execute(
            select(
                RunStep.agent_id,
                RunStep.model,
                RunStep.status,
                RunStep.prompt_tokens,
                RunStep.completion_tokens,
                RunStep.cost_usd,
                RunStep.latency_ms,
                RunStep.attempts,
            ).where(RunStep.organization_id == org_id, RunStep.node_type == "agent", RunStep.started_at >= since)
        )
    ).all()
    agent_names = dict((await session.execute(select(Agent.id, Agent.name).where(Agent.organization_id == org_id))).all())
    per_agent: dict = defaultdict(
        lambda: {"calls": 0, "failed": 0, "retries": 0, "tokens": 0, "cost_usd": 0.0, "latencies": [], "model": None}
    )
    per_model: dict = defaultdict(lambda: {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0})
    for s in step_rows:
        a = per_agent[s.agent_id]
        a["calls"] += 1
        a["model"] = s.model
        a["failed"] += s.status == "failed"
        a["retries"] += max(0, (s.attempts or 1) - 1)
        a["tokens"] += (s.prompt_tokens or 0) + (s.completion_tokens or 0)
        a["cost_usd"] += s.cost_usd or 0
        if s.latency_ms:
            a["latencies"].append(s.latency_ms)
        m = per_model[s.model or "unknown"]
        m["calls"] += 1
        m["prompt_tokens"] += s.prompt_tokens or 0
        m["completion_tokens"] += s.completion_tokens or 0
        m["cost_usd"] = round(m["cost_usd"] + (s.cost_usd or 0), 6)
    agents = sorted(
        (
            {
                "agent_id": aid,
                "name": agent_names.get(aid, "Deleted agent"),
                "model": v["model"],
                "calls": v["calls"],
                "failed": v["failed"],
                "retries": v["retries"],
                "tokens": v["tokens"],
                "cost_usd": round(v["cost_usd"], 6),
                "p50_latency_ms": _percentile(v["latencies"], 50),
                "p95_latency_ms": _percentile(v["latencies"], 95),
            }
            for aid, v in per_agent.items()
        ),
        key=lambda a: a["calls"],
        reverse=True,
    )

    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_cost = await session.scalar(
        select(func.coalesce(func.sum(Run.cost_usd), 0)).where(Run.organization_id == org_id, Run.created_at >= month_start)
    )
    org = await session.get(Organization, org_id)
    pending = await session.scalar(select(func.count(Approval.id)).where(Approval.organization_id == org_id, Approval.status == "pending"))
    documents = await session.scalar(select(func.count(Document.id)).where(Document.organization_id == org_id))
    active_workflows = await session.scalar(
        select(func.count(Workflow.id)).where(Workflow.organization_id == org_id, Workflow.status == "active")
    )
    agent_count = await session.scalar(select(func.count(Agent.id)).where(Agent.organization_id == org_id, Agent.enabled.is_(True)))
    activity = (
        await session.scalars(
            select(AuditEvent)
            .where(AuditEvent.organization_id == org_id)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .limit(8)
        )
    ).all()

    payload = {
        "window_days": days,
        "generated_at": now.isoformat(),
        "totals": {
            "runs": len(runs),
            "completed": status_counts["completed"],
            "failed": status_counts["failed"],
            "rejected": status_counts["rejected"],
            "waiting_approval": status_counts["waiting_approval"],
            "running": status_counts["running"] + status_counts["queued"],
            "success_rate": round(status_counts["completed"] / finished * 100, 1) if finished else None,
            "tokens": total_tokens,
            "cost_usd": total_cost,
            "avg_cost_per_run": round(total_cost / len(runs), 6) if runs else 0,
            "p50_latency_ms": _percentile(latencies, 50),
            "p95_latency_ms": _percentile(latencies, 95),
            "simulated_runs": sum(1 for r in runs if r.simulated),
        },
        "budget": {"monthly_budget_usd": org.monthly_budget_usd, "month_to_date_usd": round(float(month_cost or 0), 6)},
        "inventory": {"active_workflows": active_workflows, "agents": agent_count, "documents": documents, "pending_approvals": pending},
        "series": list(series.values()),
        "status_breakdown": [{"status": k, "count": v} for k, v in sorted(status_counts.items(), key=lambda kv: -kv[1])],
        "workflows": workflows[:10],
        "agents": agents,
        "models": [{"model": k, **v} for k, v in sorted(per_model.items(), key=lambda kv: -kv[1]["cost_usd"])],
        "activity": [audit_out(e) for e in activity],
    }
    await cache.cache_set(cache_key, payload, ttl=20)
    return {**payload, "cached": False}
