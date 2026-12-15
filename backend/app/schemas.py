from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Role = Literal["owner", "admin", "builder", "viewer"]
Provider = Literal["anthropic", "openai"]
Capability = Literal["classifier", "researcher", "writer", "reviewer", "general"]


def _password(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("Password must be at most 72 bytes")
    if value.isalpha() or value.isdigit():
        raise ValueError("Password must mix letters with numbers or symbols")
    return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=72)
    name: str = Field(min_length=2, max_length=120)
    organization_name: str = Field(min_length=2, max_length=120)

    _check = field_validator("password")(_password)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    organization_id: int
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    plan: str
    is_demo: bool
    monthly_budget_usd: float
    created_at: datetime


class SessionOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
    organization: OrganizationOut
    permissions: list[str]


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    monthly_budget_usd: float | None = Field(default=None, ge=0, le=1_000_000)


class MemberCreate(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    role: Role = "viewer"
    password: str = Field(min_length=10, max_length=72)

    _check = field_validator("password")(_password)


class MemberUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


class AgentIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    capability: Capability = "general"
    provider: Provider = "anthropic"
    model: str = Field(default="claude-opus-5-5", min_length=2, max_length=120, pattern=r"^[A-Za-z0-9._:/-]+$")
    system_prompt: str = Field(default="", max_length=8000)
    use_knowledge: bool = False
    knowledge_top_k: int = Field(default=4, ge=1, le=10)
    max_tokens: int = Field(default=16000, ge=256, le=64000)
    max_retries: int = Field(default=2, ge=0, le=5)
    timeout_seconds: int = Field(default=60, ge=5, le=600)
    enabled: bool = True


class AgentOut(AgentIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime


class WorkflowIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    status: Literal["draft", "active", "archived"] = "draft"
    definition: dict[str, Any] = Field(default_factory=lambda: {"nodes": [], "edges": []})

    @field_validator("definition")
    @classmethod
    def _shape(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value.get("nodes", []), list) or not isinstance(value.get("edges", []), list):
            raise ValueError("definition must contain 'nodes' and 'edges' lists")
        if len(value.get("nodes", [])) > 60 or len(value.get("edges", [])) > 150:
            raise ValueError("definition is too large (max 60 nodes / 150 edges)")
        return {
            "nodes": value.get("nodes", []),
            "edges": value.get("edges", []),
            **({"viewport": value["viewport"]} if "viewport" in value else {}),
        }


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    status: str
    definition: dict[str, Any]
    version: int
    created_at: datetime
    updated_at: datetime


class RunCreate(BaseModel):
    workflow_id: int
    input: dict[str, Any] = Field(default_factory=dict)

    @field_validator("input")
    @classmethod
    def _bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(str(value)) > 20000:
            raise ValueError("input is too large (max 20,000 characters)")
        return value


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=2000)


class DocumentText(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=20)


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
