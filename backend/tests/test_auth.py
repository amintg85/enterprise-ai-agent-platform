import time

import jwt
import pytest

from app.config import settings


async def test_liveness_and_readiness(client):
    assert (await client.get("/api/health")).json()["status"] == "ok"
    ready = await client.get("/api/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"].startswith("ok")


async def test_security_headers_and_request_id(client):
    response = await client.get("/api/health", headers={"X-Request-ID": "trace-123"})
    assert response.headers["x-request-id"] == "trace-123"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


async def test_login_returns_session_with_permissions(client):
    response = await client.post("/api/auth/login", json={"email": "demo@relayops.dev", "password": "RelayOps-demo-2026"})
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["role"] == "owner"
    assert body["organization"]["name"] == "Meridian Freight"
    assert "approvals:decide" in body["permissions"]
    assert "password_hash" not in body["user"]


async def test_login_rejects_bad_password(client):
    response = await client.post("/api/auth/login", json={"email": "demo@relayops.dev", "password": "wrong-password-1"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


async def test_unknown_user_gets_same_error(client):
    response = await client.post("/api/auth/login", json={"email": "nobody@relayops.dev", "password": "wrong-password-1"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


@pytest.mark.parametrize(
    "path",
    [
        "/api/agents",
        "/api/workflows",
        "/api/runs",
        "/api/approvals",
        "/api/analytics/overview",
        "/api/knowledge/documents",
        "/api/org/members",
        "/api/audit",
        "/api/auth/me",
    ],
)
async def test_private_routes_require_auth(client, path):
    assert (await client.get(path)).status_code == 401


async def test_rejects_tampered_and_expired_tokens(client, owner):
    token = owner["Authorization"].split()[1]
    claims = jwt.decode(token, options={"verify_signature": False})
    forged = jwt.encode({**claims, "role": "owner"}, "not-the-real-secret-but-long-enough-0123456789", algorithm="HS256")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})).status_code == 401
    expired = jwt.encode({**claims, "exp": int(time.time()) - 10}, settings.secret_key.get_secret_value(), algorithm="HS256")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})).status_code == 401


async def test_token_bound_to_organization(client, owner):
    """A validly signed token whose org claim no longer matches the user is refused."""
    token = owner["Authorization"].split()[1]
    claims = jwt.decode(token, options={"verify_signature": False})
    moved = jwt.encode({**claims, "org": claims["org"] + 1}, settings.secret_key.get_secret_value(), algorithm="HS256")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {moved}"})).status_code == 401


async def test_register_creates_isolated_workspace(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "founder@newco.example", "password": "Sup3r-secure-pass", "name": "New Founder", "organization_name": "NewCo Ops"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["role"] == "owner"
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert (await client.get("/api/agents", headers=headers)).json()["items"] == []
    assert (await client.get("/api/workflows", headers=headers)).json()["items"] == []
    duplicate = await client.post(
        "/api/auth/register",
        json={"email": "founder@newco.example", "password": "Sup3r-secure-pass", "name": "Again", "organization_name": "Other"},
    )
    assert duplicate.status_code == 409


async def test_register_rejects_weak_password(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "weak@newco.example", "password": "onlyletters", "name": "Weak", "organization_name": "Weak Co"},
    )
    assert response.status_code == 422


async def test_login_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit_per_minute", 3)
    email = f"ratelimit-{time.time_ns()}@relayops.dev"
    codes = [(await client.post("/api/auth/login", json={"email": email, "password": "bad-password-9"})).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401]
    assert codes[3:] == [429, 429]


async def test_oauth2_token_endpoint_for_swagger(client):
    response = await client.post("/api/auth/token", data={"username": "viewer@relayops.dev", "password": "RelayOps-demo-2026"})
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
