"""External integration adapter boundary — GitHub, browser, future tools.

Adapters register capabilities and invoke through the existing tool executor /
IntegrationService. Do not create a parallel execution engine.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class IntegrationKind(StrEnum):
    GITHUB = "github"
    BROWSER = "browser"
    COMPUTER = "computer"
    OTHER = "other"


class CapabilityRisk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IntegrationCapability(BaseModel):
    id: str
    name: str
    description: str
    read_only: bool = True
    permission_scopes: list[str] = Field(default_factory=list)
    risk: CapabilityRisk = CapabilityRisk.LOW
    requires_approval: bool = False
    idempotent: bool = True
    cancellable: bool = False
    enabled: bool = True


class IntegrationStatus(BaseModel):
    integration_id: str
    kind: IntegrationKind
    display_name: str
    enabled: bool
    connected: bool
    auth_configured: bool
    message: str
    capabilities: list[IntegrationCapability] = Field(default_factory=list)
    permission_scopes: list[str] = Field(default_factory=list)
    recent_errors: list[str] = Field(default_factory=list)


class IntegrationInvokeRequest(BaseModel):
    capability_id: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    project_id: UUID | None = None
    user_id: UUID | None = None
    execution_session_id: UUID | None = None
    approved: bool = False
    dry_run: bool = False
    timeout_seconds: int | None = None


class IntegrationInvokeResult(BaseModel):
    ok: bool
    executed: bool = False
    integration_id: str
    capability_id: str
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    message: str = ""
    audit_id: str | None = None
    requires_approval: bool = False
    untrusted_content: bool = False


class IntegrationAdapter(ABC):
    """One external system or controlled interaction surface."""

    id: str
    kind: IntegrationKind
    display_name: str

    @abstractmethod
    def list_capabilities(self) -> list[IntegrationCapability]:
        raise NotImplementedError

    @abstractmethod
    async def status(self, *, user_id: UUID | None = None) -> IntegrationStatus:
        raise NotImplementedError

    @abstractmethod
    async def invoke(self, request: IntegrationInvokeRequest) -> IntegrationInvokeResult:
        raise NotImplementedError

    async def cancel(self, audit_id: str) -> bool:
        return False
