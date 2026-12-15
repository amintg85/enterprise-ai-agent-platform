# RelayOps | Portfolio verification — 14 December 2026

**Decision:** Suitable for a local, simulated Upwork demonstration. Source is prepared for review, not published. Do not expose the demo or claim production security: the database image has two critical scanner findings.

## Deployment and persistence

Started a separate Compose project, relayopsaudit, with fresh named volumes and cached build layers using standalone docker-compose 5.8.1. The original stack and volumes were not used for testing. Both provider keys were blank, mode demo, embeddings local-hash-v1. Console http://127.0.0.1:18080, API http://127.0.0.1:18000, PostgreSQL 15433, Redis 16380. Default ports remain unchanged. All four services reported healthy; /api/health/ready via nginx confirmed PostgreSQL 16.16, pgvector 1.0.0 and Redis 7.4.12 connectivity. /docs returned 200.

- PostgreSQL: ran Alembic upgrade, downgrade to base, re-upgrade and check on audit_migrations only. No operations detected. Alembic could not infer the embedding type during comparison; separately confirmed vector(384) and the HNSW vector_cosine_ops index via PostgreSQL catalogs. Running API reported 0001 (head).
- Restarted all four audit containers. Before and after: workflow 4 named E2E flow 1797307538956, 61 runs with maximum ID 61, Redis audit:persistence returned relayops-1214 (one-day TTL). Readiness recovered. Then recreated API and web with updated images and reran browser checks. No volumes deleted. This does not test interrupted jobs, failover or disaster recovery.

## Executed checks

| Check | Result |
|---|---|
| PostgreSQL + pgvector + Redis, dedicated final_test and Redis DB 1 | 53 passed, no skips, 82% statements (2,010 total, 358 missed), 83.42 s. Includes test_pgvector_and_redis_are_live. Earlier run: 53 passed, 81%. |
| SQLite with Redis disabled | 52 passed, one expected Postgres-only skip, 80% statements |
| Legacy prototype, isolated unittest discovery | 3 passed, excluded from product totals |
| Frontend | 18 Vitest tests passed; typecheck and production build passed. Non-fatal React compiler directive warning. |
| Playwright Chromium against Docker | 9 functional tests + 11 captures passed in 52 s. Not 20 distinct functional tests. |
| Ruff, formatting, actionlint | Passed. Hosted Actions not run. Run pytest from backend; root discovery mixes the archived prototype with the active app. |
| Earlier loopback health probe | 50/50 HTTP 200 at concurrency 10, mean 85 ms, max 596 ms. Local demo API, not Docker throughput or an SLA. |

Coverage includes login, token checks, registration, RBAC and tenant boundaries, agent CRUD, drag-and-drop graph save, LangGraph branching and parallel execution, transient retries, human approval/resume/reject, cancellation, ingestion, retrieval, history, usage estimates, analytics and theme selection. The section smoke test checks console errors, not every HTTP response or UI interaction. Live OpenAI/Anthropic, real billing, prompt-injection resistance, exhaustive responsive testing and production capacity remain unverified. SDK tests use mocks. No paid calls.

## Security and remediation

The original pip-audit found PYSEC-2026-4403, 4404, 4405 and 4406 in orjson 3.13.0, with no fix listed. Risks include key confusion, information disclosure and memory corruption. Contrary to the earlier report, no installed distribution required it. LangGraph SDK 0.4.17 and LangSmith 0.16.12 require meteorjson; the API image did not contain orjson. Removed the orphan from the project virtual environment and removed all four CI ignores. Local and container pip check passed. pip-audit --skip-editable found no known vulnerabilities (local application excluded); full npm audit reported zero. This is not a clean image scan.

Trivy image results, local arm64 images, counts by package finding, not unique CVEs:

| Image | Critical | High | Medium | Low | Unknown |
|---|---:|---:|---:|---:|---:|
| Updated API | 0 | 47 | 71 | 70 | 16 |
| Updated web | 0 | 0 | 0 | 0 | 0 |
| pgvector/pgvector:pg16 | 2 | 96 | 163 | 161 | 35 |
| redis:7-alpine | 0 | 7 | 11 | 10 | 0 |

- Switched nginx 1.27 to stable Alpine and applied Alpine updates; applied Debian runtime upgrades to API. No listed fixes for remaining API highs. Trivy also matched 11 service-account patterns in Anthropic SDK examples/bytecode, not 11 critical CVEs. Source examples describe a service_account type, not a private key.
- PostgreSQL image: CVE-2026-6653 (libxml2, no fix listed), CVE-2025-68121 (Go stdlib, patched versions listed). Fixes listed for 31 high database and all seven high Redis findings. Before public deployment, qualify patched vendor images, rescan, and test upgrades on copies. These are package matches, not verified exploitability. No in-place changes to existing data services.
- Trivy config: two low DS-0026 findings; health checks are defined in Compose, not standalone Dockerfiles. Gitleaks on the proposed source export flagged four generic key matches: test-only signing material in conftest and three occurrences of a fixture password in test_rbac_and_tenancy. No operational credential identified. No suppressions added. JWT storage in localStorage remains a hardening concern.

## Portfolio and GitHub handoff

Publication follow-up: the four historical Gitleaks matches described above were replaced with ephemeral test values generated by Python's secrets module. No scanner allowlist was added. The documented local demo accounts are intentionally public examples and must never be used as production credentials.

Restored React Flow attribution, corrected SQLite migration compatibility and ignored coverage output in the first pass. Added alternate port controls, refreshed image packages, corrected dependency claims and centered the step trace capture in this pass. Reviewed 11 [screenshots](docs/screenshots), regenerated at 2880×1800 including both themes. See [startup and accounts](README.md), [architecture](ARCHITECTURE.md), [security](SECURITY.md) and [Upwork title, case study and GitHub description](UPWORK_PORTFOLIO.md).

At audit time the local branch was main, with no remote or hosted CI run. The publication target is the private repository amintg85/enterprise-ai-agent-platform. The candidate index excludes local environment values, virtual environments, node_modules and coverage output. The tracked .env.example is a template, not runtime configuration.
