"""File lease and queue integration tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_run import AgentRun
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.models.task import Task
from app.services import queue as queue_service
from app.services.leases import LeaseConflictError, acquire_leases, expire_stale_leases, release_leases


async def _session_with_task(db_session: AsyncSession) -> tuple[ExecutionSession, Task]:
    project = Project(name=f"Lease-{uuid.uuid4().hex[:6]}")
    db_session.add(project)
    await db_session.flush()
    session = ExecutionSession(
        project_id=project.id,
        request_text="test",
        mode="analyze",
        status="running",
        autonomy_level="1",
    )
    db_session.add(session)
    await db_session.flush()
    task = Task(project_id=project.id, execution_session_id=session.id, title="t")
    db_session.add(task)
    await db_session.flush()
    return session, task


async def _agent_run(db_session: AsyncSession, task: Task, session: ExecutionSession) -> AgentRun:
    run = AgentRun(
        task_id=task.id,
        execution_session_id=session.id,
        agent_type="backend_developer",
        status="running",
    )
    db_session.add(run)
    await db_session.flush()
    return run


@pytest.mark.asyncio
async def test_write_lease_conflict(db_session: AsyncSession) -> None:
    session, task = await _session_with_task(db_session)
    run_a = await _agent_run(db_session, task, session)
    run_b = await _agent_run(db_session, task, session)
    await acquire_leases(
        db_session,
        session_id=session.id,
        task_id=task.id,
        agent_run_id=run_a.id,
        holder_agent="backend_developer",
        read_paths=[],
        write_paths=["apps/api/app/main.py"],
    )
    with pytest.raises(LeaseConflictError):
        await acquire_leases(
            db_session,
            session_id=session.id,
            task_id=task.id,
            agent_run_id=run_b.id,
            holder_agent="frontend_developer",
            read_paths=[],
            write_paths=["apps/api/app/main.py"],
        )


@pytest.mark.asyncio
async def test_lease_expiration(db_session: AsyncSession) -> None:
    session, task = await _session_with_task(db_session)
    run = await _agent_run(db_session, task, session)
    leases = await acquire_leases(
        db_session,
        session_id=session.id,
        task_id=task.id,
        agent_run_id=run.id,
        holder_agent="backend_developer",
        read_paths=["README.md"],
        write_paths=[],
    )
    leases[0].expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db_session.flush()
    expired = await expire_stale_leases(db_session)
    assert expired == 1
    run2 = await _agent_run(db_session, task, session)
    await acquire_leases(
        db_session,
        session_id=session.id,
        task_id=task.id,
        agent_run_id=run2.id,
        holder_agent="documentation",
        read_paths=[],
        write_paths=["README.md"],
    )


@pytest.mark.asyncio
async def test_queue_duplicate_prevention(db_session: AsyncSession) -> None:
    key = f"dup:{uuid.uuid4()}"
    first = await queue_service.enqueue_job(
        db_session,
        job_type=queue_service.JOB_SCHEDULE_READY,
        payload={"execution_session_id": str(uuid.uuid4())},
        idempotency_key=key,
    )
    second = await queue_service.enqueue_job(
        db_session,
        job_type=queue_service.JOB_SCHEDULE_READY,
        payload={"execution_session_id": str(uuid.uuid4())},
        idempotency_key=key,
    )
    assert first is not None
    assert second is None


@pytest.mark.asyncio
async def test_execution_requires_ai_key(client: AsyncClient) -> None:
    project = (
        await client.post("/api/v1/projects", json={"name": "Orch Proj"})
    ).json()
    response = await client.post(
        "/api/v1/executions",
        json={
            "project_id": project["id"],
            "request_text": "Add authentication",
            "mode": "analyze",
        },
    )
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["detail"]


@pytest.mark.asyncio
async def test_release_leases(db_session: AsyncSession) -> None:
    session, task = await _session_with_task(db_session)
    run = await _agent_run(db_session, task, session)
    await acquire_leases(
        db_session,
        session_id=session.id,
        task_id=task.id,
        agent_run_id=run.id,
        holder_agent="backend_developer",
        read_paths=[],
        write_paths=["x.py"],
    )
    assert await release_leases(db_session, agent_run_id=run.id) == 1
