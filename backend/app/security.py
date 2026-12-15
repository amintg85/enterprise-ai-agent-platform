"""JWT authentication, password hashing and role-based access control."""

from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import get_session
from .models import User

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

ROLES = ("owner", "admin", "builder", "viewer")
PERMISSIONS: dict[str, set[str]] = {
    "org:manage": {"owner", "admin"},
    "members:manage": {"owner", "admin"},
    "agents:write": {"owner", "admin", "builder"},
    "workflows:write": {"owner", "admin", "builder"},
    "runs:execute": {"owner", "admin", "builder"},
    "approvals:decide": {"owner", "admin"},
    "knowledge:write": {"owner", "admin", "builder"},
    "audit:read": {"owner", "admin"},
}


def permissions_for(role: str) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if role in roles)


def hash_password(value: str) -> str:
    # bcrypt only uses the first 72 bytes; schemas cap passwords at 72 bytes so nothing is silently dropped.
    return bcrypt.hashpw(value.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(value: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(value.encode()[:72], hashed.encode())
    except ValueError:
        return False


def make_token(user: User) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user.id),
        "org": user.organization_id,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "iss": "relayops",
    }
    return jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm=settings.jwt_algorithm)


async def current_user(token: str | None = Depends(oauth2), session: AsyncSession = Depends(get_session)) -> User:
    error = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    if not token:
        raise error
    try:
        payload = jwt.decode(token, settings.secret_key.get_secret_value(), algorithms=[settings.jwt_algorithm], issuer="relayops")
        user_id = int(payload.get("sub", "0"))
        org_id = int(payload.get("org", 0))
    except (jwt.PyJWTError, ValueError, TypeError):
        raise error
    user = await session.get(User, user_id)
    # The organization claim must still match: a user moved between tenants cannot reuse an old token.
    if not user or not user.is_active or user.organization_id != org_id:
        raise error
    return user


def require(permission: str):
    allowed = PERMISSIONS[permission]

    async def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail=f"Your role ({user.role}) does not allow '{permission}'")
        return user

    return dependency
