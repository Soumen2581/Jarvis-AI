"""Milestone 2 — System Awareness & Proactive Intelligence tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.command_audit import CommandAudit
from app.models.proactive import ProactiveEvent
from app.models.telemetry import TelemetrySample
from app.schemas.jarvis_platform import (
    AssistantOrbState,
    FeatureFlagsResponse,
    RuntimeHealthResponse,
    ServiceStatus,
    SystemTelemetry,
)
from app.schemas.project import ProjectCreate
from app.services.api_metrics import clear_api_metrics, record_api_request, snapshot_api_metrics
from app.services.proactive.monitor import scan_system_health
from app.services.projects import create_project
from app.services.system_health import _probe_external_storage
from app.services.telemetry_history import (
    prune_old_telemetry_samples,
    query_telemetry_history,
    record_telemetry_sample,
)


def _sample_health(
    *,
    disk_percent: float = 40.0,
    memory_percent: float = 50.0,
    external_mounted: bool | None = True,
    external_path: str | None = "/Volumes/Brainwavez",
    docker_containers: list[dict] | None = None,
    services: list[ServiceStatus] | None = None,
) -> RuntimeHealthResponse:
    return RuntimeHealthResponse(
        status="ok",
        orb_state=AssistantOrbState.IDLE,
        active_runtime="hermes",
        services=services
        or [
            ServiceStatus(name="devos_api", status="ok"),
            ServiceStatus(name="postgres", status="ok"),
            ServiceStatus(name="redis", status="ok"),
            ServiceStatus(name="hermes", status="ok", enabled=True),
            ServiceStatus(name="ollama", status="ok", enabled=True),
        ],
        telemetry=SystemTelemetry(
            platform="Darwin",
            machine="arm64",
            cpu_percent=12.5,
            memory_percent=memory_percent,
            disk_percent=disk_percent,
            disk_free_bytes=50 * 1024**3,
            external_storage_path=external_path,
            external_storage_mounted=external_mounted,
            external_storage_percent=55.0 if external_mounted else None,
            docker_available=True if docker_containers is not None else None,
            docker_containers=docker_containers or [],
            api_metrics={"p50_ms": 4.2, "p95_ms": 18.0, "requests_per_min": 6.0, "error_rate_percent": 0.0},
            source="psutil",
        ),
        flags=FeatureFlagsResponse(
            hermes_enabled=True,
            openjarvis_enabled=False,
            voice_enabled=True,
            voice_daemon_enabled=False,
            wake_word_enabled=False,
            desktop_actions_enabled=False,
            autonomous_execution_enabled=False,
            proactive_enabled=True,
        ),
    )


def test_api_metrics_rolling_window_and_percentiles() -> None:
    clear_api_metrics()
    empty = snapshot_api_metrics()
    assert empty["request_count"] == 0
    assert empty["p50_ms"] is None
    assert empty["error_rate_percent"] == 0.0

    for dur in (10.0, 20.0, 30.0, 40.0, 100.0):
        record_api_request(dur, 200)
    record_api_request(15.0, 404)
    record_api_request(50.0, 502)

    snap = snapshot_api_metrics(window_seconds=300)
    assert snap["request_count"] == 7
    assert snap["error_4xx"] == 1
    assert snap["error_5xx"] == 1
    assert snap["p50_ms"] is not None and 20.0 <= snap["p50_ms"] <= 40.0
    assert snap["p95_ms"] is not None and snap["p95_ms"] >= 50.0
    assert snap["error_rate_percent"] == round((1 / 7) * 100.0, 2)


def test_external_storage_probe_handles_missing_and_disabled(tmp_path: Path) -> None:
    svc_off, fields_off = _probe_external_storage("")
    assert svc_off.status == "disabled"
    assert fields_off["external_storage_mounted"] is None

    svc_missing, fields_missing = _probe_external_storage(str(tmp_path / "unmounted-drive"))
    assert svc_missing.status == "offline"
    assert fields_missing["external_storage_mounted"] is False

    mounted_dir = tmp_path / "ext"
    mounted_dir.mkdir()
    (mounted_dir / "marker").write_text("ok", encoding="utf-8")
    svc_ok, fields_ok = _probe_external_storage(str(mounted_dir))
    assert svc_ok.status == "ok"
    assert fields_ok["external_storage_mounted"] is True
    assert fields_ok["external_storage_free_bytes"] > 0


@pytest.mark.asyncio
async def test_telemetry_history_record_query_and_prune(
    db_session: AsyncSession, client: AsyncClient
) -> None:
    h = _sample_health(
        docker_containers=[
            {"name": "pg", "state": "running", "status": "Up", "image": "pg", "restart_count": 0},
            {"name": "old", "state": "exited", "status": "Exited", "image": "x", "restart_count": 0},
        ]
    )
    await record_telemetry_sample(db_session, h)
    await record_telemetry_sample(db_session, h)
    # Add an old sample beyond retention
    db_session.add(
        TelemetrySample(
            recorded_at=datetime.now(UTC) - timedelta(days=10),
            overall_status="ok",
            cpu_percent=1.0,
        )
    )
    await db_session.commit()

    res = await client.get("/api/v1/jarvis/telemetry/history?window=1h")
    assert res.status_code == 200
    data = res.json()
    assert data["window"] == "1h"
    assert data["count"] == 2
    assert data["samples"][0]["docker_running"] == 1
    assert data["samples"][0]["docker_total"] == 2

    deleted = await prune_old_telemetry_samples(db_session, retention_days=7)
    await db_session.commit()
    assert deleted == 1


@pytest.mark.asyncio
async def test_scan_system_health_deduplicates_alerts(db_session: AsyncSession) -> None:
    cfg = Settings(
        _env_file=None,
        DEVOS_ENV="test",
        ALERT_DISK_WARN_PERCENT=90.0,
        ALERT_DISK_CRITICAL_PERCENT=95.0,
        ALERT_MEMORY_WARN_PERCENT=88.0,
    )
    unhealthy = _sample_health(
        disk_percent=92.5,
        memory_percent=91.0,
        external_mounted=False,
        docker_containers=[
            {
                "name": "worker-1",
                "state": "restarting",
                "status": "Restarting",
                "image": "devos",
                "restart_count": 4,
            }
        ],
        services=[
            ServiceStatus(name="devos_api", status="ok"),
            ServiceStatus(name="postgres", status="ok"),
            ServiceStatus(name="redis", status="offline", enabled=True, detail="ConnectionRefused"),
        ],
    )

    first = await scan_system_health(db_session, unhealthy, settings=cfg)
    await db_session.flush()
    types = {e.event_type for e in first}
    assert types == {
        "system.disk.high",
        "system.memory.high",
        "system.storage.unmounted",
        "system.service.offline",
        "system.docker.restart_loop",
    }

    # Second tick in the same hour must produce ZERO duplicate alerts
    second = await scan_system_health(db_session, unhealthy, settings=cfg)
    assert second == []
    total = list((await db_session.execute(select(ProactiveEvent))).scalars().all())
    assert len(total) == 5


@pytest.mark.asyncio
async def test_git_status_tests_recent_and_proactive_monitor_endpoints(
    client: AsyncClient, db_session: AsyncSession, tmp_path: Path
) -> None:
    project = await create_project(
        db_session, ProjectCreate(name="UnmountedProj", local_path=str(tmp_path / "nope"))
    )
    db_session.add(
        CommandAudit(
            project_id=project.id,
            argv=["pytest", "-q"],
            cwd=str(tmp_path),
            status="succeeded",
            exit_code=0,
            stdout="1 passed",
            stderr="",
        )
    )
    await db_session.commit()

    git_res = await client.get("/api/v1/jarvis/git/status")
    assert git_res.status_code == 200
    gdata = git_res.json()
    assert gdata["count"] == 1
    assert gdata["repositories"][0]["repo"]["available"] is False

    tests_res = await client.get("/api/v1/jarvis/tests/recent")
    assert tests_res.status_code == 200
    tdata = tests_res.json()
    assert len(tdata["commands"]) == 1
    assert tdata["commands"][0]["argv"] == ["pytest", "-q"]
    assert tdata["commands"][0]["exit_code"] == 0

    pro_res = await client.get("/api/v1/proactive/status")
    assert pro_res.status_code == 200
    pdata = pro_res.json()
    assert "monitor_running" in pdata
    assert pdata["monitor_running"] is False  # disabled in test env
    assert "tick_count" in pdata["monitor"]
