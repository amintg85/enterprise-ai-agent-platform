"""Role-based access control and multi-tenant isolation."""

import secrets

MEMBER_PASSWORD = "Aa1-" + secrets.token_urlsafe(20)

AGENT = {"name": "RBAC Probe Agent", "capability": "general", "provider": "anthropic", "model": "claude-haiku-5-5"}


async def test_viewer_is_read_only(client, viewer):
    assert (await client.get("/api/agents", headers=viewer)).status_code == 200
    assert (await client.post("/api/agents", headers=viewer, json=AGENT)).status_code == 403
    assert (await client.post("/api/workflows", headers=viewer, json={"name": "Nope"})).status_code == 403
    assert (await client.post("/api/knowledge/documents", headers=viewer, json={"title": "x" * 3, "content": "y" * 40})).status_code == 403
    assert (await client.get("/api/audit", headers=viewer)).status_code == 403
    workflows = (await client.get("/api/workflows", headers=viewer)).json()["items"]
    assert (
        await client.post("/api/runs", headers=viewer, json={"workflow_id": workflows[0]["id"], "input": {"message": "hi"}})
    ).status_code == 403


async def test_builder_can_build_but_not_administer(client, builder):
    created = await client.post("/api/agents", headers=builder, json=AGENT)
    assert created.status_code == 201
    assert (
        await client.post(
            "/api/org/members",
            headers=builder,
            json={"email": "x@relayops.dev", "name": "X Person", "role": "viewer", "password": MEMBER_PASSWORD},
        )
    ).status_code == 403
    assert (await client.patch("/api/org", headers=builder, json={"name": "Hijacked"})).status_code == 403
    pending = (await client.get("/api/approvals", headers=builder)).json()["items"]
    assert pending, "demo seed leaves pending approvals"
    assert (
        await client.post(f"/api/approvals/{pending[0]['id']}/decision", headers=builder, json={"decision": "approve"})
    ).status_code == 403
    assert (await client.delete(f"/api/agents/{created.json()['id']}", headers=builder)).status_code == 204


async def test_admin_manages_members_with_owner_safeguards(client, admin, owner):
    created = await client.post(
        "/api/org/members",
        headers=admin,
        json={"email": "analyst@relayops.dev", "name": "New Analyst", "role": "viewer", "password": MEMBER_PASSWORD},
    )
    assert created.status_code == 201
    member_id = created.json()["id"]
    assert (await client.patch(f"/api/org/members/{member_id}", headers=admin, json={"role": "builder"})).json()["role"] == "builder"
    # Admins cannot mint owners or modify owners.
    assert (await client.patch(f"/api/org/members/{member_id}", headers=admin, json={"role": "owner"})).status_code == 403
    members = (await client.get("/api/org/members", headers=admin)).json()
    owner_id = next(m["id"] for m in members if m["role"] == "owner")
    assert (await client.patch(f"/api/org/members/{owner_id}", headers=admin, json={"role": "viewer"})).status_code == 403
    # Owners cannot change their own role (and therefore cannot remove the last owner).
    assert (await client.patch(f"/api/org/members/{owner_id}", headers=owner, json={"role": "admin"})).status_code == 400
    # Deactivated members can no longer sign in.
    assert (await client.patch(f"/api/org/members/{member_id}", headers=admin, json={"is_active": False})).status_code == 200
    login = await client.post("/api/auth/login", json={"email": "analyst@relayops.dev", "password": MEMBER_PASSWORD})
    assert login.status_code == 401


async def test_tenants_cannot_see_each_others_data(client, owner, other_tenant):
    mine = {k: (await client.get(f"/api/{k}", headers=owner)).json()["items"] for k in ("agents", "workflows", "runs")}
    theirs = {k: (await client.get(f"/api/{k}", headers=other_tenant)).json()["items"] for k in ("agents", "workflows", "runs")}
    assert {a["name"] for a in theirs["agents"]} == {"Clinical Intake Classifier"}
    assert theirs["workflows"] == [] and theirs["runs"] == []
    assert not {a["id"] for a in mine["agents"]} & {a["id"] for a in theirs["agents"]}

    agent_id, workflow_id, run_id = mine["agents"][0]["id"], mine["workflows"][0]["id"], mine["runs"][0]["id"]
    for path in (f"/api/agents/{agent_id}", f"/api/workflows/{workflow_id}", f"/api/runs/{run_id}"):
        assert (await client.get(path, headers=other_tenant)).status_code == 404, path
    assert (await client.put(f"/api/agents/{agent_id}", headers=other_tenant, json=AGENT)).status_code == 404
    assert (
        await client.post("/api/runs", headers=other_tenant, json={"workflow_id": workflow_id, "input": {"message": "x"}})
    ).status_code == 404
    assert (await client.post(f"/api/runs/{run_id}/retry", headers=other_tenant)).status_code == 404


async def test_tenant_isolation_for_knowledge_and_approvals(client, owner, other_tenant):
    their_docs = (await client.get("/api/knowledge/documents", headers=other_tenant)).json()["items"]
    assert [d["title"] for d in their_docs] == ["Halcyon Patient Intake Policy"]
    results = (await client.post("/api/knowledge/search", headers=other_tenant, json={"query": "refund approval threshold"})).json()[
        "results"
    ]
    assert all(r["document"] == "Halcyon Patient Intake Policy" for r in results)
    my_docs = (await client.get("/api/knowledge/documents", headers=owner)).json()["items"]
    assert (await client.get(f"/api/knowledge/documents/{my_docs[0]['id']}/chunks", headers=other_tenant)).status_code == 404
    assert (await client.delete(f"/api/knowledge/documents/{my_docs[0]['id']}", headers=other_tenant)).status_code == 404

    pending = (await client.get("/api/approvals", headers=owner)).json()["items"]
    assert (await client.get("/api/approvals", headers=other_tenant)).json()["items"] == []
    assert (
        await client.post(f"/api/approvals/{pending[0]['id']}/decision", headers=other_tenant, json={"decision": "approve"})
    ).status_code == 404
    assert all(e["summary"] for e in (await client.get("/api/audit", headers=other_tenant)).json()["items"])


async def test_cross_tenant_agent_reference_is_not_runnable(client, owner, other_tenant):
    foreign_agent = (await client.get("/api/agents", headers=other_tenant)).json()["items"][0]["id"]
    definition = {
        "nodes": [
            {"id": "t", "type": "trigger", "position": {"x": 0, "y": 0}, "data": {"label": "Start"}},
            {"id": "a", "type": "agent", "position": {"x": 200, "y": 0}, "data": {"label": "Borrowed", "agentId": foreign_agent}},
        ],
        "edges": [{"id": "e", "source": "t", "target": "a"}],
    }
    created = await client.post("/api/workflows", headers=owner, json={"name": "Borrow foreign agent", "definition": definition})
    assert created.status_code == 201
    assert any("must select an agent from this workspace" in issue for issue in created.json()["issues"])
    run = await client.post("/api/runs", headers=owner, json={"workflow_id": created.json()["id"], "input": {"message": "hi"}})
    assert run.status_code == 422
