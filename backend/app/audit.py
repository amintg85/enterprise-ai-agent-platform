from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from .models import AuditEvent, User
from .request_context import client_ip_var, request_id_var


def record(
    session: AsyncSession,
    *,
    org_id: int,
    action: str,
    subject_type: str,
    subject_id: Any,
    summary: str,
    actor: User | None = None,
    detail: dict | None = None,
) -> None:
    """Append an audit event to the current transaction (committed with the change it describes)."""
    session.add(
        AuditEvent(
            organization_id=org_id,
            actor_id=actor.id if actor else None,
            actor_name=actor.name if actor else "system",
            action=action,
            subject_type=subject_type,
            subject_id=str(subject_id),
            summary=summary[:300],
            detail=detail or {},
            ip_address=client_ip_var.get(),
            request_id=request_id_var.get(),
        )
    )
