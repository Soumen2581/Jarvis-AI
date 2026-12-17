"""Typed Pydantic contracts for the DevOS ↔ Hermes Agent integration."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class HermesRunRequest(BaseModel):
    """Request to launch an asynchronous Hermes Agent run via DevOS."""

    input: str = Field(..., min_length=1, max_length=32_000)
    conversation_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    model: str | None = Field(default=None, max_length=160)
    skill: str | None = Field(default=None, max_length=128)
    specialist: str | None = Field(default=None, max_length=64)
    instructions: str | None = Field(default=None, max_length=8_000)
    idempotency_key: str | None = Field(default=None, max_length=255)


class HermesApprovalRequest(BaseModel):
    """Operator approval decision for a pending Hermes Agent run action."""

    choice: Literal["once", "session", "always", "deny"]
    request_id: str | None = Field(default=None, max_length=256)
    resolve_all: bool = False
    confirm_permanent: bool = False
    tool_name: str | None = Field(default=None, max_length=256)


class HermesSteerRequest(BaseModel):
    """Mid-run steering guidance sent to an active Hermes run."""

    message: str = Field(..., min_length=1, max_length=8_000)


class HermesSkillSummary(BaseModel):
    """Normalized skill metadata returned by Hermes or the local curated library."""

    name: str
    description: str = ""
    source: Literal["hermes", "local_curated"] = "hermes"
    curated: bool = False
    tags: list[str] = Field(default_factory=list)
    version: str | None = None


class HermesStatusResponse(BaseModel):
    """Sanitized Hermes runtime status exposed to the J.A.R.V.I.S. frontend (never secrets)."""

    enabled: bool
    configured: bool
    active_runtime: str
    configured_runtime: str
    status: str  # ok | offline | disabled | error
    endpoint: str
    version: str | None = None
    model_name: str | None = None
    endpoints_count: int = 0
    features: dict[str, Any] = Field(default_factory=dict)
    detail: str | None = None
