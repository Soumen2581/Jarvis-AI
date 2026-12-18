"""Persistent background proactive monitor & telemetry sampling loop (Milestone 2).

Runs inside the FastAPI lifespan when `PROACTIVE_ENABLED=true`,
`PROACTIVE_MONITOR_ENABLED=true`, and `DEVOS_ENV != "test"`.
Exposes honest runtime state (`running`, `last_tick_at`, `tick_count`,
`last_error`) so DevOS never claims continuous monitoring unless it is active.
"""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.services.proactive.monitor import run_monitor_pass, scan_system_health
from app.services.system_health import collect_runtime_health
from app.services.telemetry_history import (
    prune_old_telemetry_samples,
    record_telemetry_sample,
)

logger = get_logger("devos.proactive.loop")


class ProactiveMonitorLoop:
    def __init__(self, *, interval_seconds: int = 60, retention_days: int = 7) -> None:
        self.interval_seconds = max(10, int(interval_seconds))
        self.retention_days = max(1, int(retention_days))
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self.running: bool = False
        self.last_tick_at: datetime | None = None
        self.tick_count: int = 0
        self.last_error: str | None = None

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self.running = True
        self._task = asyncio.create_task(self._run(), name="devos-proactive-monitor")
        logger.info(
            "proactive_monitor_started",
            interval_seconds=self.interval_seconds,
            retention_days=self.retention_days,
        )

    async def stop(self) -> None:
        self.running = False
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None
        logger.info("proactive_monitor_stopped")

    def status(self) -> dict[str, Any]:
        return {
            "running": bool(self.running and self._task is not None and not self._task.done()),
            "interval_seconds": self.interval_seconds,
            "retention_days": self.retention_days,
            "tick_count": self.tick_count,
            "last_tick_at": self.last_tick_at.isoformat() if self.last_tick_at else None,
            "last_error": self.last_error,
        }

    async def run_once(self) -> None:
        cfg = get_settings()
        health = await collect_runtime_health(settings=cfg, check_core_stores=True)
        async with AsyncSessionLocal() as db:
            try:
                await record_telemetry_sample(db, health)
                await scan_system_health(db, health, settings=cfg)
                await run_monitor_pass(db)
                if self.tick_count % 30 == 0:
                    await prune_old_telemetry_samples(db, retention_days=self.retention_days)
                    from app.services.memory import archive_expired_memories

                    archived = await archive_expired_memories(db)
                    if archived:
                        logger.info("memory_expired_archived", count=archived)
                await db.commit()
            except Exception:
                await db.rollback()
                raise
        self.tick_count += 1
        self.last_tick_at = datetime.now(UTC)
        self.last_error = None

    async def _run(self) -> None:
        # Short initial delay so startup finishes cleanly before first tick.
        stop_ev = self._stop_event
        assert stop_ev is not None
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop_ev.wait(), timeout=5.0)
        while not stop_ev.is_set():
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"{exc.__class__.__name__}: {str(exc)[:180]}"
                logger.warning("proactive_monitor_tick_failed", error=self.last_error)
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stop_ev.wait(), timeout=float(self.interval_seconds))


_monitor_loop: ProactiveMonitorLoop | None = None


def get_monitor_loop() -> ProactiveMonitorLoop:
    global _monitor_loop
    if _monitor_loop is None:
        cfg = get_settings()
        _monitor_loop = ProactiveMonitorLoop(
            interval_seconds=cfg.proactive_tick_seconds,
            retention_days=cfg.telemetry_retention_days,
        )
    return _monitor_loop
