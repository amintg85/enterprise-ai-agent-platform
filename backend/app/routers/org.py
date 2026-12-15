from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..db import get_session
from ..models import Organization, User
from ..schemas import MemberCreate, MemberUpdate, OrganizationOut, OrganizationUpdate, UserOut
from ..security import current_user, hash_password, require

router = APIRouter(prefix="/api/org", tags=["organization"])


@router.get("", response_model=OrganizationOut)
async def get_org(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await session.get(Organization, user.organization_id)


@router.patch("", response_model=OrganizationOut)
async def update_org(body: OrganizationUpdate, user: User = Depends(require("org:manage")), session: AsyncSession = Depends(get_session)):
    org = await session.get(Organization, user.organization_id)
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(org, key, value)
    record(
        session,
        org_id=org.id,
        action="org.updated",
        subject_type="organization",
        subject_id=org.id,
        summary=f"Workspace settings updated ({', '.join(changes) or 'no changes'})",
        actor=user,
        detail=changes,
    )
    await session.commit()
    return org


@router.get("/members", response_model=list[UserOut])
async def members(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return (await session.scalars(select(User).where(User.organization_id == user.organization_id).order_by(User.created_at))).all()


@router.post("/members", response_model=UserOut, status_code=201)
async def add_member(body: MemberCreate, user: User = Depends(require("members:manage")), session: AsyncSession = Depends(get_session)):
    if body.role == "owner" and user.role != "owner":
        raise HTTPException(403, "Only owners can add other owners")
    if await session.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    member = User(
        organization_id=user.organization_id,
        email=body.email.lower(),
        name=body.name.strip(),
        role=body.role,
        password_hash=hash_password(body.password),
    )
    session.add(member)
    await session.flush()
    record(
        session,
        org_id=user.organization_id,
        action="member.added",
        subject_type="user",
        subject_id=member.id,
        summary=f"{member.name} added as {member.role}",
        actor=user,
    )
    await session.commit()
    return member


@router.patch("/members/{member_id}", response_model=UserOut)
async def update_member(
    member_id: int, body: MemberUpdate, user: User = Depends(require("members:manage")), session: AsyncSession = Depends(get_session)
):
    member = await session.scalar(select(User).where(User.id == member_id, User.organization_id == user.organization_id))
    if not member:
        raise HTTPException(404, "Member not found")
    if member.id == user.id:
        raise HTTPException(400, "You cannot change your own role or status")
    if member.role == "owner" and user.role != "owner":
        raise HTTPException(403, "Only owners can modify an owner")
    if body.role == "owner" and user.role != "owner":
        raise HTTPException(403, "Only owners can grant the owner role")
    if member.role == "owner" and (body.role not in (None, "owner") or body.is_active is False):
        owners = await session.scalar(
            select(func.count(User.id)).where(User.organization_id == user.organization_id, User.role == "owner", User.is_active.is_(True))
        )
        if owners <= 1:
            raise HTTPException(400, "A workspace must keep at least one active owner")
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(member, key, value)
    record(
        session,
        org_id=user.organization_id,
        action="member.updated",
        subject_type="user",
        subject_id=member.id,
        summary=f"{member.name} updated: {changes}",
        actor=user,
        detail=changes,
    )
    await session.commit()
    return member
