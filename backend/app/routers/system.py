from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .. import cache, rag
from ..config import settings
from ..db import engine, get_session
from ..models import AuditEvent, User
from ..providers import pricing_table, provider_status
from ..security import current_user, require
from ..serializers import audit_out

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health", summary="Liveness probe")
async def health():
    return {"status": "ok", "service": "relayops-api", "version": settings.version, "demo": settings.seed_demo_data}


@router.get("/health/ready", summary="Readiness probe: database, pgvector and Redis")
async def ready():
    checks: dict[str, str] = {}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            checks["database"] = f"ok ({engine.dialect.name})"
            if engine.dialect.name == "postgresql":
                version = await conn.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
                checks["pgvector"] = f"ok ({version})" if version else "missing"
            else:
                checks["pgvector"] = "not-applicable (sqlite)"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {exc.__class__.__name__}"
    checks["redis"] = await cache.ping()
    healthy = checks["database"].startswith("ok") and checks.get("pgvector") != "missing"
    body = {
        "status": "ready" if healthy else "degraded",
        "checks": checks,
        "llm_mode": settings.llm_mode,
        "embedder": rag.active_embedder(),
        "environment": settings.environment,
    }
    return JSONResponse(body, status_code=200 if healthy else 503)


@router.get("/system/providers")
async def providers(_: User = Depends(current_user)):
    return {
        **provider_status(),
        "embedder": rag.active_embedder(),
        "embedding_dim": settings.embedding_dim,
        "pricing_per_mtok": {m: {"input": p[0], "output": p[1]} for m, p in pricing_table().items()},
    }


@router.get("/audit", tags=["audit"])
async def audit_log(
    user: User = Depends(require("audit:read")),
    session: AsyncSession = Depends(get_session),
    action: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    query = select(AuditEvent).where(AuditEvent.organization_id == user.organization_id)
    if action:
        query = query.where(AuditEvent.action.startswith(action))
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    rows = (await session.scalars(query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit).offset(offset))).all()
    return {"items": [audit_out(e) for e in rows], "total": total}
