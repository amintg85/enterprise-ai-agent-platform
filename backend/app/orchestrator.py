"""Workflow orchestration on LangGraph.

A workflow definition is the React Flow graph saved by the builder (nodes + edges). At execution
time it is compiled into a LangGraph `StateGraph`:

* `agent` nodes call an LLM provider (or the simulator) with retries, timeouts and usage tracking;
* `retrieval` nodes run tenant-scoped vector search over the knowledge base;
* `condition` nodes branch on any upstream output (edges carry sourceHandle "true" / "false");
* `approval` nodes pause the run (human-in-the-loop). The run's state is checkpointed to the
  database; when a reviewer approves, a new graph is compiled with the approval node's successors
  as entry points and execution resumes from the saved state;
* nodes with several unconditional parents become LangGraph waiting joins (fan-out / fan-in).

Every node writes a RunStep row as it starts and finishes, so execution can be monitored live.
"""

from __future__ import annotations

import asyncio
import json
import operator
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select, update

from . import cache, rag
from .audit import record
from .db import SessionLocal, utcnow
from .logging_config import log
from .models import Agent, Approval, Run, RunStep, Workflow
from .providers import LLMRequest, ProviderError, complete

NODE_TYPES = {"trigger", "agent", "retrieval", "condition", "approval", "output"}
OPERATORS = {"equals", "not_equals", "contains", "gt", "gte", "lt", "lte", "is_true", "exists"}
TERMINAL = {"completed", "failed", "rejected", "cancelled"}


# ------------------------------------------------------------------ validation


def _nodes(defn: dict) -> dict[str, dict]:
    return {str(n.get("id")): n for n in defn.get("nodes", []) if n.get("id") is not None}


def validate_definition(defn: dict, agents: dict[int, Agent]) -> list[str]:
    issues: list[str] = []
    raw_nodes = defn.get("nodes", [])
    nodes = _nodes(defn)
    edges = defn.get("edges", [])
    if not raw_nodes:
        return ["Workflow has no nodes"]
    if len(nodes) != len(raw_nodes):
        issues.append("Node ids must be unique")
    for nid, node in nodes.items():
        if node.get("type") not in NODE_TYPES:
            issues.append(f"Node {nid} has unknown type '{node.get('type')}'")
    triggers = [nid for nid, n in nodes.items() if n.get("type") == "trigger"]
    if len(triggers) != 1:
        issues.append("Workflow needs exactly one trigger node")
    incoming: dict[str, list[dict]] = defaultdict(list)
    outgoing: dict[str, list[dict]] = defaultdict(list)
    for edge in edges:
        source, target = str(edge.get("source")), str(edge.get("target"))
        if source not in nodes or target not in nodes:
            issues.append(f"Edge {edge.get('id')} references a missing node")
            continue
        outgoing[source].append(edge)
        incoming[target].append(edge)
    for nid, node in nodes.items():
        data = node.get("data") or {}
        label = data.get("label") or nid
        kind = node.get("type")
        if kind == "trigger" and incoming[nid]:
            issues.append("The trigger cannot have incoming connections")
        if kind == "agent":
            agent_id = data.get("agentId")
            agent = agents.get(int(agent_id)) if str(agent_id or "").isdigit() else None
            if agent is None:
                issues.append(f"Agent step '{label}' must select an agent from this workspace")  # noqa: S608 (user-facing message, not SQL)
            elif not agent.enabled:
                issues.append(f"Agent step '{label}' uses disabled agent '{agent.name}'")
        if kind == "condition":
            if data.get("operator", "equals") not in OPERATORS:
                issues.append(f"Condition '{label}' has an invalid operator")
            if not data.get("source") or str(data.get("source")) not in nodes:
                issues.append(f"Condition '{label}' must reference an upstream step")
            handles = {e.get("sourceHandle") for e in outgoing[nid]}
            if not handles or not handles <= {"true", "false"}:
                issues.append(f"Condition '{label}' needs 'true' and/or 'false' branches")
        if kind == "output" and outgoing[nid]:
            issues.append(f"Output '{label}' must be a final step")
        if kind != "trigger" and not incoming[nid]:
            issues.append(f"Step '{label}' is not connected to the flow")
    if _has_cycle(nodes, edges):
        issues.append("Workflow contains a cycle; flows must be acyclic")
    elif triggers:
        reachable = _reachable(triggers[0], edges)
        orphans = [(nodes[n].get("data") or {}).get("label", n) for n in nodes if n not in reachable]
        if orphans:
            issues.append(f"Unreachable from trigger: {', '.join(orphans)}")
    return issues


def _has_cycle(nodes: dict, edges: list[dict]) -> bool:
    indeg = {n: 0 for n in nodes}
    adj = defaultdict(list)
    for e in edges:
        s, t = str(e.get("source")), str(e.get("target"))
        if s in nodes and t in nodes:
            adj[s].append(t)
            indeg[t] += 1
    queue = deque(n for n, d in indeg.items() if d == 0)
    seen = 0
    while queue:
        n = queue.popleft()
        seen += 1
        for t in adj[n]:
            indeg[t] -= 1
            if indeg[t] == 0:
                queue.append(t)
    return seen != len(nodes)


def _reachable(start: str, edges: list[dict]) -> set[str]:
    adj = defaultdict(list)
    for e in edges:
        adj[str(e.get("source"))].append(str(e.get("target")))
    seen, stack = {start}, [start]
    while stack:
        for t in adj[stack.pop()]:
            if t not in seen:
                seen.add(t)
                stack.append(t)
    return seen


# ------------------------------------------------------------------ state


def _merge(a: dict | None, b: dict | None) -> dict:
    return {**(a or {}), **(b or {})}


def _first(a: Any, b: Any) -> Any:
    return a or b


class FlowState(TypedDict, total=False):
    input: dict
    outputs: Annotated[dict, _merge]
    passages: Annotated[dict, _merge]
    branches: Annotated[dict, _merge]
    order: Annotated[list, operator.add]
    paused: Annotated[str | None, _first]


class NodeFailure(Exception):
    pass


@dataclass
class ExecContext:
    run_id: int
    org_id: int
    realtime: bool
    nodes: dict[str, dict]
    agents: dict[int, Agent]
    labels: dict[str, str] = field(default_factory=dict)


def _message(state: FlowState) -> str:
    data = state.get("input") or {}
    return str(data.get("message") or data.get("text") or json.dumps(data))[:20000]


def _lookup(value: Any, path: str) -> Any:
    for part in [p for p in path.split(".") if p]:
        if isinstance(value, dict):
            value = value.get(part)
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def evaluate_condition(data: dict, outputs: dict) -> tuple[bool, Any]:
    actual = _lookup(outputs.get(str(data.get("source")), {}), str(data.get("field", "")))
    expected = data.get("value")
    op = data.get("operator", "equals")
    try:
        if op == "exists":
            return actual not in (None, "", [], {}), actual
        if op == "is_true":
            return bool(actual) and str(actual).lower() not in ("false", "0", "no"), actual
        if op == "contains":
            return str(expected).lower() in json.dumps(actual).lower() if not isinstance(actual, str) else str(
                expected
            ).lower() in actual.lower(), actual
        if op in ("gt", "gte", "lt", "lte"):
            a, b = float(actual), float(expected)
            return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op], actual
        equal = str(actual).lower() == str(expected).lower()
        return (equal if op == "equals" else not equal), actual
    except (TypeError, ValueError):
        return False, actual


_JSON_OBJ = re.compile(r"\{.*\}", re.S)

CAPABILITY_INSTRUCTIONS = {
    "classifier": 'Return only JSON: {"category": "incident|billing|shipping|general", "priority": "low|medium|high", '
    '"sentiment": "negative|neutral|positive", "confidence": 0-1, "route": "team name"}.',
    "researcher": 'Use only the knowledge passages. Return only JSON: {"findings": [{"document": str, "excerpt": str}], '
    '"sources": [str], "coverage": "grounded|no-matching-knowledge"}.',
    "writer": 'Return only JSON: {"draft": "customer-ready reply", "tone": str, "citations": [str]}.',
    "reviewer": 'Assess financial, legal and privacy risk in the draft. Return only JSON: {"risk_score": 0-1, '
    '"flags": [str], "requires_approval": bool, "decision": "auto-approve|needs-human-review"}.',
}


def _compose_prompt(message: str, upstream: dict[str, Any], passages: list[dict], capability: str, labels: dict[str, str]) -> str:
    parts = [f"<task_input>\n{message}\n</task_input>"]
    if upstream:
        lines = [f"- {labels.get(nid, nid)}: {json.dumps(out)[:4000]}" for nid, out in upstream.items()]
        parts.append("<upstream_agent_outputs>\n" + "\n".join(lines) + "\n</upstream_agent_outputs>")
    if passages:
        docs = [f"[{i + 1}] ({p['document']}) {p['content']}" for i, p in enumerate(passages)]
        parts.append("<knowledge_passages>\n" + "\n\n".join(docs) + "\n</knowledge_passages>")
    if capability in CAPABILITY_INSTRUCTIONS:
        parts.append(CAPABILITY_INSTRUCTIONS[capability])
    return "\n\n".join(parts)


def _structured(text: str) -> dict[str, Any]:
    match = _JSON_OBJ.search(text or "")
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return {**parsed, "text": text}
        except json.JSONDecodeError:
            pass
    return {"text": text}


# ------------------------------------------------------------------ step persistence


async def _start_step(ctx: ExecContext, node_id: str, node_type: str, **fields) -> int:
    async with SessionLocal() as session:
        step = RunStep(
            organization_id=ctx.org_id,
            run_id=ctx.run_id,
            node_id=node_id,
            node_type=node_type,
            label=ctx.labels.get(node_id, node_id),
            status="running",
            **fields,
        )
        session.add(step)
        await session.commit()
        return step.id


async def _finish_step(step_id: int, **fields) -> None:
    fields.setdefault("finished_at", utcnow())
    async with SessionLocal() as session:
        await session.execute(update(RunStep).where(RunStep.id == step_id).values(**fields))
        await session.commit()


# ------------------------------------------------------------------ node implementations


def _make_node(ctx: ExecContext, node_id: str):
    node = ctx.nodes[node_id]
    kind = node.get("type")
    data = node.get("data") or {}

    async def trigger(state: FlowState) -> dict:
        step = await _start_step(ctx, node_id, kind, input=state.get("input") or {})
        await _finish_step(step, status="completed", output={"received": True})
        return {"order": [node_id]}

    async def retrieval(state: FlowState) -> dict:
        query = str(data.get("query") or "{message}").replace("{message}", _message(state))
        top_k = max(1, min(int(data.get("topK") or 4), 10))
        step = await _start_step(ctx, node_id, kind, input={"query": query[:500], "top_k": top_k})
        started = time.perf_counter()
        async with SessionLocal() as session:
            passages = [p.as_dict() for p in await rag.search(session, organization_id=ctx.org_id, query=query, top_k=top_k)]
        latency = int((time.perf_counter() - started) * 1000)
        summary = {
            "matches": len(passages),
            "documents": sorted({p["document"] for p in passages}),
            "top_score": passages[0]["score"] if passages else None,
        }
        await _finish_step(step, status="completed", output={**summary, "passages": passages}, latency_ms=latency)
        return {"passages": {node_id: passages}, "outputs": {node_id: summary}, "order": [node_id]}

    async def agent(state: FlowState) -> dict:
        agent_row = ctx.agents.get(int(data.get("agentId", 0)))
        if agent_row is None:
            raise NodeFailure(f"Agent for step '{ctx.labels[node_id]}' no longer exists")
        message = _message(state)
        upstream = dict(state.get("outputs") or {})
        passages = [p for group in (state.get("passages") or {}).values() for p in group]
        step = await _start_step(
            ctx,
            node_id,
            kind,
            agent_id=agent_row.id,
            provider=agent_row.provider,
            model=agent_row.model,
            input={"message": message[:1000], "upstream": list(upstream.keys())},
        )
        if agent_row.use_knowledge:
            async with SessionLocal() as session:
                own = await rag.search(session, organization_id=ctx.org_id, query=message, top_k=agent_row.knowledge_top_k)
            seen = {p["chunk_id"] for p in passages}
            passages += [p.as_dict() for p in own if p.chunk_id not in seen]
        request = LLMRequest(
            provider=agent_row.provider,
            model=agent_row.model,
            system=agent_row.system_prompt,
            prompt=_compose_prompt(message, upstream, passages, agent_row.capability, ctx.labels),
            max_tokens=agent_row.max_tokens,
            timeout_seconds=agent_row.timeout_seconds,
            capability=agent_row.capability,
            context={"message": message, "upstream": upstream, "passages": passages},
        )
        # Chaos testing hook (documented): input {"simulate": {"transient_failures": N}} makes the first N
        # attempts of each agent step fail with a retryable error, exercising the real retry path.
        injected = int(((state.get("input") or {}).get("simulate") or {}).get("transient_failures", 0) or 0)
        attempts, errors = 0, []
        max_attempts = agent_row.max_retries + 1
        while True:
            attempts += 1
            try:
                if attempts <= injected:
                    raise ProviderError("Injected transient provider error (simulate.transient_failures)", retryable=True)
                result = await asyncio.wait_for(complete(request, realtime=ctx.realtime), timeout=agent_row.timeout_seconds)
                break
            except TimeoutError:
                errors.append(f"attempt {attempts}: timed out after {agent_row.timeout_seconds}s")
                retryable = True
            except ProviderError as exc:
                errors.append(f"attempt {attempts}: {exc}")
                retryable = exc.retryable
            if not retryable or attempts >= max_attempts:
                await _finish_step(step, status="failed", attempts=attempts, error="; ".join(errors))
                raise NodeFailure(f"Agent '{agent_row.name}' failed after {attempts} attempt(s): {errors[-1]}")
            if ctx.realtime:
                await asyncio.sleep(min(0.4 * 2 ** (attempts - 1), 4))
        output = result.data if result.simulated else _structured(result.text)
        if passages:
            output.setdefault("retrieved", [{"document": p["document"], "score": p["score"]} for p in passages[:6]])
        await _finish_step(
            step,
            status="completed",
            output=output,
            attempts=attempts,
            simulated=result.simulated,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cost_usd=result.cost_usd,
            latency_ms=result.latency_ms,
            error="; ".join(errors) or None,
        )
        return {"outputs": {node_id: output}, "order": [node_id]}

    async def condition(state: FlowState) -> dict:
        step = await _start_step(ctx, node_id, kind, input={k: data.get(k) for k in ("source", "field", "operator", "value")})
        passed, actual = evaluate_condition(data, state.get("outputs") or {})
        await _finish_step(step, status="completed", output={"result": passed, "actual": actual})
        return {"branches": {node_id: passed}, "outputs": {node_id: {"result": passed, "actual": actual}}, "order": [node_id]}

    async def approval(state: FlowState) -> dict:
        title = str(data.get("title") or data.get("label") or "Approval required")
        snapshot = {"input": state.get("input"), "outputs": {ctx.labels.get(k, k): v for k, v in (state.get("outputs") or {}).items()}}
        step = await _start_step(ctx, node_id, kind, input={"title": title})
        async with SessionLocal() as session:
            session.add(
                Approval(
                    organization_id=ctx.org_id,
                    run_id=ctx.run_id,
                    node_id=node_id,
                    title=title,
                    instructions=str(data.get("instructions") or ""),
                    payload=snapshot,
                )
            )
            await session.commit()
        await _finish_step(step, status="waiting", finished_at=None)
        return {"paused": node_id, "order": [node_id]}

    async def output(state: FlowState) -> dict:
        step = await _start_step(ctx, node_id, kind)
        result = build_output(ctx, state, node_id)
        await _finish_step(step, status="completed", output=result)
        return {"outputs": {node_id: result}, "order": [node_id]}

    impl = {"trigger": trigger, "retrieval": retrieval, "agent": agent, "condition": condition, "approval": approval, "output": output}[
        kind
    ]

    async def guarded(state: FlowState) -> dict:
        if state.get("paused"):
            return {}
        return await impl(state)

    return guarded


def build_output(ctx: ExecContext, state: FlowState, current: str | None = None) -> dict:
    outputs = state.get("outputs") or {}
    order = [n for n in state.get("order") or [] if ctx.nodes.get(n, {}).get("type") == "agent"]
    artifacts = {ctx.labels.get(n, n): outputs.get(n) for n in order if n in outputs}
    final = None
    for key in ("draft", "summary", "text"):  # prefer the deliverable (a drafted reply) over review metadata
        final = next(((outputs.get(n) or {}).get(key) for n in reversed(order) if (outputs.get(n) or {}).get(key)), None)
        if final:
            break
    path = [ctx.labels.get(n, n) for n in state.get("order") or []]
    if current and ctx.labels.get(current) not in path:
        path.append(ctx.labels.get(current, current))
    return {"final": final, "artifacts": artifacts, "path": path}


# ------------------------------------------------------------------ graph compilation


def compile_graph(ctx: ExecContext, edges: list[dict], entries: list[str]):
    graph = StateGraph(FlowState)
    for nid in ctx.nodes:
        graph.add_node(nid, _make_node(ctx, nid))
    outgoing: dict[str, list[dict]] = defaultdict(list)
    incoming: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        s, t = str(e["source"]), str(e["target"])
        if s in ctx.nodes and t in ctx.nodes:
            outgoing[s].append(e)
            incoming[t].append(s)
    conditional_region: set[str] = set()
    for nid, node in ctx.nodes.items():
        if node.get("type") == "condition":
            conditional_region |= _reachable(nid, edges)
    joins = {
        t for t, sources in incoming.items() if len(sources) > 1 and not any(s in conditional_region for s in sources) and t not in entries
    }
    for target in joins:
        graph.add_edge(incoming[target], target)

    for nid, node in ctx.nodes.items():
        kind = node.get("type")
        out_edges = [e for e in outgoing[nid] if str(e["target"]) not in joins]
        if not out_edges:
            if not any(str(e["target"]) in joins for e in outgoing[nid]):
                graph.add_edge(nid, END)
            continue

        def router(state: FlowState, _nid=nid, _kind=kind, _edges=out_edges):
            if state.get("paused"):
                return [END]
            if _kind == "condition":
                handle = "true" if (state.get("branches") or {}).get(_nid) else "false"
                targets = [str(e["target"]) for e in _edges if e.get("sourceHandle") == handle]
            else:
                targets = [str(e["target"]) for e in _edges]
            return targets or [END]

        graph.add_conditional_edges(nid, router, [str(e["target"]) for e in out_edges] + [END])
    for entry in entries:
        graph.add_edge(START, entry)
    return graph.compile()


# ------------------------------------------------------------------ run lifecycle


async def _load(run_id: int):
    async with SessionLocal() as session:
        run = await session.get(Run, run_id)
        workflow = await session.get(Workflow, run.workflow_id) if run else None
        agents = (
            {a.id: a for a in (await session.scalars(select(Agent).where(Agent.organization_id == run.organization_id))).all()}
            if run
            else {}
        )
        return run, workflow, agents


async def execute_run(run_id: int, *, realtime: bool = True, resume_from: str | None = None) -> None:
    """Execute (or resume after an approval) a run. Never raises: failures are recorded on the run."""
    run, workflow, agents = await _load(run_id)
    if run is None or workflow is None:
        return
    defn = workflow.definition or {}
    nodes = _nodes(defn)
    edges = [e for e in defn.get("edges", []) if str(e.get("source")) in nodes and str(e.get("target")) in nodes]
    ctx = ExecContext(
        run_id=run.id,
        org_id=run.organization_id,
        realtime=realtime,
        nodes=nodes,
        agents=agents,
        labels={nid: str((n.get("data") or {}).get("label") or nid) for nid, n in nodes.items()},
    )
    state: FlowState = (
        dict(run.state or {}) if resume_from else {"input": run.input, "outputs": {}, "passages": {}, "branches": {}, "order": []}
    )
    state.pop("paused", None)
    if resume_from:
        entries = [str(e["target"]) for e in edges if str(e["source"]) == resume_from]
    else:
        entries = [nid for nid, n in nodes.items() if n.get("type") == "trigger"]
    async with SessionLocal() as session:
        values: dict[str, Any] = {"status": "running", "pending_node_id": None}
        if not resume_from:
            values["started_at"] = utcnow()
        await session.execute(update(Run).where(Run.id == run_id).values(**values))
        await session.commit()
    await cache.publish_run_event(run.organization_id, {"run_id": run_id, "status": "running"})

    error: str | None = None
    final_state: FlowState = state
    try:
        if entries:
            graph = compile_graph(ctx, edges, entries)
            final_state = await graph.ainvoke(state, {"recursion_limit": 100})
    except NodeFailure as exc:
        error = str(exc)
    except Exception as exc:  # noqa: BLE001 - recorded on the run, surfaced in the UI
        log.exception("run.crashed", run_id=run_id)
        error = f"Unexpected execution error: {exc.__class__.__name__}: {exc}"
    await _finalize(run_id, ctx, final_state, error)


async def _finalize(run_id: int, ctx: ExecContext, state: FlowState, error: str | None) -> None:
    async with SessionLocal() as session:
        run = await session.get(Run, run_id)
        steps = (await session.scalars(select(RunStep).where(RunStep.run_id == run_id))).all()
        run.prompt_tokens = sum(s.prompt_tokens for s in steps)
        run.completion_tokens = sum(s.completion_tokens for s in steps)
        run.cost_usd = round(sum(s.cost_usd for s in steps), 6)
        run.latency_ms = sum(s.latency_ms for s in steps)
        run.simulated = any(s.simulated for s in steps)
        run.state = {k: v for k, v in state.items() if k != "paused"}
        if error:
            run.status, run.error, run.finished_at = "failed", error, utcnow()
        elif state.get("paused"):
            run.status, run.pending_node_id = "waiting_approval", state["paused"]
        else:
            run.status, run.finished_at = "completed", utcnow()
            outputs = state.get("outputs") or {}
            output_nodes = [n for n in state.get("order") or [] if ctx.nodes.get(n, {}).get("type") == "output"]
            run.output = outputs.get(output_nodes[-1]) if output_nodes else build_output(ctx, state)
        record(
            session,
            org_id=run.organization_id,
            action=f"run.{run.status}",
            subject_type="run",
            subject_id=run.id,
            summary=f"Run #{run.id} {run.status.replace('_', ' ')}" + (f": {error[:160]}" if error else ""),
            detail={"workflow_id": run.workflow_id, "tokens": run.total_tokens, "cost_usd": run.cost_usd},
        )
        await session.commit()
        status, org_id = run.status, run.organization_id
    await cache.invalidate_org(org_id)
    await cache.publish_run_event(org_id, {"run_id": run_id, "status": status})
    log.info("run.finished", run_id=run_id, status=status, error=error)


async def reject_run(run_id: int, node_id: str, comment: str | None) -> None:
    async with SessionLocal() as session:
        await session.execute(
            update(RunStep)
            .where(RunStep.run_id == run_id, RunStep.node_id == node_id, RunStep.status == "waiting")
            .values(status="rejected", finished_at=utcnow(), output={"decision": "rejected", "comment": comment})
        )
        await session.execute(
            update(Run)
            .where(Run.id == run_id)
            .values(
                status="rejected",
                pending_node_id=None,
                finished_at=utcnow(),
                error=f"Rejected by reviewer{': ' + comment if comment else ''}",
            )
        )
        await session.commit()


async def mark_approved_step(run_id: int, node_id: str, comment: str | None) -> None:
    async with SessionLocal() as session:
        await session.execute(
            update(RunStep)
            .where(RunStep.run_id == run_id, RunStep.node_id == node_id, RunStep.status == "waiting")
            .values(status="completed", finished_at=utcnow(), output={"decision": "approved", "comment": comment})
        )
        await session.commit()


async def recover_interrupted_runs() -> int:
    """Runs left `running`/`queued` by a crash or restart are marked failed so nothing hangs forever."""
    async with SessionLocal() as session:
        result = await session.execute(
            update(Run)
            .where(Run.status.in_(["running", "queued"]))
            .values(status="failed", error="Interrupted by a service restart", finished_at=utcnow())
        )
        await session.commit()
        return result.rowcount or 0
