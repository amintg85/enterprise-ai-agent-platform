import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import cache
from ..audit import record
from ..config import settings
from ..db import get_session, utcnow
from ..models import Organization, User
from ..schemas import LoginRequest, OrganizationOut, RegisterRequest, SessionOut, UserOut
from ..security import current_user, hash_password, make_token, permissions_for, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
# Verifying against a fixed hash when the user does not exist keeps response timing uniform.
_DUMMY_HASH = hash_password("timing-equaliser-not-a-password-1")


async def _session_payload(session: AsyncSession, user: User) -> dict:
    org = await session.get(Organization, user.organization_id)
    return {
        "access_token": make_token(user),
        "expires_in": settings.access_token_minutes * 60,
        "user": UserOut.model_validate(user),
        "organization": OrganizationOut.model_validate(org),
        "permissions": permissions_for(user.role),
    }


async def _authenticate(request: Request, email: str, password: str, session: AsyncSession) -> dict:
    client = request.client.host if request.client else "unknown"
    if await cache.hit_rate_limit(f"login:{client}:{email.lower()}", settings.login_rate_limit_per_minute):
        raise HTTPException(429, "Too many sign-in attempts. Try again in a minute.")
    user = await session.scalar(select(User).where(User.email == email.lower()))
    valid = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if not user or not valid or not user.is_active:
        if user:
            record(
                session,
                org_id=user.organization_id,
                action="auth.login_failed",
                subject_type="user",
                subject_id=user.id,
                summary=f"Failed sign-in for {user.email}",
            )
            await session.commit()
        raise HTTPException(401, "Invalid email or password")
    user.last_login_at = utcnow()
    record(
        session,
        org_id=user.organization_id,
        action="auth.login",
        subject_type="user",
        subject_id=user.id,
        summary=f"{user.name} signed in",
        actor=user,
    )
    await session.commit()
    return await _session_payload(session, user)


@router.post("/login", response_model=SessionOut)
async def login(body: LoginRequest, request: Request, session: AsyncSession = Depends(get_session)):
    return await _authenticate(request, body.email, body.password, session)


@router.post("/token", include_in_schema=True, summary="OAuth2 password flow (used by the Swagger 'Authorize' button)")
async def token(request: Request, form: OAuth2PasswordRequestForm = Depends(), session: AsyncSession = Depends(get_session)):
    payload = await _authenticate(request, form.username, form.password, session)
    return {"access_token": payload["access_token"], "token_type": "bearer"}


@router.post("/register", response_model=SessionOut, status_code=201)
async def register(body: RegisterRequest, request: Request, session: AsyncSession = Depends(get_session)):
    client = request.client.host if request.client else "unknown"
    if await cache.hit_rate_limit(f"register:{client}", 5):
        raise HTTPException(429, "Too many registrations from this address. Try again later.")
    if await session.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    slug = re.sub(r"[^a-z0-9]+", "-", body.organization_name.lower()).strip("-")[:100] or "workspace"
    org = Organization(name=body.organization_name.strip(), slug=f"{slug}-{uuid.uuid4().hex[:6]}", plan="trial")
    session.add(org)
    await session.flush()
    user = User(
        organization_id=org.id,
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        name=body.name.strip(),
        role="owner",
        last_login_at=utcnow(),
    )
    session.add(user)
    await session.flush()
    record(
        session,
        org_id=org.id,
        action="org.created",
        subject_type="organization",
        subject_id=org.id,
        summary=f"Workspace '{org.name}' created by {user.name}",
        actor=user,
    )
    await session.commit()
    return await _session_payload(session, user)


@router.get("/me", response_model=SessionOut)
async def me(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    return await _session_payload(session, user)
