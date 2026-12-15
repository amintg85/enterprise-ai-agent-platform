import time
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import cache
from .config import INSECURE_DEFAULT_SECRET, settings
from .db import Base, engine
from .logging_config import configure_logging, log
from .orchestrator import recover_interrupted_runs
from .request_context import client_ip_var, request_id_var
from .routers import agents, analytics, approvals, auth, knowledge, org, runs, system, workflows

configure_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.secret_key.get_secret_value() == INSECURE_DEFAULT_SECRET:
        log.warning("security.default_secret", hint="Set RELAYOPS_SECRET_KEY; the default is for local development only")
    if settings.auto_create_schema:
        async with engine.begin() as conn:
            if engine.dialect.name == "postgresql":
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.create_all)
    recovered = await recover_interrupted_runs()
    if recovered:
        log.warning("runs.recovered", count=recovered)
    if settings.seed_demo_data:
        from .seed import seed_demo

        if await seed_demo():
            log.info("demo.ready", login="demo@relayops.dev")
    await cache.get_redis()
    log.info("api.started", environment=settings.environment, database=engine.dialect.name, llm_mode=settings.llm_mode)
    yield
    await cache.close()
    await engine.dispose()


app = FastAPI(
    title="RelayOps API",
    version=settings.version,
    description="Enterprise AI agent and workflow automation platform: multi-tenant RBAC, LangGraph orchestration, "
    "RAG over pgvector, human-in-the-loop approvals and cost/latency observability.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request_id = request_id[:64]
    client_ip = request.headers.get("x-real-ip") or (request.client.host if request.client else None)
    request_id_var.set(request_id)
    client_ip_var.set(client_ip)
    structlog.contextvars.bind_contextvars(request_id=request_id)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        structlog.contextvars.clear_contextvars()
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    if not request.url.path.startswith(("/docs", "/redoc")):
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if request.url.path not in ("/api/health", "/api/health/ready"):
        log.info(
            "http.request", method=request.method, path=request.url.path, status=response.status_code, ms=elapsed, request_id=request_id
        )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(
        status_code=422, content={"detail": errors[0]["message"] if len(errors) == 1 else "Invalid request", "errors": errors}
    )


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("http.unhandled", path=request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": request_id_var.get()})


for module in (system, auth, org, agents, workflows, runs, approvals, knowledge, analytics):
    app.include_router(module.router)
