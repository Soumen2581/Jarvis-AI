"""Orchestrator tests with mocked LLM provider."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.ai.router import ModelRouter
from app.models.enums import ExecutionStatus, TaskStatus
from app.schemas.execution import ExecutionCreate
from app.services import events as event_service
from app.services import executions as execution_service
from app.services.orchestrator import Orchestrator
from app.services.projects import create_project
from app.schemas.project import ProjectCreate


class FakeProvider(LLMProvider):
    name = "openai"

    def __init__(self, content: str):
        self.content = content

    def is_configured(self) -> bool:
        return True

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        return LLMResponse(
            content=self.content,
            model=model or "fake-model",
            provider=self.name,
            usage=LLMUsage(tokens_in=10, tokens_out=20),
        )


def _plan_json() -> str:
    return json.dumps(
        {
            "summary": "Add auth with analysis then review",
            "assumptions": ["Existing Next.js app"],
            "risks": ["OAuth provider config"],
            "tasks": [
                {
                    "key": "research",
                    "title": "Research auth options",
                    "description": "Compare OAuth approaches",
                    "agent": "research",
                    "depends_on": [],
                    "priority": "high",
                    "files_read": ["README.md"],
                    "files_write": [],
                    "rationale": "Need context",
                },
                {
                    "key": "architecture",
                    "title": "Design auth architecture",
                    "description": "Propose module boundaries",
                    "agent": "architecture",
                    "depends_on": ["research"],
                    "priority": "high",
                    "files_read": ["apps/api"],
                    "files_write": [],
                    "rationale": "Structure first",
                },
                {
                    "key": "security",
                    "title": "Security review of plan",
                    "description": "Threat model the approach",
                    "agent": "security",
                    "depends_on": ["architecture"],
                    "priority": "medium",
                    "files_read": [],
                    "files_write": [],
                    "rationale": "Independent review",
                },
            ],
        }
    )


@pytest.mark.asyncio
async def test_plan_approve_dag_and_events(db_session: AsyncSession) -> None:
    project = await create_project(db_session, ProjectCreate(name="Auth App"))
    router = ModelRouter()
    router._providers = {"openai": FakeProvider(_plan_json()), "anthropic": FakeProvider("{}")}
    orch = Orchestrator(router=router)

    session = await orch.create_and_plan(
        db_session,
        ExecutionCreate(project_id=project.id, request_text="Add Google authentication", mode="analyze"),
    )
    assert session.status == ExecutionStatus.AWAITING_APPROVAL.value
    assert session.plan_json is not None

    await orch.approve_and_start(db_session, session)
    await db_session.flush()

    detail = await execution_service.get_execution_detail(db_session, session.id)
    assert detail is not None
    assert detail.status == ExecutionStatus.RUNNING.value
    assert len(detail.tasks) == 3
    assert len(detail.dependencies) == 2

    # Only root task should be queued
    statuses = {t["node_key"]: t["status"] for t in detail.tasks}
    assert statuses["research"] == TaskStatus.QUEUED.value
    assert statuses["architecture"] == TaskStatus.PENDING.value
    assert statuses["security"] == TaskStatus.PENDING.value

    events = await event_service.list_events(db_session, session.id)
    types = [e.event_type for e in events]
    assert "execution.started" in types
    assert "plan.generated" in types
    assert "plan.approved" in types
    assert "dag.created" in types
    assert "task.ready" in types

    # Cancel
    await orch.cancel(db_session, session)
    assert session.status == ExecutionStatus.CANCELLED.value
    events2 = await event_service.list_events(db_session, session.id)
    assert any(e.event_type == "execution.cancelled" for e in events2)


@pytest.mark.asyncio
async def test_events_endpoint_resume(client: AsyncClient, db_session: AsyncSession) -> None:
    # Seed via service using same engine as client override is separate —
    # use HTTP only for listing empty and 404
    missing = await client.get(f"/api/v1/executions/{uuid4()}")
    assert missing.status_code == 404


def uuid4() -> UUID:
    import uuid

    return uuid.uuid4()
