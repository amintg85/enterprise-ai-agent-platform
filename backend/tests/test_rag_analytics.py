import pytest
from conftest import IS_POSTGRES


async def test_search_ranks_relevant_policy_first(client, owner):
    response = await client.post(
        "/api/knowledge/search", headers=owner, json={"query": "approval needed for refunds over 500 dollars", "top_k": 3}
    )
    results = response.json()["results"]
    assert results[0]["document"] == "Refund & Credit Policy"
    assert results[0]["score"] >= results[-1]["score"]
    incident = (
        await client.post("/api/knowledge/search", headers=owner, json={"query": "on-call engineers rollback during an incident"})
    ).json()
    assert incident["results"][0]["document"] == "Incident Response Runbook"


async def test_ingest_text_chunk_and_delete(client, builder):
    body = (
        "## Section A\n"
        + "Carriers must scan pallets at every cross-dock. " * 40
        + "\n\n## Section B\n"
        + "Cold chain loads need temperature logs. " * 40
    )
    created = await client.post("/api/knowledge/documents", headers=builder, json={"title": "Cross-dock handbook", "content": body})
    assert created.status_code == 201
    doc = created.json()
    assert doc["chunk_count"] >= 3 and doc["embedding_model"] == "local-hash-v1"
    chunks = (await client.get(f"/api/knowledge/documents/{doc['id']}/chunks", headers=builder)).json()["chunks"]
    assert len(chunks) == doc["chunk_count"]
    hit = (await client.post("/api/knowledge/search", headers=builder, json={"query": "temperature logs for cold chain"})).json()[
        "results"
    ][0]
    assert hit["document"] == "Cross-dock handbook"
    assert (await client.delete(f"/api/knowledge/documents/{doc['id']}", headers=builder)).status_code == 204
    after = (await client.post("/api/knowledge/search", headers=builder, json={"query": "temperature logs for cold chain"})).json()[
        "results"
    ]
    assert all(r["document"] != "Cross-dock handbook" for r in after)


async def test_upload_validates_file_types(client, builder):
    ok = await client.post(
        "/api/knowledge/upload",
        headers=builder,
        files={
            "file": ("returns.md", b"# Returns\nItems can be returned within 14 days with the original packaging intact.", "text/markdown")
        },
    )
    assert ok.status_code == 201 and ok.json()["title"] == "returns"
    bad = await client.post(
        "/api/knowledge/upload", headers=builder, files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")}
    )
    assert bad.status_code == 415
    binary = await client.post("/api/knowledge/upload", headers=builder, files={"file": ("notes.txt", b"\xff\xfe\xfa", "text/plain")})
    assert binary.status_code == 422


async def test_analytics_is_derived_from_real_runs(client, owner):
    overview = (await client.get("/api/analytics/overview?days=14", headers=owner)).json()
    runs = (await client.get("/api/runs?limit=1", headers=owner)).json()
    totals = overview["totals"]
    assert totals["runs"] == runs["total"]
    assert sum(day["runs"] for day in overview["series"]) == totals["runs"]
    assert len(overview["series"]) == 14
    assert totals["tokens"] > 0 and totals["cost_usd"] > 0
    assert totals["p95_latency_ms"] >= totals["p50_latency_ms"] > 0
    assert totals["simulated_runs"] > 0
    assert {a["name"] for a in overview["agents"]} >= {"Triage Classifier", "Response Writer"}
    assert overview["inventory"]["pending_approvals"] >= 1
    assert overview["activity"]


async def test_audit_log_records_actions(client, owner):
    events = (await client.get("/api/audit?limit=200", headers=owner)).json()
    actions = {e["action"] for e in events["items"]}
    assert {"auth.login", "run.started", "run.completed"} <= actions
    approvals = (await client.get("/api/audit?action=approval", headers=owner)).json()["items"]
    assert all(e["action"].startswith("approval") for e in approvals)


async def test_agent_catalog_and_crud(client, owner):
    catalog = (await client.get("/api/agents/catalog", headers=owner)).json()
    assert "claude-opus-5-5" in [m["id"] for m in catalog["models"]["anthropic"]]
    assert catalog["providers"]["anthropic"]["simulated"] is True
    created = await client.post(
        "/api/agents",
        headers=owner,
        json={
            "name": "Escalation Writer",
            "capability": "writer",
            "provider": "anthropic",
            "model": "claude-sonnet-5-5",
            "use_knowledge": True,
        },
    )
    assert created.status_code == 201
    dup = await client.post("/api/agents", headers=owner, json={"name": "Escalation Writer"})
    assert dup.status_code == 409
    agent = created.json()
    updated = await client.put(
        f"/api/agents/{agent['id']}",
        headers=owner,
        json={
            **{
                k: agent[k]
                for k in (
                    "name",
                    "description",
                    "capability",
                    "provider",
                    "model",
                    "system_prompt",
                    "use_knowledge",
                    "knowledge_top_k",
                    "max_tokens",
                    "max_retries",
                    "timeout_seconds",
                )
            },
            "enabled": False,
        },
    )
    assert updated.json()["enabled"] is False
    invalid = await client.post("/api/agents", headers=owner, json={"name": "Bad", "model": "rm -rf /"})
    assert invalid.status_code == 422


@pytest.mark.skipif(not IS_POSTGRES, reason="PostgreSQL + pgvector integration test")
async def test_pgvector_and_redis_are_live(client):
    ready = (await client.get("/api/health/ready")).json()["checks"]
    assert ready["database"] == "ok (postgresql)"
    assert ready["pgvector"].startswith("ok")
    assert ready["redis"] == "ok"
