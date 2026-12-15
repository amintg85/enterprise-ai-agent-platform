# Security posture

- Request bodies are capped at 64 KiB and inputs at 10,000 characters.
- Workflow steps are allow-listed; user input is data, never executable code.
- SQLite foreign keys are enabled and all writes use parameterized queries.
- Responses include `x-request-id`, `x-content-type-options`, `x-frame-options`, and `cache-control: no-store`.
- CORS defaults to localhost and is configurable with `RELAYOPS_CORS_ORIGIN`.
- No secrets are stored in the repository; provider credentials are intentionally not required.

For a production deployment, add identity-aware authorization, TLS termination, secret-manager integration, rate limiting at the edge, structured log shipping, and a managed database.
