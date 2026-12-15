# RelayOps — Enterprise AI Agent & Workflow Automation Platform

RelayOps is a local-first workflow automation platform for teams that need auditable AI-assisted operations. It combines a visual workflow catalog, deterministic workflow execution, an agent-run endpoint, SQLite persistence, structured audit events, and a responsive operations console.

## What is implemented

- Workflow catalog with enable/disable state and step definitions.
- Agent run API with safe, deterministic tools (`classify`, `summarize`, `route`) and an explicit run trace.
- SQLite-backed runs, workflow definitions, and audit events.
- Input validation, bounded payloads, CORS policy, security headers, and request IDs.
- Responsive dashboard served by the same backend.
- Health/readiness endpoints, Docker image, Compose file, CI workflow, unit tests, and architecture documentation.

## Quick start

```bash
python3 app.py
```

Open http://localhost:8000. The API is available at http://localhost:8000/api/health.

```bash
curl -X POST http://localhost:8000/api/runs \
  -H 'content-type: application/json' \
  -d '{"workflow_id":"support-triage","input":{"message":"The checkout page returns a 500 error"}}'
```

## Docker

```bash
docker compose up --build
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Product boundaries

This portfolio implementation intentionally uses deterministic local agent tools rather than a paid LLM provider. The provider boundary is isolated in `AgentEngine`, so an OpenAI-compatible or AWS Bedrock adapter can be added without changing workflow storage, auditability, or the UI. No cloud resources or external credentials are required.

See [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md), and [UPWORK_PORTFOLIO.md](UPWORK_PORTFOLIO.md).
