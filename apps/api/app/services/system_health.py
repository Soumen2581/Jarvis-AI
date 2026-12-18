"""Aggregated runtime health & real host telemetry for DevOS JARVIS.

Never fabricates metrics or service availability: unavailable values are returned
as None and unreachable services are explicitly marked offline/degraded.
"""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import time
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.db.redis import get_redis, redis_ping
from app.db.session import AsyncSessionLocal
from app.integrations.hermes import HermesClient, HermesError
from app.integrations.openjarvis import (
    OllamaHealthClient,
    OpenJarvisAuthError,
    OpenJarvisClient,
    OpenJarvisError,
)
from app.schemas.jarvis_platform import (
    AssistantOrbState,
    FeatureFlagsResponse,
    RuntimeHealthResponse,
    ServiceStatus,
    SystemTelemetry,
)
from app.services.agent_runtime import resolve_active_runtime_name
from app.services.realtime_hub import get_event_hub


def get_feature_flags(settings: Settings | None = None) -> FeatureFlagsResponse:
    cfg = settings or get_settings()
    return FeatureFlagsResponse(
        hermes_enabled=cfg.hermes_enabled,
        openjarvis_enabled=cfg.openjarvis_enabled,
        voice_enabled=cfg.voice_enabled,
        voice_daemon_enabled=cfg.voice_daemon_enabled,
        wake_word_enabled=cfg.wake_word_enabled,
        desktop_actions_enabled=cfg.desktop_actions_enabled,
        autonomous_execution_enabled=cfg.autonomous_execution_enabled,
        proactive_enabled=cfg.proactive_enabled,
    )


def prime_telemetry() -> None:
    """Prime psutil's non-blocking CPU counter once at startup so first call isn't 0.0%."""
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        return
    psutil.cpu_percent(interval=None)


def collect_system_telemetry() -> SystemTelemetry:
    """Collect real host CPU/memory/disk metrics using psutil when installed."""
    sys_name = platform.system()
    machine = platform.machine()
    cpu_count = os.cpu_count()
    load_1m: float | None = None
    try:
        load_1m = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        load_1m = None

    disk_total: int | None = None
    disk_free: int | None = None
    disk_percent: float | None = None
    try:
        du = shutil.disk_usage("/")
        disk_total = du.total
        disk_free = du.free
        disk_percent = round(((du.total - du.free) / du.total) * 100.0, 1) if du.total else None
    except OSError:
        pass

    gpu_note: str | None = None
    if sys_name == "Darwin" and machine == "arm64":
        gpu_note = "Apple Silicon unified memory (Metal)"

    try:
        import psutil  # type: ignore[import-untyped]

        cpu_pct = float(psutil.cpu_percent(interval=None))
        vm = psutil.virtual_memory()
        return SystemTelemetry(
            platform=sys_name,
            machine=machine,
            cpu_count=cpu_count,
            cpu_percent=round(cpu_pct, 1),
            load_avg_1m=load_1m,
            memory_total_bytes=int(vm.total),
            memory_used_bytes=int(vm.used),
            memory_available_bytes=int(vm.available),
            memory_percent=round(float(vm.percent), 1),
            disk_total_bytes=disk_total,
            disk_free_bytes=disk_free,
            disk_percent=disk_percent,
            gpu_note=gpu_note,
            source="psutil",
        )
    except ImportError:
        return SystemTelemetry(
            platform=sys_name,
            machine=machine,
            cpu_count=cpu_count,
            load_avg_1m=load_1m,
            disk_total_bytes=disk_total,
            disk_free_bytes=disk_free,
            disk_percent=disk_percent,
            gpu_note=gpu_note,
            source="stdlib",
        )


async def _probe_database() -> ServiceStatus:
    started = time.perf_counter()
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return ServiceStatus(
            name="postgres",
            status="ok",
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
        )
    except Exception as exc:  # noqa: BLE001
        return ServiceStatus(
            name="postgres",
            status="offline",
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            detail=exc.__class__.__name__,
        )


async def _probe_redis() -> ServiceStatus:
    started = time.perf_counter()
    try:
        ok = await redis_ping()
        return ServiceStatus(
            name="redis",
            status="ok" if ok else "offline",
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
        )
    except Exception as exc:  # noqa: BLE001
        return ServiceStatus(
            name="redis",
            status="offline",
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            detail=exc.__class__.__name__,
        )


async def _probe_openjarvis(
    settings: Settings,
    client: OpenJarvisClient | None = None,
) -> ServiceStatus:
    if not settings.openjarvis_enabled:
        return ServiceStatus(
            name="openjarvis",
            status="disabled",
            enabled=False,
            endpoint=settings.openjarvis_base_url,
            detail="Set OPENJARVIS_ENABLED=true to enable",
        )
    oj = client or OpenJarvisClient.from_settings(settings)
    try:
        payload, latency_ms = await oj.health(timeout=3.0)
        return ServiceStatus(
            name="openjarvis",
            status="ok",
            enabled=True,
            endpoint=settings.openjarvis_base_url,
            latency_ms=latency_ms,
            metadata=payload if isinstance(payload, dict) else {},
        )
    except OpenJarvisAuthError as exc:
        return ServiceStatus(
            name="openjarvis",
            status="degraded",
            enabled=True,
            endpoint=settings.openjarvis_base_url,
            detail=str(exc),
        )
    except OpenJarvisError as exc:
        return ServiceStatus(
            name="openjarvis",
            status="offline",
            enabled=True,
            endpoint=settings.openjarvis_base_url,
            detail=str(exc),
        )


async def _probe_ollama(
    settings: Settings,
    client: OllamaHealthClient | None = None,
) -> tuple[ServiceStatus, str | None]:
    oc = client or OllamaHealthClient.from_settings(settings)
    started = time.perf_counter()
    try:
        tags = await oc.list_tags()
        running = await oc.list_running()
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        active = running[0] if running else None
        meta: dict[str, Any] = {
            "installed_count": len(tags),
            "running_models": running,
        }
        return (
            ServiceStatus(
                name="ollama",
                status="ok",
                enabled=True,
                endpoint=oc.host,
                latency_ms=latency_ms,
                metadata=meta,
            ),
            active,
        )
    except Exception as exc:  # noqa: BLE001
        return (
            ServiceStatus(
                name="ollama",
                status="offline",
                enabled=True,
                endpoint=oc.host,
                latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                detail=exc.__class__.__name__,
            ),
            None,
        )


def _voice_status(settings: Settings) -> ServiceStatus:
    if not settings.voice_daemon_enabled:
        return ServiceStatus(
            name="voice_daemon",
            status="disabled",
            enabled=False,
            detail="Push-to-talk REST enabled; desktop voice daemon disabled by default",
        )
    hub = get_event_hub()
    if hub.voice_daemon_online():
        return ServiceStatus(
            name="voice_daemon",
            status="ok",
            enabled=True,
            metadata={
                "last_heartbeat": hub.last_voice_heartbeat.isoformat()
                if hub.last_voice_heartbeat
                else None
            },
        )
    return ServiceStatus(
        name="voice_daemon",
        status="offline",
        enabled=True,
        detail="Waiting for desktop voice adapter heartbeat",
    )


async def _probe_hermes(
    cfg: Settings,
    hermes_client: HermesClient | None = None,
) -> ServiceStatus:
    if not cfg.hermes_enabled:
        return ServiceStatus(
            name="hermes",
            status="disabled",
            enabled=False,
            endpoint=cfg.hermes_base_url,
            detail="Set HERMES_ENABLED=true and HERMES_API_KEY to enable",
        )
    client = hermes_client or HermesClient.from_settings(cfg)
    started = time.perf_counter()
    try:
        data = await client.health()
        latency = round((time.perf_counter() - started) * 1000, 2)
        return ServiceStatus(
            name="hermes",
            status=str(data.get("status", "ok")),
            enabled=True,
            endpoint=cfg.hermes_base_url,
            latency_ms=latency,
            metadata={"platform": data.get("platform"), "version": data.get("version")},
        )
    except HermesError as exc:
        latency = round((time.perf_counter() - started) * 1000, 2)
        return ServiceStatus(
            name="hermes",
            status="offline",
            enabled=True,
            endpoint=cfg.hermes_base_url,
            latency_ms=latency,
            detail=str(exc)[:180],
        )


def _probe_external_storage(path_str: str) -> tuple[ServiceStatus, dict[str, Any]]:
    raw = (path_str or "").strip()
    if not raw:
        return (
            ServiceStatus(name="external_storage", status="disabled", enabled=False),
            {
                "external_storage_path": None,
                "external_storage_mounted": None,
                "external_storage_total_bytes": None,
                "external_storage_free_bytes": None,
                "external_storage_percent": None,
            },
        )
    target = Path(raw).expanduser()
    mounted = target.exists() and target.is_dir() and (os.path.ismount(target) or any(target.iterdir()) if target.exists() and target.is_dir() else False)
    if not mounted:
        return (
            ServiceStatus(
                name="external_storage",
                status="offline",
                enabled=True,
                endpoint=str(target),
                detail="External volume is not mounted",
            ),
            {
                "external_storage_path": str(target),
                "external_storage_mounted": False,
                "external_storage_total_bytes": None,
                "external_storage_free_bytes": None,
                "external_storage_percent": None,
            },
        )
    try:
        du = shutil.disk_usage(target)
        pct = round(((du.total - du.free) / du.total) * 100.0, 1) if du.total else None
        return (
            ServiceStatus(
                name="external_storage",
                status="ok",
                enabled=True,
                endpoint=str(target),
                metadata={
                    "free_gb": round(du.free / (1024**3), 1),
                    "total_gb": round(du.total / (1024**3), 1),
                    "used_percent": pct,
                },
            ),
            {
                "external_storage_path": str(target),
                "external_storage_mounted": True,
                "external_storage_total_bytes": du.total,
                "external_storage_free_bytes": du.free,
                "external_storage_percent": pct,
            },
        )
    except OSError as exc:
        return (
            ServiceStatus(
                name="external_storage",
                status="offline",
                enabled=True,
                endpoint=str(target),
                detail=str(exc)[:120],
            ),
            {
                "external_storage_path": str(target),
                "external_storage_mounted": False,
                "external_storage_total_bytes": None,
                "external_storage_free_bytes": None,
                "external_storage_percent": None,
            },
        )


async def _probe_docker() -> tuple[ServiceStatus, bool, list[dict[str, Any]]]:
    """Inspect Docker containers and restart counts without a shell (2s timeout)."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return (
            ServiceStatus(
                name="docker",
                status="offline",
                enabled=True,
                detail="docker CLI not installed",
            ),
            False,
            [],
        )
    started = time.perf_counter()
    try:
        proc = await asyncio.create_subprocess_exec(
            docker_bin,
            "ps",
            "-a",
            "--format",
            "{{.Names}}\t{{.State}}\t{{.Status}}\t{{.Image}}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=2.0)
        latency = round((time.perf_counter() - started) * 1000.0, 2)
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace").strip().splitlines()
            return (
                ServiceStatus(
                    name="docker",
                    status="offline",
                    enabled=True,
                    latency_ms=latency,
                    detail=(err[0] if err else "Docker daemon unavailable")[:140],
                ),
                False,
                [],
            )
        containers: list[dict[str, Any]] = []
        names: list[str] = []
        for line in stdout.decode("utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) < 4 or not parts[0].strip():
                continue
            name, state, status_txt, image = (p.strip() for p in parts[:4])
            names.append(name)
            containers.append(
                {
                    "name": name,
                    "state": state,
                    "status": status_txt,
                    "image": image,
                    "restart_count": 0,
                }
            )
        if names:
            try:
                iproc = await asyncio.create_subprocess_exec(
                    docker_bin,
                    "inspect",
                    "--format",
                    "{{.Name}}\t{{.RestartCount}}",
                    *names[:30],
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                iout, _ = await asyncio.wait_for(iproc.communicate(), timeout=2.0)
                if iproc.returncode == 0:
                    restarts: dict[str, int] = {}
                    for ln in iout.decode("utf-8", errors="replace").splitlines():
                        iparts = ln.split("\t")
                        if len(iparts) >= 2:
                            cname = iparts[0].strip().lstrip("/")
                            try:
                                restarts[cname] = int(iparts[1].strip())
                            except ValueError:
                                pass
                    for c in containers:
                        c["restart_count"] = restarts.get(c["name"], 0)
            except (OSError, asyncio.TimeoutError):
                pass

        running_count = sum(1 for c in containers if c["state"].lower() == "running")
        return (
            ServiceStatus(
                name="docker",
                status="ok",
                enabled=True,
                latency_ms=latency,
                metadata={"running": running_count, "total": len(containers)},
            ),
            True,
            containers,
        )
    except (OSError, asyncio.TimeoutError) as exc:
        return (
            ServiceStatus(
                name="docker",
                status="offline",
                enabled=True,
                latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                detail=exc.__class__.__name__,
            ),
            False,
            [],
        )


async def _probe_frontend(cfg: Settings) -> ServiceStatus:
    # Probe static /favicon.ico with HEAD so SSR pages never recurse back into /jarvis/health.
    base = f"http://127.0.0.1:{cfg.web_port}"
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.head(f"{base}/favicon.ico")
            if resp.status_code == 405:
                resp = await client.get(f"{base}/favicon.ico")
        latency = round((time.perf_counter() - started) * 1000.0, 2)
        return ServiceStatus(
            name="frontend",
            status="ok" if resp.status_code < 500 else "degraded",
            enabled=True,
            endpoint=base,
            latency_ms=latency,
            metadata={"http_status": resp.status_code},
        )
    except Exception as exc:  # noqa: BLE001
        return ServiceStatus(
            name="frontend",
            status="offline",
            enabled=True,
            endpoint=base,
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            detail=exc.__class__.__name__,
        )


async def _probe_worker() -> ServiceStatus:
    """Check Redis for active `devos:worker:*` heartbeats written by app.workers.runner."""
    started = time.perf_counter()
    try:
        redis = get_redis()
        keys = await redis.keys("devos:worker:*")
        latency = round((time.perf_counter() - started) * 1000.0, 2)
        worker_ids = [
            (k.decode("utf-8") if isinstance(k, bytes) else str(k)).removeprefix("devos:worker:")
            for k in (keys or [])
        ]
        if worker_ids:
            return ServiceStatus(
                name="worker",
                status="ok",
                enabled=True,
                latency_ms=latency,
                metadata={"active_workers": len(worker_ids), "worker_ids": worker_ids[:10]},
            )
        return ServiceStatus(
            name="worker",
            status="offline",
            enabled=True,
            latency_ms=latency,
            detail="No active worker heartbeat (run `python -m app.workers.runner`)",
            metadata={"active_workers": 0},
        )
    except Exception as exc:  # noqa: BLE001
        return ServiceStatus(
            name="worker",
            status="offline",
            enabled=True,
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            detail=exc.__class__.__name__,
        )


async def collect_runtime_health(
    *,
    settings: Settings | None = None,
    openjarvis_client: OpenJarvisClient | None = None,
    hermes_client: HermesClient | None = None,
    ollama_client: OllamaHealthClient | None = None,
    check_core_stores: bool = True,
    check_host_services: bool | None = None,
) -> RuntimeHealthResponse:
    from app.services.api_metrics import snapshot_api_metrics
    from app.services.proactive.background import get_monitor_loop

    cfg = settings or get_settings()
    flags = get_feature_flags(cfg)
    telemetry = collect_system_telemetry()
    telemetry.api_metrics = snapshot_api_metrics()
    active_runtime = resolve_active_runtime_name(cfg)
    run_host_probes = check_core_stores if check_host_services is None else check_host_services

    services: list[ServiceStatus] = [
        ServiceStatus(name="devos_api", status="ok", endpoint=f"http://{cfg.api_host}:{cfg.api_port}")
    ]
    if check_core_stores:
        db_status, redis_status, hermes_status, oj_status, (ollama_status, active_model) = await asyncio.gather(
            _probe_database(),
            _probe_redis(),
            _probe_hermes(cfg, hermes_client),
            _probe_openjarvis(cfg, openjarvis_client),
            _probe_ollama(cfg, ollama_client),
        )
        services.extend([db_status, redis_status, hermes_status, oj_status, ollama_status])
    else:
        hermes_status, oj_status, (ollama_status, active_model) = await asyncio.gather(
            _probe_hermes(cfg, hermes_client),
            _probe_openjarvis(cfg, openjarvis_client),
            _probe_ollama(cfg, ollama_client),
        )
        services.extend([hermes_status, oj_status, ollama_status])

    if run_host_probes:
        ext_status, ext_fields = _probe_external_storage(cfg.external_storage_path)
        for k, v in ext_fields.items():
            setattr(telemetry, k, v)
        (docker_status, docker_ok, docker_containers), frontend_status, worker_status = (
            await asyncio.gather(
                _probe_docker(),
                _probe_frontend(cfg),
                _probe_worker(),
            )
        )
        telemetry.docker_available = docker_ok
        telemetry.docker_containers = docker_containers
        services.extend([ext_status, docker_status, frontend_status, worker_status])

    services.append(_voice_status(cfg))

    core_bad = any(
        s.name in {"postgres", "redis"} and s.status != "ok" for s in services
    )
    runtime_bad = (hermes_status.enabled and hermes_status.status != "ok") or (
        oj_status.enabled and oj_status.status != "ok"
    )
    if core_bad:
        overall = "degraded"
        orb = AssistantOrbState.OFFLINE
    elif runtime_bad:
        overall = "degraded"
        orb = AssistantOrbState.ERROR
    elif (cfg.hermes_enabled or cfg.openjarvis_enabled) and ollama_status.status != "ok":
        overall = "degraded"
        orb = AssistantOrbState.OFFLINE
    else:
        overall = "ok"
        live_orb = get_event_hub().orb_state
        orb = live_orb if live_orb != AssistantOrbState.OFFLINE else AssistantOrbState.IDLE

    return RuntimeHealthResponse(
        status=overall,
        orb_state=orb,
        active_runtime=active_runtime,
        active_model=active_model or (cfg.hermes_default_model or cfg.openjarvis_default_model or None),
        services=services,
        telemetry=telemetry,
        flags=flags,
        monitor=get_monitor_loop().status(),
    )
