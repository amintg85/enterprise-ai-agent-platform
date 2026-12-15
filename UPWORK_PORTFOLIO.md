# Portfolio copy: RelayOps

## GitHub

**Repository name:** `enterprise-ai-agent-platform`

**Description (under 350 characters):**
> Multi-tenant AI agent & workflow automation platform: drag-and-drop multi-agent builder (LangGraph), RAG on pgvector, human-in-the-loop approvals, token/cost/latency analytics, RBAC and audit log. FastAPI · PostgreSQL · Redis · React · TypeScript · Docker. Runs fully offline in demo mode.

**Topics:** `ai-agents` `langgraph` `rag` `pgvector` `fastapi` `react` `typescript` `workflow-automation` `human-in-the-loop` `multi-tenant` `rbac` `llmops` `anthropic` `openai` `docker`

## Upwork portfolio entry

**Project title:** RelayOps: Enterprise AI Agent & Workflow Automation Platform

**Your role:** Full-stack AI engineer (architecture, backend, frontend, DevOps)

**Project description (short version, for the portfolio field):**

> I built an enterprise platform where teams design AI agent workflows visually, ground the agents in company documents, and send risky decisions to a human before anything goes out. Every run shows each step's tokens, cost and latency. Businesses are isolated from one another, with owner, admin, builder and viewer roles and a full audit trail. I tested the OpenAI and Anthropic adapters with mocked clients. Demo mode runs without API keys. The stack is FastAPI, LangGraph, PostgreSQL with pgvector, Redis, React and TypeScript, shipped with Docker, CI and 80 automated tests.

**Long version (for proposals or the case-study body):**

> **The problem.** Companies want AI agents to handle support tickets, incident briefs and contract reviews, but they can't put them into production without three things: control over what the agents do, evidence of what they did, and a human checkpoint for anything involving money, legal commitments or personal data.
>
> **What I built.** RelayOps is a full-stack control plane for AI workflows:
> - **Visual builder.** A drag-and-drop canvas for multi-agent workflows with branching, parallel steps and approval gates, executed by a LangGraph engine with automatic retries.
> - **Knowledge grounding (RAG).** Upload PDFs and documents. They're chunked, embedded and searched with pgvector, so agents can reference relevant company policies.
> - **Human-in-the-loop.** Configured approval gates pause the workflow. A reviewer sees the request, the AI's draft and the risk flags, then approves (the run resumes exactly where it stopped) or rejects it.
> - **Observability.** Live execution traces and analytics for volume, success rate, tokens, spend against budget, and p50/p95 latency, all computed from real execution records.
> - **Enterprise basics.** Multi-tenant data isolation, role-based access, JWT auth, rate limiting, an audit log, security headers and CSP, and non-root containers.
>
> **Engineering quality.**
> - **Tests:** 53 backend tests run against real PostgreSQL, pgvector and Redis (82% statement coverage), plus 18 frontend unit tests and 9 Playwright end-to-end tests run against the Docker deployment.
> - **Pipeline:** GitHub Actions is configured to run lint, tests, migration checks, dependency audits, Docker builds and E2E tests.
> - **Offline demo:** a deterministic provider simulator lets clients try the whole product without API keys, and simulated data is always labelled.
>
> **Tech:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 + pgvector, Redis, LangGraph, LangChain, Anthropic Claude & OpenAI SDKs, React 19, TypeScript, Vite, Tailwind CSS, React Flow, Recharts, Docker Compose, nginx, GitHub Actions, pytest, Vitest, Playwright.

**Skills to tag (Upwork allows up to 5 on a portfolio item):** AI Agent Development · LangChain/LangGraph · FastAPI · React · PostgreSQL

**Suggested images, in order:**
1. `docs/screenshots/01-dashboard.png` (cover)
2. `docs/screenshots/02-workflow-builder.png`
3. `docs/screenshots/03-execution-trace.png`
4. `docs/screenshots/04-approvals.png`
5. `docs/screenshots/05-analytics.png`
6. `docs/screenshots/10-builder-dark.png`

## Talking points for client calls

- **"Can it use our documents?"** Yes. Upload them, then test retrieval in the Knowledge base before any agent uses it.
- **"What stops the AI from promising refunds?"** The reviewer agent flags amounts, legal commitments and PII, and the demo approval branch cannot continue without a human approval. That decision is audited.
- **"What will it cost to run?"** The console estimates costs from token usage and model rates. The budget is a comparison, not a spending cap.
- **"Can we switch models?"** Model and provider are per-agent settings. Claude and OpenAI are both supported.
