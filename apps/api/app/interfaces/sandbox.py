"""Sandbox execution boundary — stronger isolation can replace the adapter."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class SandboxRequest(BaseModel):
    argv: list[str] = Field(min_length=1)
    cwd: str
    timeout_seconds: int | None = None
    env: dict[str, str] = Field(default_factory=dict)
    execution_session_id: UUID | None = None
    project_id: UUID | None = None
    agent_run_id: UUID | None = None
    worktree_id: UUID | None = None
    cancel_check: bool = True


class SandboxResult(BaseModel):
    ok: bool
    executed: bool = False
    status: str
    argv: list[str]
    cwd: str
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    denial_reason: str | None = None
    audit_id: UUID | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class SandboxAdapter(ABC):
    """Run allow-listed commands inside an approved worktree only."""

    @abstractmethod
    async def run(self, request: SandboxRequest) -> SandboxResult:
        raise NotImplementedError

    @abstractmethod
    def describe(self) -> dict[str, Any]:
        raise NotImplementedError

    async def cancel(self, audit_id: UUID) -> bool:
        """Terminate a running command and its descendants if tracked."""
        return False
