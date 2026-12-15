# RelayOps — Enterprise AI Agent & Workflow Automation Platform

## Project description

Built an auditable AI workflow control plane for operational teams. RelayOps catalogs workflows, executes allow-listed agent steps, persists run history and traces in SQLite, and exposes a responsive operations console with health visibility and recent execution history.

## Skills demonstrated

Python · REST APIs · SQLite · workflow orchestration · agent tooling · auditability · input validation · security headers · Docker · Docker Compose · GitHub Actions · responsive UI · automated testing · Mermaid architecture documentation

## Deliverables

- Functional browser dashboard and JSON API.
- Support triage and incident brief workflows.
- Durable workflow/run/audit persistence.
- Step-level execution traces and request IDs.
- Unit tests, Docker image, Compose environment, CI workflow, architecture and security docs.

## GitHub link

Local implementation prepared for publication at: `https://github.com/amintg85/enterprise-ai-agent-workflow-platform` (not published without approval).

## Demonstration

1. Run `python3 app.py` or `docker compose up --build`.
2. Open `http://localhost:8000`.
3. Select “Support Triage” and execute the pre-filled incident message.
4. Show the returned category, route, trace, request ID, and recent execution entry.
5. Verify `GET /api/health`, `GET /api/workflows`, and `GET /api/runs`.
6. Run `python3 -m unittest discover -s tests -v`.

## Verification status

Source, tests, Docker, CI, and documentation are implemented. Local execution is pending a usable Python/Docker runtime in the current workspace environment; no claim of a captured screenshot is made until the application is actually run.
