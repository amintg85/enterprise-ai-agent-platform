from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import cache
from ..audit import record
from ..db import get_session, utcnow
from ..models import Approval, Run, User, Workflow
from ..orchestrator import execute_run, mark_approved_step, reject_run
from ..schemas import ApprovalDecision
from ..security import current_user, require
from ..serializers import approval_out

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
async def list_approvals(status: str | None = "pending", user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    query = (
        select(Approval, Workflow.name, User.name)
        .join(Run, Run.id == Approval.run_id)
        .join(Workflow, Workflow.id == Run.workflow_id)
        .outerjoin(User, User.id == Approval.decided_by)
        .where(Approval.organization_id == user.organization_id)
    )
    if status and status != "all":
        query = query.where(Approval.status == status)
    rows = (await session.execute(query.order_by(Approval.requested_at.desc()).limit(100))).all()
    return {"items": [approval_out(a, wf, decider) for a, wf, decider in rows]}


@router.post("/{approval_id}/decision")
async def decide(
    approval_id: int,
    body: ApprovalDecision,
    background: BackgroundTasks,
    user: User = Depends(require("approvals:decide")),
    session: AsyncSession = Depends(get_session),
):
    approval = await session.scalar(select(Approval).where(Approval.id == approval_id, Approval.organization_id == user.organization_id))
    if not approval:
        raise HTTPException(404, "Approval not found")
    # Atomic compare-and-set: two reviewers deciding at once cannot both win.
    result = await session.execute(
        update(Approval)
        .where(Approval.id == approval.id, Approval.status == "pending")
        .values(
            status="approved" if body.decision == "approve" else "rejected", decided_by=user.id, decided_at=utcnow(), comment=body.comment
        )
    )
    if result.rowcount != 1:
        await session.rollback()
        raise HTTPException(409, "This approval has already been decided")
    if body.decision == "approve":
        # Flip the run back to a live state in the same transaction, so clients that refresh
        # right after deciding keep polling until the background resume has finished.
        await session.execute(update(Run).where(Run.id == approval.run_id, Run.status == "waiting_approval").values(status="queued"))
    record(
        session,
        org_id=user.organization_id,
        action=f"approval.{body.decision}d",
        subject_type="run",
        subject_id=approval.run_id,
        summary=f"{user.name} {body.decision}d '{approval.title}' for run #{approval.run_id}",
        actor=user,
        detail={"approval_id": approval.id, "comment": body.comment},
    )
    await session.commit()
    if body.decision == "approve":
        await mark_approved_step(approval.run_id, approval.node_id, body.comment)
        background.add_task(execute_run, approval.run_id, resume_from=approval.node_id)
    else:
        await reject_run(approval.run_id, approval.node_id, body.comment)
        await cache.invalidate_org(user.organization_id)
    await session.refresh(approval)
    return approval_out(approval, decided_by_name=user.name)
