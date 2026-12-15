from .models import Approval, AuditEvent, Document, Run, RunStep


def run_summary(run: Run, workflow_name: str | None = None) -> dict:
    return {
        "id": run.id,
        "workflow_id": run.workflow_id,
        "workflow_name": workflow_name,
        "workflow_version": run.workflow_version,
        "status": run.status,
        "trigger": run.trigger,
        "input": run.input,
        "error": run.error,
        "prompt_tokens": run.prompt_tokens,
        "completion_tokens": run.completion_tokens,
        "total_tokens": run.total_tokens,
        "cost_usd": run.cost_usd,
        "latency_ms": run.latency_ms,
        "simulated": run.simulated,
        "pending_node_id": run.pending_node_id,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
    }


def step_out(step: RunStep) -> dict:
    return {
        "id": step.id,
        "node_id": step.node_id,
        "node_type": step.node_type,
        "label": step.label,
        "agent_id": step.agent_id,
        "provider": step.provider,
        "model": step.model,
        "simulated": step.simulated,
        "status": step.status,
        "input": step.input,
        "output": step.output,
        "prompt_tokens": step.prompt_tokens,
        "completion_tokens": step.completion_tokens,
        "cost_usd": step.cost_usd,
        "latency_ms": step.latency_ms,
        "attempts": step.attempts,
        "error": step.error,
        "started_at": step.started_at,
        "finished_at": step.finished_at,
    }


def approval_out(item: Approval, workflow_name: str | None = None, decided_by_name: str | None = None) -> dict:
    return {
        "id": item.id,
        "run_id": item.run_id,
        "node_id": item.node_id,
        "title": item.title,
        "instructions": item.instructions,
        "payload": item.payload,
        "status": item.status,
        "requested_at": item.requested_at,
        "decided_at": item.decided_at,
        "decided_by": decided_by_name,
        "comment": item.comment,
        "workflow_name": workflow_name,
    }


def document_out(doc: Document) -> dict:
    return {
        "id": doc.id,
        "title": doc.title,
        "source": doc.source,
        "mime_type": doc.mime_type,
        "char_count": doc.char_count,
        "chunk_count": doc.chunk_count,
        "embedding_model": doc.embedding_model,
        "status": doc.status,
        "created_at": doc.created_at,
    }


def audit_out(event: AuditEvent) -> dict:
    return {
        "id": event.id,
        "actor_id": event.actor_id,
        "actor_name": event.actor_name,
        "action": event.action,
        "subject_type": event.subject_type,
        "subject_id": event.subject_id,
        "summary": event.summary,
        "detail": event.detail,
        "ip_address": event.ip_address,
        "request_id": event.request_id,
        "created_at": event.created_at,
    }
