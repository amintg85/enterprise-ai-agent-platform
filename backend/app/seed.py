"""Demo workspace seeding.

Creates two fictional tenants, agents, knowledge documents and workflows, then *executes* a batch
of sample requests through the real orchestrator (simulated provider, no network) so the dashboard
shows genuine engine output. Afterwards each run is shifted back in time across the last two
weeks to give the analytics a realistic history. All seeded runs are flagged `trigger=demo-seed`.
"""

from __future__ import annotations

import random
from datetime import timedelta

from sqlalchemy import select, update

from . import rag
from .audit import record
from .db import SessionLocal, utcnow
from .logging_config import log
from .models import Agent, Approval, AuditEvent, Organization, Run, RunStep, User, Workflow
from .orchestrator import execute_run, mark_approved_step, reject_run
from .security import hash_password

DEMO_PASSWORD = "RelayOps-demo-2026"
DEMO_USERS = [
    ("demo@relayops.dev", "Avery Chen", "owner"),
    ("admin@relayops.dev", "Jordan Patel", "admin"),
    ("builder@relayops.dev", "Sam Rivera", "builder"),
    ("viewer@relayops.dev", "Morgan Lee", "viewer"),
]

DOCUMENTS = {
    "Refund & Credit Policy": """## Refund eligibility
Customers may request a refund within 30 days of the invoice date for services that were not delivered as contracted. Refunds are issued to the original payment method within 5 business days of approval.

## Approval thresholds
Support agents may approve service credits up to $250 per account per month without escalation. Any refund or credit of $500 or more requires written approval from a finance supervisor before it is communicated to the customer. Never promise a refund amount before approval is recorded.

## Duplicate charges
When a customer reports a duplicate charge, verify both transactions in the billing console. Confirmed duplicates are reversed automatically and do not count toward the monthly credit limit.""",
    "Service Level Agreement": """## Response targets
Severity 1 (platform outage or data loss): first response within 15 minutes, 24x7, with status updates every 30 minutes. Severity 2 (degraded performance, failing integrations): first response within 1 hour during business hours. Severity 3 (questions, how-to requests): first response within 1 business day.

## Service credits
If monthly availability falls below 99.9%, Enterprise customers receive a 10% service credit. Below 99.0% the credit is 25%. Credits must be requested within 30 days of the incident.

## Communication
Incident communications must avoid speculation about root cause until the post-incident review is complete. Share the status page link and the next update time in every customer message.""",
    "Shipment Delay Runbook": """## Detecting delays
A shipment is considered delayed when the carrier scan is more than 24 hours behind the planned milestone. Check the carrier tracking API and the warehouse management system before contacting the customer.

## Customer communication
Acknowledge the delay, give the latest confirmed location, and provide a revised delivery window. Offer expedited re-shipment for orders delayed more than 72 hours. Do not quote carrier compensation; logistics operations handles carrier claims.

## Escalation
Escalate to the logistics duty manager when a delay affects more than 20 orders from the same lane, or when perishable or medical goods are involved.""",
    "Incident Response Runbook": """## Triage
On-call engineers acknowledge pages within 5 minutes. Classify the incident severity using the SLA definitions and open an incident channel. Error rates above 5% on the checkout or tracking APIs are always Severity 1.

## Mitigation
Prefer rollback over forward fixes during an active incident. Feature flags for the routing engine can be disabled from the operations console. Database failover requires approval from the incident commander.

## Post-incident review
A blameless review is published within 5 business days. Customer-facing summaries are reviewed by legal before publication when contractual service credits apply.""",
}

SAMPLE_REQUESTS = [
    "Your tracking API has been returning 500 errors for the last hour and our warehouse is down. This is critical, please escalate.",
    "We were charged twice for the November invoice. Can you refund the duplicate $1,240 charge?",
    "Shipment 48213 to Denver is three days late and the tracking page has not updated. Customers are frustrated.",
    "How do I add a new user to our workspace and limit their permissions?",
    "Checkout latency spiked to 8 seconds this morning and orders are failing. Is there an outage?",
    "I'd like a credit for last month's downtime. Our contract says 99.9% availability.",
    "The delivery for order 99120 was marked delivered but nothing arrived. Please investigate.",
    "Can you explain the difference between Severity 1 and Severity 2 incidents?",
    "We need a refund of $180 for the premium routing add-on we never used.",
    "Package with medical supplies is delayed at the Memphis hub. This is urgent.",
    "Our integration keeps timing out when we sync orders overnight. Started after your last release.",
    "Please update the billing contact on our account to finance@meridian-customer.example.",
    "Unacceptable: this is the third late delivery this month. We are considering cancelling our contract.",
    "What is the process for requesting a service credit after an incident?",
]

INCIDENT_ALERTS = [
    "Error rate on tracking API at 7.2% for 10 minutes, p95 latency 4.1s, region us-east.",
    "Routing engine deploy 2026.12.3 correlated with checkout failures; 312 failed orders in 15 minutes.",
    "Carrier webhook backlog growing: 18k events queued, delayed shipment status updates.",
    "Database replica lag 95s on orders cluster, read-after-write inconsistencies reported.",
]


def _pos(x: int, y: int) -> dict:
    return {"x": x, "y": y}


def support_triage(agents: dict[str, int]) -> dict:
    nodes = [
        {"id": "trigger", "type": "trigger", "position": _pos(0, 0), "data": {"label": "Ticket received"}},
        {
            "id": "classify",
            "type": "agent",
            "position": _pos(300, 0),
            "data": {"label": "Classify & prioritise", "agentId": agents["Triage Classifier"]},
        },
        {
            "id": "research",
            "type": "agent",
            "position": _pos(600, 0),
            "data": {"label": "Find policy", "agentId": agents["Policy Researcher"]},
        },
        {"id": "draft", "type": "agent", "position": _pos(900, 0), "data": {"label": "Draft reply", "agentId": agents["Response Writer"]}},
        {
            "id": "review",
            "type": "agent",
            "position": _pos(0, 200),
            "data": {"label": "Compliance review", "agentId": agents["Compliance Reviewer"]},
        },
        {
            "id": "risky",
            "type": "condition",
            "position": _pos(300, 200),
            "data": {"label": "Needs sign-off?", "source": "review", "field": "requires_approval", "operator": "is_true"},
        },
        {
            "id": "approve",
            "type": "approval",
            "position": _pos(600, 320),
            "data": {
                "label": "Supervisor sign-off",
                "title": "Approve customer reply",
                "instructions": "Check refund amounts against the Refund & Credit Policy and remove any personal data before sending.",
            },
        },
        {"id": "send", "type": "output", "position": _pos(900, 200), "data": {"label": "Send reply"}},
    ]
    edges = [
        {"id": "e1", "source": "trigger", "target": "classify"},
        {"id": "e2", "source": "classify", "target": "research"},
        {"id": "e3", "source": "research", "target": "draft"},
        {"id": "e4", "source": "draft", "target": "review"},
        {"id": "e5", "source": "review", "target": "risky"},
        {"id": "e6", "source": "risky", "target": "approve", "sourceHandle": "true", "label": "true"},
        {"id": "e7", "source": "risky", "target": "send", "sourceHandle": "false", "label": "false"},
        {"id": "e8", "source": "approve", "target": "send"},
    ]
    return {"nodes": nodes, "edges": edges}


def incident_brief(agents: dict[str, int]) -> dict:
    nodes = [
        {"id": "alert", "type": "trigger", "position": _pos(0, 160), "data": {"label": "Alert fired"}},
        {
            "id": "runbooks",
            "type": "retrieval",
            "position": _pos(290, 160),
            "data": {"label": "Search runbooks", "query": "incident severity mitigation {message}", "topK": 4},
        },
        {
            "id": "severity",
            "type": "agent",
            "position": _pos(580, 50),
            "data": {"label": "Assess severity", "agentId": agents["Triage Classifier"]},
        },
        {
            "id": "context",
            "type": "agent",
            "position": _pos(580, 270),
            "data": {"label": "Gather context", "agentId": agents["Policy Researcher"]},
        },
        {
            "id": "brief",
            "type": "agent",
            "position": _pos(870, 160),
            "data": {"label": "Write incident brief", "agentId": agents["Response Writer"]},
        },
        {"id": "publish", "type": "output", "position": _pos(1160, 160), "data": {"label": "Post to incident channel"}},
    ]
    edges = [
        {"id": "e1", "source": "alert", "target": "runbooks"},
        {"id": "e2", "source": "runbooks", "target": "severity"},
        {"id": "e3", "source": "runbooks", "target": "context"},
        {"id": "e4", "source": "severity", "target": "brief"},
        {"id": "e5", "source": "context", "target": "brief"},
        {"id": "e6", "source": "brief", "target": "publish"},
    ]
    return {"nodes": nodes, "edges": edges}


def contract_review(agents: dict[str, int]) -> dict:
    nodes = [
        {"id": "upload", "type": "trigger", "position": _pos(0, 120), "data": {"label": "Contract submitted"}},
        {
            "id": "summary",
            "type": "agent",
            "position": _pos(290, 120),
            "data": {"label": "Summarise terms", "agentId": agents["Contract Summariser"]},
        },
        {
            "id": "risk",
            "type": "agent",
            "position": _pos(580, 120),
            "data": {"label": "Risk review", "agentId": agents["Compliance Reviewer"]},
        },
        {
            "id": "legal",
            "type": "approval",
            "position": _pos(870, 120),
            "data": {
                "label": "Legal approval",
                "title": "Legal review of vendor contract",
                "instructions": "Confirm liability caps and data-processing terms.",
            },
        },
        {"id": "done", "type": "output", "position": _pos(1160, 120), "data": {"label": "Record decision"}},
    ]
    edges = [
        {"id": "e1", "source": "upload", "target": "summary"},
        {"id": "e2", "source": "summary", "target": "risk"},
        {"id": "e3", "source": "risk", "target": "legal"},
        {"id": "e4", "source": "legal", "target": "done"},
    ]
    return {"nodes": nodes, "edges": edges}


AGENTS = [
    dict(
        name="Triage Classifier",
        capability="classifier",
        provider="anthropic",
        model="claude-haiku-5-5",
        max_tokens=2048,
        description="Categorises inbound requests, sets priority and picks the owning team.",
        system_prompt="You are a support triage specialist for a logistics SaaS company. Classify each request precisely.",
    ),
    dict(
        name="Policy Researcher",
        capability="researcher",
        provider="openai",
        model="gpt-4.1-mini",
        use_knowledge=True,
        description="Retrieves the relevant policy and runbook passages from the knowledge base.",
        system_prompt="You find and quote the company policies that apply to a request. Never invent policy.",
    ),
    dict(
        name="Response Writer",
        capability="writer",
        provider="anthropic",
        model="claude-sonnet-5-5",
        description="Drafts clear, empathetic replies grounded in the retrieved policy.",
        system_prompt="You write concise, empathetic customer replies. Only make commitments the cited policy allows.",
    ),
    dict(
        name="Compliance Reviewer",
        capability="reviewer",
        provider="anthropic",
        model="claude-opus-5-5",
        description="Flags financial, legal and privacy risk and decides when a human must sign off.",
        system_prompt="You are a compliance reviewer. Flag refunds, credits, legal exposure and personal data.",
    ),
    dict(
        name="Contract Summariser",
        capability="general",
        provider="openai",
        model="gpt-4.1",
        description="Summarises vendor contracts into key commercial and legal terms.",
        system_prompt="Summarise contracts for procurement: term, fees, liability, termination, data processing.",
    ),
]


async def seed_demo() -> bool:
    async with SessionLocal() as session:
        if await session.scalar(select(Organization.id).where(Organization.is_demo.is_(True))):
            return False
        org = Organization(name="Meridian Freight", slug="meridian-freight-demo", plan="enterprise", is_demo=True, monthly_budget_usd=250)
        other = Organization(name="Halcyon Health", slug="halcyon-health-demo", plan="enterprise", is_demo=True, monthly_budget_usd=100)
        session.add_all([org, other])
        await session.flush()
        password = hash_password(DEMO_PASSWORD)
        users = [User(organization_id=org.id, email=e, name=n, role=r, password_hash=password) for e, n, r in DEMO_USERS]
        users.append(
            User(organization_id=other.id, email="owner@halcyon.example", name="Riley Morgan", role="owner", password_hash=password)
        )
        session.add_all(users)
        agents = [Agent(organization_id=org.id, **spec) for spec in AGENTS]
        session.add_all(agents)
        session.add(
            Agent(
                organization_id=other.id,
                name="Clinical Intake Classifier",
                capability="classifier",
                provider="anthropic",
                model="claude-haiku-5-5",
                description="Halcyon-only agent (used to demonstrate tenant isolation).",
            )
        )
        await session.flush()
        ids = {a.name: a.id for a in agents}
        owner = users[0]
        for title, content in DOCUMENTS.items():
            await rag.ingest(
                session,
                organization_id=org.id,
                title=title,
                content=content,
                source="demo-seed",
                mime_type="text/markdown",
                user_id=owner.id,
            )
        await rag.ingest(
            session,
            organization_id=other.id,
            title="Halcyon Patient Intake Policy",
            source="demo-seed",
            mime_type="text/markdown",
            user_id=users[-1].id,
            content="Patient intake requests must be triaged by a licensed nurse within 2 hours. "
            "Never share protected health information over unencrypted channels.",
        )
        workflows = [
            Workflow(
                organization_id=org.id,
                name="Customer Support Triage",
                status="active",
                created_by=owner.id,
                definition=support_triage(ids),
                description="Classifies tickets, grounds a reply in policy, and routes risky replies to a supervisor.",
            ),
            Workflow(
                organization_id=org.id,
                name="Incident Briefing",
                status="active",
                created_by=owner.id,
                definition=incident_brief(ids),
                description="Fans out severity assessment and runbook research in parallel, then writes an incident brief.",
            ),
            Workflow(
                organization_id=org.id,
                name="Vendor Contract Review",
                status="draft",
                created_by=owner.id,
                definition=contract_review(ids),
                description="Summarises a vendor contract, scores risk and requires legal approval.",
            ),
        ]
        session.add_all(workflows)
        await session.flush()
        record(
            session,
            org_id=org.id,
            action="org.created",
            subject_type="organization",
            subject_id=org.id,
            summary="Demo workspace provisioned with sample agents, workflows and knowledge",
            actor=owner,
        )
        await session.commit()
        org_id, owner_id, admin_id = org.id, owner.id, users[1].id
        triage_id, incident_id = workflows[0].id, workflows[1].id

    rng = random.Random(20261214)
    plan = []
    for i in range(46):
        plan.append((triage_id, {"message": SAMPLE_REQUESTS[i % len(SAMPLE_REQUESTS)]}))
    for i in range(14):
        plan.append((incident_id, {"message": INCIDENT_ALERTS[i % len(INCIDENT_ALERTS)]}))
    rng.shuffle(plan)
    plan[3][1]["simulate"] = {"transient_failures": 1}
    plan[11][1]["simulate"] = {"transient_failures": 1}
    plan[17][1]["simulate"] = {"transient_failures": 4}
    plan[29][1]["simulate"] = {"transient_failures": 4}

    run_ids = []
    for workflow_id, payload in plan:
        async with SessionLocal() as session:
            run = Run(
                organization_id=org_id, workflow_id=workflow_id, input=payload, status="queued", trigger="demo-seed", created_by=owner_id
            )
            session.add(run)
            await session.flush()
            record(
                session,
                org_id=org_id,
                action="run.started",
                subject_type="run",
                subject_id=run.id,
                summary=f"Demo seed started run #{run.id}",
                detail={"workflow_id": workflow_id},
            )
            await session.commit()
            run_ids.append(run.id)
        await execute_run(run.id, realtime=False)

    # Decide most historical approvals; keep the three most recent pending for the demo.
    async with SessionLocal() as session:
        waiting = (
            await session.scalars(
                select(Approval).where(Approval.organization_id == org_id, Approval.status == "pending").order_by(Approval.run_id)
            )
        ).all()
        decisions = [(a.id, a.run_id, a.node_id, "rejected" if idx % 5 == 4 else "approved") for idx, a in enumerate(waiting[:-3])]
    for approval_id, run_id, node_id, status in decisions:
        async with SessionLocal() as session:
            await session.execute(
                update(Approval)
                .where(Approval.id == approval_id)
                .values(
                    status=status,
                    decided_by=admin_id,
                    decided_at=utcnow(),
                    comment="Reply checked against refund thresholds."
                    if status == "approved"
                    else "Amount exceeds credit policy; route to finance.",
                )
            )
            await session.commit()
        if status == "approved":
            await mark_approved_step(run_id, node_id, "Reply checked against refund thresholds.")
            await execute_run(run_id, realtime=False, resume_from=node_id)
        else:
            await reject_run(run_id, node_id, "Amount exceeds credit policy; route to finance.")

    # Spread the history over the last 14 days (weighted toward recent days, business hours).
    now = utcnow()
    async with SessionLocal() as session:
        for index, run_id in enumerate(run_ids):
            days_ago = min(13, int(rng.expovariate(0.22)))
            when = (now - timedelta(days=days_ago)).replace(hour=rng.randint(8, 18), minute=rng.randint(0, 59), second=rng.randint(0, 59))
            if index >= len(run_ids) - 3:
                when = now - timedelta(minutes=12 * (len(run_ids) - index))
            when = min(when, now - timedelta(minutes=2))
            run = await session.get(Run, run_id)
            shift = when - run.created_at
            run.created_at = when
            run.started_at = (run.started_at or when) + shift
            if run.finished_at:
                run.finished_at = run.finished_at + shift
            for step in (await session.scalars(select(RunStep).where(RunStep.run_id == run_id))).all():
                step.started_at = step.started_at + shift
                if step.finished_at:
                    step.finished_at = step.finished_at + shift
            for approval in (await session.scalars(select(Approval).where(Approval.run_id == run_id))).all():
                approval.requested_at = approval.requested_at + shift
                if approval.decided_at:
                    approval.decided_at = approval.requested_at + timedelta(minutes=rng.randint(6, 95))
            for event in (
                await session.scalars(select(AuditEvent).where(AuditEvent.subject_type == "run", AuditEvent.subject_id == str(run_id)))
            ).all():
                event.created_at = event.created_at + shift
        await session.commit()
    log.info("demo.seeded", runs=len(run_ids), organization=org_id)
    return True
