# RelayOps architecture

## Runtime topology

```mermaid
flowchart TB
  B[Browser] -->|HTTPS in production| W["web: nginx stable Alpine<br/>SPA, CSP, /api reverse proxy"]
  W -->|/api, /docs, /openapi.json| A["api: FastAPI + uvicorn<br/>uid 10001"]
  A --> P[("postgres: PostgreSQL 16 + pgvector")]
  A --> R[("redis: Redis 7, password-protected")]
  A -.->|optional| L["Anthropic / OpenAI"]
```

Compose binds every port to `127.0.0.1`. Health checks gate startup in order: postgres and redis, then api (`/api/health/ready`), then web (`/healthz`). The API applies Alembic migrations before serving.

## Example: support ticket with approval

```mermaid
flowchart LR
  T[Ticket] --> C[Classify] --> K[Retrieve policy] --> D[Draft] --> V[Review]
  V --> G{Sign-off required?}
  G -->|Yes| H[Persist pending approval]
  H -->|Approved| O[Return output]
  H -->|Rejected| X[Stop]
  G -->|No| O
```

The demo returns an output record. It does not deliver email or issue a refund.

## Backend modules (`backend/app`)

| Module | Responsibility |
|---|---|
| `config.py` | Typed settings (`RELAYOPS_*`), with production guards for the secret key and demo seed |
| `db.py`, `coltypes.py` | Async engine and session; `UTCDateTime` and `Embedding` column types (pgvector on Postgres, JSON on SQLite) |
| `models.py` | Organization, User, Agent, Workflow, Run, RunStep, Approval, Document, DocumentChunk, AuditEvent |
| `security.py` | bcrypt hashing, PyJWT issue and verify (`iss=relayops`, org-bound), `require(permission)` RBAC dependency |
| `orchestrator.py` | Graph validation, LangGraph compilation, node execution, retries, approvals and resume, run finalisation |
| `providers.py` | Anthropic and OpenAI adapters, pricing, deterministic simulator |
| `rag.py` | Chunking, embeddings, ingestion, similarity search |
| `cache.py` | Redis client with in-memory fallback: rate limits, analytics cache, run events |
| `audit.py`, `request_context.py` | Audit records carrying actor, IP and request ID from context variables |
| `routers/*` | REST API, one router per resource |
| `seed.py` | Demo tenant, built by running the real engine |

## Execution model

1. `POST /api/runs` validates the saved graph, creates a `Run` (status `queued`) and returns **202**. Execution continues in a FastAPI background task.
2. `compile_graph` turns the definition into a LangGraph `StateGraph`:
   - **State.** The state holds `outputs`, `passages`, `branches` and `order`, with merge reducers, so parallel branches can write concurrently.
   - **Joins.** A node with several parents waits until all of its active parents finish. Branches that a condition skipped don't count.
   - **Conditions.** A condition node evaluates `source.field operator value` against an upstream agent's structured output. It routes along the edge whose `sourceHandle` is `true` or `false`.
3. **Agent nodes.** Each agent node composes its prompt from:
   - the system prompt;
   - a capability-specific JSON output contract;
   - the run input;
   - upstream outputs;
   - retrieved passages, when the agent has knowledge access.

   It then calls the provider. Retryable errors (rate limits, 5xx, timeouts) back off exponentially up to the agent's `max_retries`. A refusal is not retried. Every attempt is recorded on a `RunStep` with tokens, cost and latency.
4. **Approval nodes** checkpoint the flow state into `Run.state`, create an `Approval`, and end the graph with status `waiting_approval`. When the approval is decided:
   - **Approve:** the run is atomically moved back to `queued`, and the graph recompiles with the approval node's successors as entry points.
   - **Reject:** the run ends as `rejected`.
5. `_finalize` builds the run output: the final text, the artifacts from each step, and the path taken. It also rolls step usage up into the run totals.
6. At startup, runs left `queued` or `running` by a crash are marked failed, so nothing hangs forever.

Failure injection for tests and demos: an input of `{"simulate": {"transient_failures": N}}` makes the first N provider calls of each agent fail with a retryable error.

## Providers

| Mode | Behaviour |
|---|---|
| `auto` (default) | Calls the live provider when its key is configured; otherwise simulates |
| `demo` | Always simulates. No network, no cost. |
| `live` | Requires keys; a missing key fails the step |

**Anthropic.** The adapter uses the official SDK and defaults to `claude-opus-5-5`. On Opus and Sonnet 5.5 it opts into server-side refusal fallbacks (`server-side-fallback-2026-07-01`, `fallbacks="default"`) and treats `stop_reason == "refusal"` as non-retryable.

**OpenAI.** The adapter uses the Responses API.

**Simulator.** It is deterministic for a given input and produces capability-shaped JSON (classification, cited research, drafts, reviews with risk flags). Its token counts are estimated from prompt length, and costs are priced at the configured model's list rate, so the analytics behave like production. Simulated runs carry `simulated=true` everywhere.

## RAG

- **Splitting.** `RecursiveCharacterTextSplitter` makes chunks of up to 900 characters with 120-character overlap, splitting on `## ` headings first, then paragraphs, lines and sentences.
- **Embeddings.** OpenAI `text-embedding-3-small` truncated to 384 dimensions when a key is present. Otherwise `local-hash-v1`: signed feature hashing of unigrams and bigrams, L2-normalised. That gives real lexical-semantic ranking offline.
- **Storage.** `document_chunks.embedding` is a `vector(384)` with an HNSW `vector_cosine_ops` index. A search compares only chunks produced by the same embedder, so switching embedders never mixes vector spaces.
- **Search.** Postgres orders by `embedding <=> :query`. SQLite (tests and dev) ranks cosine similarity in Python.

## Data model

```mermaid
erDiagram
  ORGANIZATION ||--o{ USER : has
  ORGANIZATION ||--o{ AGENT : owns
  ORGANIZATION ||--o{ WORKFLOW : owns
  ORGANIZATION ||--o{ DOCUMENT : owns
  ORGANIZATION ||--o{ AUDIT_EVENT : records
  WORKFLOW ||--o{ RUN : executes
  RUN ||--o{ RUN_STEP : traces
  RUN ||--o{ APPROVAL : pauses_for
  AGENT ||--o{ RUN_STEP : called_in
  DOCUMENT ||--o{ DOCUMENT_CHUNK : split_into
```

Every tenant-owned table carries `organization_id` (indexed, `ON DELETE CASCADE`). Each query filters by the caller's organization. Lookups by ID that cross a tenant return 404 rather than 403, so IDs can't be enumerated.

## Frontend (`frontend/src`)

- **Routing and data.** The pages are lazy-loaded routes. `useApi` handles fetching, polling (for live runs) and reload.
- **Auth and errors.** The API client attaches the JWT and turns a 401 into a global sign-out.
- **Theming.** Light and dark themes come from CSS variable tokens. A same-origin pre-paint script avoids a theme flash and keeps the CSP free of inline scripts.
- **Charts.** They use a colorblind-validated blue/orange palette, and each one has a data-table alternative.
- **Builder.** It reuses the same `toFlow`/`fromFlow` mapping as the read-only execution graph, so what you build is exactly what the trace shows.

## Design decisions

- **LangGraph over a hand-rolled DAG runner.** It gives fan-out and fan-in, conditional edges and reducer-based state, and the engine only adds persistence, approvals and retries around it.
- **Background tasks, not a queue.** That keeps the deployment to four containers. The run lifecycle (`queued` → `running` → terminal) and startup recovery are already shaped for moving execution to a worker (RQ, Arq or Celery on the existing Redis) without API changes.
- **The demo seed runs the real engine.** The dashboard numbers are therefore genuine outputs of the system, not fixtures, and the UI labels them simulated.
- **SQLite fallback.** The full test suite runs in about 9 s with no services, and CI runs it again on Postgres and Redis.
