"""Phase 8 proactive — scheduler, events, autonomy, notifications (deterministic).

Does not claim live GitHub/webhook validation.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.proactive import ProactiveAutonomyLevel
from app.models.enums import ExecutionStatus
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.models.proactive import ProactiveSchedule
from app.services.notifications import create_notification
from app.services.proactive.autonomy import can_auto_execute, get_or_create_settings
from app.services.proactive.decision import evaluate_event
from app.services.proactive.engine import get_proactive_engine
from app.services.proactive.monitor import ingest_event
from app.services.proactive.scheduler import (
    claim_due_schedules,
    compute_next_run,
    create_schedule,
    enqueue_claimed_runs,
    pause_schedule,
)


@pytest.mark.asyncio
async def test_autonomy_default_level1_and_forbidden(db_session: AsyncSession):
    settings = await get_or_create_settings(db_session, user_id=None, project_id=None)
    assert settings.autonomy_level == ProactiveAutonomyLevel.LEVEL_1_RECOMMEND.value
    ok, reason = can_auto_execute(settings, action_category="notify.create")
    assert ok is False
    assert "LEVEL 1" in reason
    settings.autonomy_level = "3"
    settings.allowed_action_categories = ["notify.create"]
    ok2, _ = can_auto_execute(settings, action_category="notify.create")
    assert ok2 is True
    ok3, reason3 = can_auto_execute(settings, action_category="git.merge")
    assert ok3 is False
    assert "never" in reason3.lower()


@pytest.mark.asyncio
async def test_scheduler_timezone_and_missed_recovery(db_session: AsyncSession):
    project = Project(name="ProactiveSched")
    db_session.add(project)
    await db_session.flush()

    schedule = await create_schedule(
        db_session,
        name="Health",
        kind="interval",
        workflow_type="health_report",
        project_id=project.id,
        interval_seconds=60,
        timezone="America/New_York",
    )
    assert schedule.next_run_at is not None

    # Simulate missed run
    schedule.next_run_at = datetime.now(UTC) - timedelta(minutes=5)
    schedule.last_run_at = datetime.now(UTC) - timedelta(minutes=10)
    await db_session.flush()

    nxt = compute_next_run(schedule, after=datetime.now(UTC))
    assert nxt is not None
    assert nxt > datetime.now(UTC)

    # Multi-worker claim
    claimed_a = await claim_due_schedules(db_session, worker_id="w1", limit=5)
    assert any(c.id == schedule.id for c in claimed_a)
    claimed_b = await claim_due_schedules(db_session, worker_id="w2", limit=5)
    assert all(c.id != schedule.id for c in claimed_b)


@pytest.mark.asyncio
async def test_schedule_run_and_pause(db_session: AsyncSession):
    project = Project(name="HealthProj")
    db_session.add(project)
    await db_session.flush()
    schedule = await create_schedule(
        db_session,
        name="Daily",
        kind="interval",
        workflow_type="health_report",
        project_id=project.id,
        interval_seconds=3600,
    )
    schedule.next_run_at = datetime.now(UTC) - timedelta(seconds=1)
    await db_session.flush()

    claimed = await claim_due_schedules(db_session, worker_id="tester")
    runs = await enqueue_claimed_runs(db_session, claimed, worker_id="tester")
    assert runs

    engine = get_proactive_engine(db_session)
    result = await engine.run_schedule(
        schedule_id=schedule.id, run_id=runs[0].id, worker_id="tester"
    )
    assert result["ok"] is True
    assert result["result"]["executed"] is True

    paused = await pause_schedule(db_session, schedule.id)
    assert paused is not None and paused.paused is True


@pytest.mark.asyncio
async def test_duplicate_event_prevention(db_session: AsyncSession):
    first = await ingest_event(
        db_session,
        source="executions",
        event_type="execution.failed",
        title="fail",
        dedupe_key="dup-key-1",
        untrusted=False,
    )
    second = await ingest_event(
        db_session,
        source="executions",
        event_type="execution.failed",
        title="fail",
        dedupe_key="dup-key-1",
        untrusted=False,
    )
    assert first is not None
    assert second is None


@pytest.mark.asyncio
async def test_recommendation_provenance_and_dedupe(db_session: AsyncSession):
    project = Project(name="RecProj")
    db_session.add(project)
    await db_session.flush()
    event = await ingest_event(
        db_session,
        source="agents",
        event_type="agent.error",
        title="Agent blew up",
        body="boom",
        dedupe_key=f"agent:{uuid4()}",
        project_id=project.id,
        severity="high",
        untrusted=False,
    )
    assert event is not None
    rec1 = await evaluate_event(db_session, event)
    assert rec1 is not None
    assert rec1.provenance.rationale
    assert rec1.provenance.signals
    rec2 = await evaluate_event(db_session, event)
    assert rec2 is not None
    assert rec2.id == rec1.id


@pytest.mark.asyncio
async def test_notification_dedupe(db_session: AsyncSession):
    n1 = await create_notification(
        db_session,
        title="t",
        body="b",
        category="system",
        dedupe_key="n-dup-1",
    )
    n2 = await create_notification(
        db_session,
        title="t",
        body="b",
        category="system",
        dedupe_key="n-dup-1",
    )
    assert n1 is not None
    assert n2 is None


@pytest.mark.asyncio
async def test_failed_execution_monitor_to_recommendation(db_session: AsyncSession):
    project = Project(name="FailMon")
    db_session.add(project)
    await db_session.flush()
    session = ExecutionSession(
        project_id=project.id,
        request_text="do something",
        status=ExecutionStatus.FAILED.value,
        error="unit test failure",
        mode="analyze",
        autonomy_level="1",
    )
    db_session.add(session)
    await db_session.flush()

    engine = get_proactive_engine(db_session)
    tick = await engine.tick(worker_id="test")
    assert tick["ok"] is True
    assert tick["monitor"]["ingested"]["failed_executions"] >= 1
    assert tick["monitor"]["recommendations"] >= 1


@pytest.mark.asyncio
async def test_cron_daily_timezone():
    schedule = ProactiveSchedule(
        name="cron",
        kind="cron",
        cron_expr="daily:09:30",
        timezone="UTC",
        workflow_type="health_report",
    )
    after = datetime(2026, 11, 24, 8, 0, tzinfo=UTC)
    nxt = compute_next_run(schedule, after=after)
    assert nxt is not None
    assert nxt.hour == 9 and nxt.minute == 30


@pytest.mark.asyncio
async def test_api_proactive_center(client: AsyncClient, db_session: AsyncSession):
    project = Project(name="APIProactive")
    db_session.add(project)
    await db_session.commit()

    status = await client.get("/api/v1/proactive/status")
    assert status.status_code == 200
    assert status.json()["default_autonomy_level"] == "1"
    assert status.json()["level4_implemented"] is False

    bad = await client.put(
        "/api/v1/proactive/settings",
        json={"autonomy_level": "4"},
    )
    assert bad.status_code == 400

    ok = await client.put(
        "/api/v1/proactive/settings",
        json={"autonomy_level": "1", "monitoring_enabled": True, "project_id": str(project.id)},
    )
    assert ok.status_code == 200

    created = await client.post(
        "/api/v1/proactive/schedules",
        json={
            "name": "API Health",
            "kind": "interval",
            "workflow_type": "health_report",
            "project_id": str(project.id),
            "interval_seconds": 120,
        },
    )
    assert created.status_code == 201
    sid = created.json()["id"]

    paused = await client.post(f"/api/v1/proactive/schedules/{sid}/pause")
    assert paused.status_code == 200
    assert paused.json()["paused"] is True

    tick = await client.post("/api/v1/proactive/tick")
    assert tick.status_code == 200

    events = await client.get("/api/v1/proactive/events")
    assert events.status_code == 200
    notifs = await client.get("/api/v1/proactive/notifications")
    assert notifs.status_code == 200
