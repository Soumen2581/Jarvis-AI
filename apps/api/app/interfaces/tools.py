"""Tool execution boundary with explicit permission checks."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ToolInvocation(BaseModel):
    tool_id: str
    agent_id: str | None = None
    execution_session_id: UUID | None = None
    task_id: UUID | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    dry_run: bool = False


class ToolResult(BaseModel):
    tool_id: str
    ok: bool
    executed: bool = False
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    message: str = ""


class ToolExecutor(ABC):
    @abstractmethod
    async def invoke(self, invocation: ToolInvocation) -> ToolResult:
        raise NotImplementedError
