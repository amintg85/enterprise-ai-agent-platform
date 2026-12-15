"""Workflow validation, LangGraph execution, branching, approvals, retries and failure handling."""

import pytest


def node(nid, kind, x=0, **data):
    return {"id": nid, "type": kind, "position": {"x": x, "y": 0}, "data": {"label": data.pop("label", nid), **data}}


def edge(source, target, handle=None):
    e = {"id": f"{source}-{target}-{handle}", "source": source, "target": target}
    if handle:
        e["sourceHandle"] = handle
    return e


async def create(client, headers, name, nodes, edges, status="draft"):
    response = await client.post(
        "/api/workflows", headers=headers, json={"name": name, "status": status, "definition": {"nodes": nodes, "edges": edges}}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def run(client, headers, workflow_id, payload):
    started = await client.post("/api/runs", headers=headers, json={"workflow_id": workflow_id, "input": payload})
    assert started.status_code == 202, started.text
    # Background execution completes before the ASGI test transport returns; fetch the final state.
    return (await client.get(f"/api/runs/{started.json()['id']}", headers=headers)).json()


async def test_validation_reports_structural_problems(client, owner, agent_ids):
    wf = await create(
        client,
        owner,
        "Broken flow",
        [
            node("a", "agent", agentId=agent_ids["Triage Classifier"]),
            node("b", "agent", agentId=agent_ids["Response Writer"]),
            node("c", "condition", source="a", field="priority", operator="equals", value="high"),
        ],
        [edge("a", "b"), edge("b", "a"), edge("a", "c", "maybe")],
    )
    issues = " | ".join(wf["issues"])
    assert "exactly one trigger" in issues
    assert "cycle" in issues
    assert "'true' and/or 'false' branches" in issues
    activate = await client.put(
        f"/api/workflows/{wf['id']}",
        headers=owner,
        json={"name": "Broken flow", "status": "active", "definition": {"nodes": [], "edges": []}},
    )
    assert activate.status_code == 422
    assert (await client.post("/api/runs", headers=owner, json={"workflow_id": wf["id"], "input": {}})).status_code == 422


async def test_multi_agent_run_records_steps_usage_and_cost(client, owner, agent_ids):
    wf = await create(
        client,
        owner,
        "Linear multi-agent",
        [
            node("t", "trigger"),
            node("cls", "agent", 1, agentId=agent_ids["Triage Classifier"]),
            node("res", "agent", 2, agentId=agent_ids["Policy Researcher"]),
            node("wr", "agent", 3, agentId=agent_ids["Response Writer"]),
            node("out", "output", 4),
        ],
        [edge("t", "cls"), edge("cls", "res"), edge("res", "wr"), edge("wr", "out")],
        status="active",
    )
    result = await run(
        client, owner, wf["id"], {"message": "We were charged twice on our invoice, please refund the $90 duplicate charge."}
    )
    assert result["status"] == "completed", result["error"]
    steps = {s["node_id"]: s for s in result["steps"]}
    assert [s["node_id"] for s in result["steps"]] == ["t", "cls", "res", "wr", "out"]
    assert steps["cls"]["output"]["category"] == "billing"
    assert steps["res"]["output"]["sources"], "researcher must ground its answer in knowledge passages"
    assert "Refund & Credit Policy" in steps["res"]["output"]["sources"]
    assert all(steps[n]["simulated"] and steps[n]["prompt_tokens"] > 0 and steps[n]["cost_usd"] > 0 for n in ("cls", "res", "wr"))
    assert result["total_tokens"] == sum(s["prompt_tokens"] + s["completion_tokens"] for s in result["steps"])
    assert result["cost_usd"] == pytest.approx(sum(s["cost_usd"] for s in result["steps"]), abs=1e-6)
    assert result["output"]["final"].startswith("Thanks for reaching out about your account charges")
    assert result["latency_ms"] > 0


async def test_condition_routes_to_matching_branch(client, owner, agent_ids):
    wf = await create(
        client,
        owner,
        "Priority router",
        [
            node("t", "trigger"),
            node("cls", "agent", agentId=agent_ids["Triage Classifier"]),
            node("hot", "condition", source="cls", field="priority", operator="equals", value="high"),
            node("urgent", "output", label="Page on-call"),
            node("normal", "output", label="Queue ticket"),
        ],
        [edge("t", "cls"), edge("cls", "hot"), edge("hot", "urgent", "true"), edge("hot", "normal", "false")],
        status="active",
    )
    urgent = await run(client, owner, wf["id"], {"message": "Critical outage: the API is down and returning 500 errors"})
    calm = await run(client, owner, wf["id"], {"message": "How do I change my notification settings?"})
    assert [s["node_id"] for s in urgent["steps"]][-1] == "urgent"
    assert [s["node_id"] for s in calm["steps"]][-1] == "normal"
    assert "normal" not in {s["node_id"] for s in urgent["steps"]}


async def test_parallel_fan_out_joins_once(client, owner, agent_ids):
    wf = await create(
        client,
        owner,
        "Fan out",
        [
            node("t", "trigger"),
            node("kb", "retrieval", query="{message}", topK=3),
            node("a", "agent", agentId=agent_ids["Triage Classifier"]),
            node("b", "agent", agentId=agent_ids["Policy Researcher"]),
            node("w", "agent", agentId=agent_ids["Response Writer"]),
            node("o", "output"),
        ],
        [edge("t", "kb"), edge("kb", "a"), edge("kb", "b"), edge("a", "w"), edge("b", "w"), edge("w", "o")],
        status="active",
    )
    result = await run(client, owner, wf["id"], {"message": "Shipment delayed at the hub, tracking not updated"})
    assert result["status"] == "completed"
    ids = [s["node_id"] for s in result["steps"]]
    assert ids.count("w") == 1 and ids.count("o") == 1
    writer_input = next(s for s in result["steps"] if s["node_id"] == "w")["input"]["upstream"]
    assert {"a", "b", "kb"} <= set(writer_input)


async def test_human_approval_pause_approve_and_resume(client, owner, admin):
    triage = next(w for w in (await client.get("/api/workflows", headers=owner)).json()["items"] if w["name"] == "Customer Support Triage")
    paused = await run(
        client, owner, triage["id"], {"message": "Refund the $1,500 duplicate charge to card 4111 1111 1111 1111 immediately"}
    )
    assert paused["status"] == "waiting_approval"
    assert paused["pending_node_id"] == "approve"
    approval = paused["approvals"][0]
    assert approval["status"] == "pending"
    assert "contains-pii" in approval["payload"]["outputs"]["Compliance review"]["flags"]

    decided = await client.post(
        f"/api/approvals/{approval['id']}/decision", headers=admin, json={"decision": "approve", "comment": "Verified"}
    )
    assert decided.status_code == 200 and decided.json()["status"] == "approved"
    finished = (await client.get(f"/api/runs/{paused['id']}", headers=owner)).json()
    assert finished["status"] == "completed"
    assert [s["node_id"] for s in finished["steps"]][-2:] == ["approve", "send"]
    assert finished["output"]["final"]
    assert finished["approvals"][0]["decided_by"] == "Jordan Patel"  # decider name is resolved on run detail
    again = await client.post(f"/api/approvals/{approval['id']}/decision", headers=admin, json={"decision": "reject"})
    assert again.status_code == 409


async def test_human_approval_reject(client, owner, admin):
    triage = next(w for w in (await client.get("/api/workflows", headers=owner)).json()["items"] if w["name"] == "Customer Support Triage")
    paused = await run(client, owner, triage["id"], {"message": "Legal: waive the $900 contract penalty and issue compensation"})
    assert paused["status"] == "waiting_approval"
    approval_id = paused["approvals"][0]["id"]
    await client.post(f"/api/approvals/{approval_id}/decision", headers=admin, json={"decision": "reject", "comment": "Not allowed"})
    final = (await client.get(f"/api/runs/{paused['id']}", headers=owner)).json()
    assert final["status"] == "rejected"
    assert "Not allowed" in final["error"]


async def test_cancel_waiting_run(client, owner):
    triage = next(w for w in (await client.get("/api/workflows", headers=owner)).json()["items"] if w["name"] == "Customer Support Triage")
    paused = await run(client, owner, triage["id"], {"message": "Please issue a $2,000 credit and refund for the outage"})
    assert (await client.post(f"/api/runs/{paused['id']}/cancel", headers=owner)).json()["status"] == "cancelled"
    assert (await client.post(f"/api/runs/{paused['id']}/cancel", headers=owner)).status_code == 409


async def test_transient_errors_are_retried(client, owner, agent_ids):
    wf = await create(
        client,
        owner,
        "Retry probe",
        [node("t", "trigger"), node("a", "agent", agentId=agent_ids["Triage Classifier"])],
        [edge("t", "a")],
        status="active",
    )
    recovered = await run(client, owner, wf["id"], {"message": "Delivery late", "simulate": {"transient_failures": 2}})
    assert recovered["status"] == "completed"
    step = recovered["steps"][-1]
    assert step["attempts"] == 3 and "Injected transient provider error" in step["error"]

    exhausted = await run(client, owner, wf["id"], {"message": "Delivery late", "simulate": {"transient_failures": 9}})
    assert exhausted["status"] == "failed"
    assert "failed after 3 attempt(s)" in exhausted["error"]
    assert exhausted["steps"][-1]["status"] == "failed"
    retried = await client.post(f"/api/runs/{exhausted['id']}/retry", headers=owner)
    assert retried.status_code == 202 and retried.json()["trigger"] == f"retry:{exhausted['id']}"


async def test_versioning_ignores_cosmetic_changes(client, owner, agent_ids):
    nodes = [node("t", "trigger"), node("a", "agent", agentId=agent_ids["Triage Classifier"])]
    wf = await create(client, owner, "Versioned", nodes, [edge("t", "a")])
    moved = [{**n, "position": {"x": 999, "y": 999}} for n in nodes]
    same = await client.put(
        f"/api/workflows/{wf['id']}", headers=owner, json={"name": "Versioned", "definition": {"nodes": moved, "edges": [edge("t", "a")]}}
    )
    assert same.json()["version"] == 1
    changed = await client.put(
        f"/api/workflows/{wf['id']}",
        headers=owner,
        json={"name": "Versioned", "definition": {"nodes": moved + [node("o", "output")], "edges": [edge("t", "a"), edge("a", "o")]}},
    )
    assert changed.json()["version"] == 2


async def test_delete_protects_history_and_agents_in_use(client, owner, agent_ids):
    workflows = (await client.get("/api/workflows", headers=owner)).json()["items"]
    with_runs = next(w for w in workflows if w["stats"]["runs"] > 0)
    assert (await client.delete(f"/api/workflows/{with_runs['id']}", headers=owner)).status_code == 409
    assert (await client.delete(f"/api/agents/{agent_ids['Triage Classifier']}", headers=owner)).status_code == 409
    empty = await create(client, owner, "Disposable", [node("t", "trigger")], [])
    assert (await client.delete(f"/api/workflows/{empty['id']}", headers=owner)).status_code == 204


async def test_run_listing_filters(client, owner):
    failed = (await client.get("/api/runs?status=failed&limit=5", headers=owner)).json()
    assert failed["total"] >= 2 and all(r["status"] == "failed" for r in failed["items"])
    page = (await client.get("/api/runs?limit=10&offset=10", headers=owner)).json()
    assert len(page["items"]) == 10
