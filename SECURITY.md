# Security

## Controls

| Area | Control |
|---|---|
| **Authentication** | bcrypt password hashes (cost 12). Short-lived HS256 JWTs (120 min) with an `iss` claim and an organization claim, re-checked against the database on every request, so deactivated users and moved accounts lose access immediately. Unknown emails are compared against a dummy hash so their response timing matches a wrong password. |
| **Brute force** | Login is rate-limited per client IP and email address (10 per minute, Redis-backed). Registration is limited per IP. |
| **Passwords** | 10–72 bytes (bcrypt's input limit, enforced rather than silently truncated). Must not be all letters or all digits. |
| **Authorization** | Role-based permissions (`owner`, `admin`, `builder`, `viewer`) are enforced server-side by a `require(permission)` dependency on every write route. Only owners can grant or modify the owner role. The last active owner can't be demoted or deactivated. |
| **Tenant isolation** | Every query is scoped to the caller's organization. Cross-tenant IDs return 404. A workflow can't reference another tenant's agent, and validation rejects it. Covered by API and E2E tests. |
| **Input handling** | Pydantic schemas with length limits on every body. Uploads are limited to an allow-list of types (PDF, TXT, MD, CSV, JSON), capped at 10 MB. PDFs are parsed with pypdf, and other files must decode as UTF-8. Workflow graphs are validated before save and before run. |
| **SQL** | All database access goes through SQLAlchemy expressions with bound parameters. No string-built SQL. |
| **HTTP** | The API sends `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, and a `default-src 'none'` CSP (relaxed only for the Swagger UI page). The console sends a strict CSP (`script-src 'self'`, no inline scripts). CORS is limited to configured origins. Every response carries a request ID. |
| **Secrets** | Secrets come only from the environment. `.env` is git-ignored and created by `scripts/bootstrap-env.sh` with random values and mode 600. Compose refuses to start without the required secrets. Production mode refuses the development secret key, short keys, and demo seed data. |
| **Containers** | Both images run as non-root (API uid 10001, nginx uid 101) and use multi-stage builds without build tools. Ports bind to 127.0.0.1. Redis requires a password. |
| **Auditability** | Sign-ins, membership, agent, workflow and knowledge changes, runs and approval decisions are recorded with actor, IP and request ID. Logs are structured JSON. |
| **LLM safety** | Simulated output is always labelled. Anthropic refusals are surfaced and not retried. High-risk outputs (money, legal commitments, PII) are routed to human approval by the reviewer agent's flags. |

## Supply chain

- **CI checks.** CI runs `pip-audit` and `npm audit --audit-level=high` on main pushes and pull requests.
- **Dependency review (Dec 14, 2026).** The local virtual environment contained orphaned orjson 3.13.0 (PYSEC-2026-4403–4406: key confusion, disclosure and memory corruption). No installed package required it. LangGraph SDK 0.4.17 and LangSmith 0.16.12 require meteorjson. Removed orjson and all four CI ignores. pip check, pip-audit --skip-editable and npm audit passed. This is removal, not an upstream patch. See [image findings](FINAL_AUDIT_REPORT.md).
- **Dependency upgrade.** LangGraph and the LangChain text splitters were moved to their 1.x lines specifically to clear the advisories in the 0.x releases.

## Known limitations

- **Token storage.** JWTs live in `localStorage`. The strict CSP and the absence of `dangerouslySetInnerHTML` mitigate XSS risk; an HttpOnly-cookie session with CSRF protection would be the next hardening step for a public deployment.
- **Revocation.** There is no refresh-token rotation or per-token revocation. Deactivating a user revokes access at the next request.
- **TLS.** TLS is expected to terminate at a load balancer or ingress in front of `web`; the bundled nginx listens on plain HTTP on localhost.
- **Background execution.** Runs execute in-process (FastAPI background tasks). A worker queue would isolate long LLM calls from request handling.
- **Live providers.** Live provider calls are implemented against the official SDKs and covered with mocked clients. They were not exercised against the real APIs in this build, because live calls were outside the audit scope.

## Reporting

This is a portfolio project. Please report issues privately to the repository owner, not in public issues.
