"""Execution / orchestration schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ExecutionMode, ExecutionStatus, TaskPriority


class PlanTaskSpec(BaseModel):
    key: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_\-]+$")
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1)
    agent: str = Field(min_length=1, max_length=64)
    depends_on: list[str] = Field(default_factory=list)
    priority: TaskPriority = TaskPriority.MEDIUM
    files_read: list[str] = Field(default_factory=list)
    files_write: list[str] = Field(default_factory=list)
    rationale: str = ""

    @field_validator("depends_on", "files_read", "files_write", mode="before")
    @classmethod
    def ensure_list(cls, value: object) -> object:
        return value or []


class ExecutionPlan(BaseModel):
    summary: str = Field(min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    tasks: list[PlanTaskSpec] = Field(min_length=1)

    @field_validator("tasks")
    @classmethod
    def unique_keys(cls, tasks: list[PlanTaskSpec]) -> list[PlanTaskSpec]:
        keys = [t.key for t in tasks]
        if len(keys) != len(set(keys)):
            raise ValueError("Plan task keys must be unique")
        keyset = set(keys)
        for task in tasks:
            for dep in task.depends_on:
                if dep not in keyset:
                    raise ValueError(f"Unknown dependency '{dep}' for task '{task.key}'")
                if dep == task.key:
                    raise ValueError(f"Task '{task.key}' cannot depend on itself")
        return tasks


class ExecutionCreate(BaseModel):
    project_id: UUID
    request_text: str = Field(min_length=3, max_length=8000)
    mode: ExecutionMode = ExecutionMode.ANALYZE


class ExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    request_text: str
    mode: ExecutionMode
    status: ExecutionStatus
    plan_json: dict[str, Any] | None
    context_snapshot: dict[str, Any]
    error: str | None
    autonomy_level: str
    approved_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ExecutionDetail(ExecutionRead):
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    dependencies: list[dict[str, Any]] = Field(default_factory=list)
    agent_runs: list[dict[str, Any]] = Field(default_factory=list)
    recent_events: list[dict[str, Any]] = Field(default_factory=list)
    worktree: dict[str, Any] | None = None
    changeset: dict[str, Any] | None = None
    reviews: list[dict[str, Any]] = Field(default_factory=list)
    command_audits: list[dict[str, Any]] = Field(default_factory=list)


class AgentEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    execution_session_id: UUID
    sequence: int
    event_type: str
    message: str
    task_id: UUID | None
    agent_run_id: UUID | None
    payload: dict[str, Any]
    created_at: datetime


class AgentResult(BaseModel):
    summary: str
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    proposed_changes: list[dict[str, Any]] = Field(default_factory=list)
    files_considered: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    blocked: bool = False
    block_reason: str | None = None
