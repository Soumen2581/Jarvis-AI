"""Persistence and querying for bounded historical telemetry samples."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.telemetry import TelemetrySample
from app.schemas.jarvis_platform import RuntimeHealthResponse

_WINDOW_DELTAS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "6h": timedelta(hours=6),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
}


async def record_telemetry_sample(
    db: AsyncSession,
    health: RuntimeHealthResponse,
) -> TelemetrySample:
    """Persist one measured RuntimeHealthResponse snapshot."""
    tel = health.telemetry
    api_m = tel.api_metrics or {}
    containers = tel.docker_containers or []
    docker_running = (
        sum(1 for c in containers if str(c.get("state") or "").lower() == "running")
        if tel.docker_available is not None
        else None
    )
    docker_total = len(containers) if tel.docker_available is not None else None

    row = TelemetrySample(
        recorded_at=datetime.now(UTC),
        overall_status=health.status,
        cpu_percent=tel.cpu_percent,
        memory_percent=tel.memory_percent,
        disk_percent=tel.disk_percent,
        external_disk_percent=tel.external_storage_percent,
        api_p50_ms=api_m.get("p50_ms"),
        api_p95_ms=api_m.get("p95_ms"),
        api_rpm=api_m.get("requests_per_min"),
        api_error_rate=api_m.get("error_rate_percent"),
        docker_running=docker_running,
        docker_total=docker_total,
        services_status={s.name: s.status for s in health.services},
    )
    db.add(row)
    await db.flush()
    return row


async def prune_old_telemetry_samples(db: AsyncSession, *, retention_days: int = 7) -> int:
    """Delete telemetry samples older than retention_days."""
    cutoff = datetime.now(UTC) - timedelta(days=max(1, retention_days))
    res = await db.execute(delete(TelemetrySample).where(TelemetrySample.recorded_at < cutoff))
    return int(res.rowcount or 0)


async def query_telemetry_history(
    db: AsyncSession,
    *,
    window: str = "1h",
    limit: int = 720,
) -> dict[str, Any]:
    """Return chronological telemetry samples within the requested window."""
    key = window if window in _WINDOW_DELTAS else "1h"
    since = datetime.now(UTC) - _WINDOW_DELTAS[key]
    rows = list(
        (
            await db.execute(
                select(TelemetrySample)
                .where(TelemetrySample.recorded_at >= since)
                .order_by(TelemetrySample.recorded_at.asc())
                .limit(max(1, min(limit, 2000)))
            )
        )
        .scalars()
        .all()
    )
    return {
        "window": key,
        "count": len(rows),
        "since": since.isoformat(),
        "samples": [
            {
                "id": str(r.id),
                "recorded_at": r.recorded_at.isoformat(),
                "overall_status": r.overall_status,
                "cpu_percent": r.cpu_percent,
                "memory_percent": r.memory_percent,
                "disk_percent": r.disk_percent,
                "external_disk_percent": r.external_disk_percent,
                "api_p50_ms": r.api_p50_ms,
                "api_p95_ms": r.api_p95_ms,
                "api_rpm": r.api_rpm,
                "api_error_rate": r.api_error_rate,
                "docker_running": r.docker_running,
                "docker_total": r.docker_total,
                "services_status": r.services_status or {},
            }
            for r in rows
        ],
    }
