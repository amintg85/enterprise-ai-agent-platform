"""Test configuration.

By default the suite runs against a throw-away SQLite database with Redis disabled. Set
RELAYOPS_TEST_DATABASE_URL (PostgreSQL+pgvector) and RELAYOPS_TEST_REDIS_URL to run the same suite as
integration tests against real infrastructure; the database is reset at the start of the session.
"""

import os
import secrets
import tempfile

_tmp = tempfile.mkdtemp(prefix="relayops-test-")
os.environ["RELAYOPS_DATABASE_URL"] = os.environ.get("RELAYOPS_TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{_tmp}/test.db"
os.environ["RELAYOPS_REDIS_URL"] = os.environ.get("RELAYOPS_TEST_REDIS_URL", "")
os.environ.update(
    {
        "RELAYOPS_ENVIRONMENT": "test",
        "RELAYOPS_LLM_MODE": "demo",
        "RELAYOPS_DEMO_LATENCY": "false",
        "RELAYOPS_SEED_DEMO_DATA": "true",
        "RELAYOPS_AUTO_CREATE_SCHEMA": "true",
        "RELAYOPS_SECRET_KEY": secrets.token_hex(32),
        "RELAYOPS_LOG_LEVEL": "WARNING",
    }
)

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app, lifespan  # noqa: E402
from app.seed import DEMO_PASSWORD  # noqa: E402

IS_POSTGRES = engine.dialect.name == "postgresql"


@pytest_asyncio.fixture(scope="session", autouse=True)
async def started_app():
    if IS_POSTGRES:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.drop_all)
    async with lifespan(app):
        yield app


@pytest_asyncio.fixture(scope="session")
async def client(started_app):
    async with AsyncClient(transport=ASGITransport(app=started_app), base_url="http://test") as c:
        yield c


_tokens: dict[str, str] = {}


async def login(client: AsyncClient, email: str, password: str = DEMO_PASSWORD) -> dict:
    if email not in _tokens:
        response = await client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        _tokens[email] = response.json()["access_token"]
    return {"Authorization": f"Bearer {_tokens[email]}"}


@pytest_asyncio.fixture(scope="session")
async def owner(client):
    return await login(client, "demo@relayops.dev")


@pytest_asyncio.fixture(scope="session")
async def admin(client):
    return await login(client, "admin@relayops.dev")


@pytest_asyncio.fixture(scope="session")
async def builder(client):
    return await login(client, "builder@relayops.dev")


@pytest_asyncio.fixture(scope="session")
async def viewer(client):
    return await login(client, "viewer@relayops.dev")


@pytest_asyncio.fixture(scope="session")
async def other_tenant(client):
    return await login(client, "owner@halcyon.example")


@pytest_asyncio.fixture(scope="session")
async def agent_ids(client, owner):
    items = (await client.get("/api/agents", headers=owner)).json()["items"]
    return {a["name"]: a["id"] for a in items}
