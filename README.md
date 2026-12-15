# RelayOps — Enterprise AI Agent & Workflow Automation Platform

RelayOps is a multi-tenant control plane for AI agent workflows. Teams design multi-agent flows on a drag-and-drop canvas, ground agents in their own documents (RAG on pgvector), route risky outputs to a human approver, and see the tokens, cost, latency and outcome of every step.

It runs end to end **without paid API keys**: a deterministic provider simulator executes real workflow runs, and every simulated run is labelled as such in the UI and API. Add an Anthropic or OpenAI key and the same workflows call the live models.

![Operations dashboard](docs/screenshots/01-dashboard.png)

| Workflow builder | Execution trace |
|---|---|
| ![Builder](docs/screenshots/02-workflow-builder.png) | ![Trace](docs/screenshots/03-execution-trace.png) |
| **Human approval queue** | **Analytics** |
| ![Approvals](docs/screenshots/04-approvals.png) | ![Analytics](docs/screenshots/05-analytics.png) |

| Knowledge retrieval | Workflow builder · dark mode |
|---|---|
| ![Ranked policy passages](docs/screenshots/07-knowledge-base.png) | ![Incident briefing graph](docs/screenshots/10-builder-dark.png) |

[All 11 screenshots](docs/screenshots) · [Architecture](ARCHITECTURE.md) · [Verification report](FINAL_AUDIT_REPORT.md) · [Security notes](SECURITY.md)

**Local portfolio demo.** The verified deployment used simulated responses and local embeddings. Live provider calls were not tested. Review unresolved container findings before considering a public deployment.

## Features

| Area | What it does |
|---|---|
| **Workflow builder** | React Flow canvas with drag-and-drop steps: trigger, AI agent, knowledge search, condition (true/false branches), human approval and output. Server-side validation covers a single trigger, cycles, unreachable steps, missing branches, and disabled or foreign agents. Version increments when the graph changes, and there's a dirty-state guard. |
| **Multi-agent orchestration** | Saved graphs compile to a **LangGraph** `StateGraph`. Independent branches fan out in parallel and join, and conditions route on upstream agent output. Each agent step retries transient provider errors with exponential backoff up to its own limit and timeout. |
| **Agents** | Per-agent provider and model, system prompt, capability (classifier, researcher, writer, reviewer, general), knowledge access with top-k, max tokens, retries and timeout. Usage stats come from recorded calls. |
| **LLM providers** | Official `anthropic` SDK (Claude Opus/Sonnet/Haiku 5.5, refusal-aware, with server-side fallbacks) and `openai` SDK (Responses API). `RELAYOPS_LLM_MODE=auto` uses live models when a key is present and the simulator otherwise. |
| **RAG knowledge base** | Upload PDF, TXT, MD, CSV or JSON, or paste text. Content is chunked with LangChain's recursive splitter, embedded (OpenAI `text-embedding-3-small`, or a local feature-hashing embedder offline), and stored in **pgvector** with an HNSW cosine index. A retrieval tester shows exactly what agents will see. |
| **Human-in-the-loop** | Approval steps pause the run and checkpoint its state. The reviewer sees the request, the proposed output and the reviewer agent's risk flags. Approving resumes from the checkpoint; rejecting ends the run. Decisions are atomic, so concurrent reviewers can't both win. |
| **Execution monitoring** | Live run status with polling. Per-step input, output, retries, tokens, cost and latency. The graph is highlighted by step status. You can retry, cancel or re-run. |
| **Analytics** | Runs per day by outcome, success rate, tokens, spend, p50/p95 latency, cost by model and spend against the monthly budget. All of it is computed from execution records, with a data-table view for every chart. |
| **Multi-tenancy & RBAC** | Every row is scoped to an organization. JWTs are bound to the org, and roles are **owner, admin, builder, viewer**, enforced by the API on every request. Cross-tenant access returns 404. |
| **Audit log** | Sign-ins, membership and role changes, agent, workflow and knowledge edits, runs and approval decisions, each with actor, IP and request ID. |
| **Ops** | Structured JSON logs (structlog), request IDs, liveness and readiness probes (database, pgvector, Redis), security headers and CSP, login rate limiting, and startup recovery of interrupted runs. |

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI["React 19 + TypeScript console<br/>Vite · Tailwind · React Flow · Recharts"]
  end
  subgraph web["web container (nginx, non-root)"]
    NG["Static SPA + CSP<br/>/api proxy"]
  end
  subgraph api["api container (FastAPI, non-root)"]
    R["REST routers<br/>JWT + RBAC + tenant scoping"]
    O["Orchestrator<br/>LangGraph StateGraph"]
    P["Provider layer<br/>Anthropic · OpenAI · simulator"]
    G["RAG<br/>splitter · embeddings"]
    A["Audit + structured logs"]
  end
  PG[("PostgreSQL 16<br/>+ pgvector (HNSW)")]
  RD[("Redis 7<br/>rate limits · cache · run events")]
  LLM["Anthropic / OpenAI APIs<br/>(optional)"]

  UI --> NG --> R
  R --> O --> P --> LLM
  O --> G --> PG
  R --> PG
  R --> RD
  O --> A --> PG
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the execution model, data model and design decisions.

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 (async) · Alembic · PostgreSQL 16 + pgvector · Redis 7 · LangGraph · LangChain text splitters · Anthropic & OpenAI SDKs · React 19 · TypeScript · Vite · Tailwind CSS v4 · React Flow · Recharts · Docker Compose · GitHub Actions · pytest · Vitest · Playwright.

## Quick start (Docker)

Requires access to this private repository, Git, Bash, OpenSSL and Docker with Compose v2 or newer (Docker Desktop, or Colima on macOS; see [below](#docker-on-macos-without-admin-rights)). Start at the bootstrap step if already in the repository.

```bash
git clone https://github.com/amintg85/enterprise-ai-agent-platform.git
cd enterprise-ai-agent-platform
./scripts/bootstrap-env.sh            # creates .env with random secrets (chmod 600, never overwrites)
RELAYOPS_LLM_MODE=demo docker compose up -d --build --wait
docker compose ps
```

| URL | What |
|---|---|
| http://localhost:8080 | Console |
| http://localhost:8080/docs | Interactive API docs (Swagger UI; use **Authorize** with a demo account) |
| http://localhost:8080/api/health/ready | Readiness: database, pgvector, Redis |

All ports bind to `127.0.0.1` only. The API container runs `alembic upgrade head` before it starts.

### Demo accounts

On first start, the demo workspace **Meridian Freight** (a fictional company) is seeded by running about 60 real workflow executions through the engine in simulated-provider mode and spreading them over the previous 14 days. Some runs fail on purpose after retries, and three wait in the approval queue. Password for every account: `RelayOps-demo-2026`.

| Email | Role | Can |
|---|---|---|
| `demo@relayops.dev` | Owner | everything |
| `admin@relayops.dev` | Admin | everything except granting or changing the owner role |
| `builder@relayops.dev` | Builder | build agents, workflows and knowledge; run workflows |
| `viewer@relayops.dev` | Viewer | read-only |
| `owner@halcyon.example` | Owner of a second tenant | used to demonstrate tenant isolation |

**A 3-minute tour:**
1. Open **Workflows → Customer Support Triage → Test run** with a refund request over $500.
2. Watch the run pause at **Supervisor sign-off**, then approve it under **Approvals**. The run resumes and finishes.
3. Open the run's execution trace to see per-step tokens, cost and latency.
4. Sign in as the viewer and notice that every write action is gone.

To turn the seed off, set `RELAYOPS_SEED_DEMO_DATA=false`; production mode refuses to start with it on.

### Live LLM calls

Put `RELAYOPS_ANTHROPIC_API_KEY` and/or `RELAYOPS_OPENAI_API_KEY` in `.env` and run `docker compose up -d`. Agents whose provider has a key will call the real model; the others keep simulating. **Settings → Providers** shows which mode each provider is in. Set `RELAYOPS_LLM_MODE=demo` to force the simulator even when keys are present.

## Local development

Prerequisites: Python 3.12, Node 22+, and Docker for Postgres and Redis (or none at all: the backend falls back to SQLite and an in-memory cache).

```bash
# Postgres + Redis only
./scripts/bootstrap-env.sh
docker compose up -d postgres redis

# Backend (http://127.0.0.1:8000, docs at /docs)
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -e ".[test]"
set -a; source ../.env; set +a
export RELAYOPS_DATABASE_URL="postgresql+asyncpg://relayops:${POSTGRES_PASSWORD}@localhost:5433/relayops"
export RELAYOPS_REDIS_URL="redis://:${REDIS_PASSWORD}@localhost:6380/0"
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000

# Frontend (http://127.0.0.1:5173, proxies /api to :8000)
cd frontend
npm ci
npm run dev
```

With no `RELAYOPS_DATABASE_URL`, the backend uses `sqlite+aiosqlite:///./relayops.db` and creates the schema itself. That is handy for a quick look, but pgvector search and Redis-backed rate limits need the Docker services.

## Testing

| Suite | Command | Result (Dec 14, 2026) |
|---|---|---|
| Backend unit + API (SQLite) | `cd backend && .venv/bin/pytest -q` | 52 passed, 1 skipped (Postgres-only test) |
| Backend integration (Postgres + pgvector + Redis) | `RELAYOPS_TEST_DATABASE_URL=… RELAYOPS_TEST_REDIS_URL=… .venv/bin/pytest -q --cov=app` | 53 passed, 82% line coverage |
| Migrations | `alembic upgrade head && alembic downgrade base && alembic upgrade head && alembic check` | clean, no drift |
| Lint / format | `ruff check . && ruff format --check .` | clean |
| Frontend unit (Vitest) | `cd frontend && npm test` | 18 passed |
| Typecheck + production build | `npm run typecheck && npm run build` | clean |
| End-to-end (Playwright, Chromium) | `npx playwright test --project=chromium` | 9 passed, against both the Vite dev stack and the Docker Compose stack (`E2E_BASE_URL=http://localhost:8080`) |
| Dependency audit | `pip-audit --skip-editable`, `npm audit` | No known findings in audited dependencies; [container results and scope](FINAL_AUDIT_REPORT.md) |

**Create a disposable database first.** The integration fixture drops application tables. Never use the demo or a shared database. Point the integration variables at isolated services, for example `postgresql+asyncpg://relayops:<pw>@localhost:5433/relayops_test` and `redis://:<pw>@localhost:6380/1`.

**What the tests cover:**
- **Auth:** login, per-IP/email rate limiting, forged and expired tokens, password rules.
- **RBAC:** every role against every write endpoint.
- **Tenant isolation:** a second organization probing every resource by ID.
- **Workflow engine:** validation, branching, parallel fan-out and join, retries with injected transient failures, approval resume and reject, cancel, versioning.
- **RAG:** ingestion, upload type and size checks, ranking, pgvector on Postgres.
- **Other:** analytics math, provider adapters (mocked SDK clients) and refusal handling.

E2E covers every page rendering without console errors, a full approval run, drag-and-drop workflow building, viewer read-only mode, the theme toggle and cross-tenant 404s.

From the frontend directory, use `E2E_BASE_URL=http://localhost:8080 npx playwright test --project=screenshots` against a freshly seeded demo before running the mutating browser tests. Use `docker-compose` on standalone installations. API_HOST_PORT and WEB_HOST_PORT override 8000 and 8080.

## API

The OpenAPI schema is served at `/openapi.json`, with Swagger UI at `/docs`. All endpoints except health and auth require `Authorization: Bearer <JWT>`.

| Group | Endpoints |
|---|---|
| Auth | `POST /api/auth/login`, `POST /api/auth/token` (OAuth2 form), `POST /api/auth/register`, `GET /api/auth/me` |
| Organization | `GET/PATCH /api/org`, `GET/POST /api/org/members`, `PATCH /api/org/members/{id}` |
| Agents | `GET /api/agents/catalog`, `GET/POST /api/agents`, `GET/PUT/DELETE /api/agents/{id}` |
| Workflows | `GET/POST /api/workflows`, `GET/PUT/DELETE /api/workflows/{id}`, `POST …/{id}/validate`, `POST …/{id}/duplicate` |
| Runs | `POST /api/runs` (202, executes in the background), `GET /api/runs?status=&workflow_id=&offset=&limit=`, `GET /api/runs/{id}`, `POST …/{id}/retry`, `POST …/{id}/cancel` |
| Approvals | `GET /api/approvals?status=`, `POST /api/approvals/{id}/decision` |
| Knowledge | `GET/POST /api/knowledge/documents`, `POST /api/knowledge/upload`, `GET …/documents/{id}/chunks`, `DELETE …/documents/{id}`, `POST /api/knowledge/search` |
| Analytics & ops | `GET /api/analytics/overview?days=`, `GET /api/audit`, `GET /api/system/providers`, `GET /api/health`, `GET /api/health/ready` |

```bash
TOKEN=$(curl -s localhost:8080/api/auth/login -H 'content-type: application/json' \
  -d '{"email":"demo@relayops.dev","password":"RelayOps-demo-2026"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s localhost:8080/api/runs -H "authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"workflow_id":1,"input":{"message":"Customer was double-charged $90 on INV-1182"}}'
```

## Configuration

All settings are environment variables with the `RELAYOPS_` prefix; see [.env.example](.env.example). The important ones:

| Variable | Default | Notes |
|---|---|---|
| `RELAYOPS_SECRET_KEY` | — | JWT signing key. Production refuses defaults and keys shorter than 32 characters. |
| `RELAYOPS_DATABASE_URL` | SQLite file | `postgresql+asyncpg://…` for Postgres |
| `RELAYOPS_REDIS_URL` | unset | Optional. Without it, rate limits and cache are in-process. |
| `RELAYOPS_LLM_MODE` | `auto` | `auto`, `demo` or `live` |
| `RELAYOPS_ANTHROPIC_API_KEY`, `RELAYOPS_OPENAI_API_KEY` | unset | Enable live providers |
| `RELAYOPS_MODEL_PRICING_JSON` | built-in table | Override USD per 1M tokens: `{"model": [input, output]}` |
| `RELAYOPS_SEED_DEMO_DATA` | `true` | Must be `false` when `RELAYOPS_ENVIRONMENT=production` |
| `RELAYOPS_CORS_ORIGINS` | localhost | Comma-separated |

## Docker on macOS without admin rights

Docker Desktop installs a privileged helper, so it needs an administrator password. This project was built and verified with **Colima** instead, which needs no admin rights:

```bash
brew install colima docker docker-compose
colima start --cpu 4 --memory 6 --disk 40
docker-compose up -d --build --wait     # standalone binary; `docker compose` works once the plugin is linked
```

To use Docker Desktop instead (admin required): download *Docker Desktop for Mac (Apple silicon)* from docker.com, drag it to Applications, launch it and approve the privileged-helper prompt with an admin password. Then run `docker context use desktop-linux`. No project changes are needed.

## Project layout

```
backend/    FastAPI app (app/), Alembic migrations, pytest suites, Dockerfile
frontend/   React console (src/), Vitest + Playwright tests (e2e/), nginx.conf, Dockerfile
docs/       Screenshots
scripts/    bootstrap-env.sh
legacy/     The original single-file prototype, kept for reference
```

## Security

See [SECURITY.md](SECURITY.md) for the threat model, controls and known limitations.

## License

Portfolio project. All demo companies, people and data are fictional.
