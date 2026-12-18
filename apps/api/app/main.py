"""DevOS FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app import __version__
from app.api.v1.router import api_router
from app.core.config import get_settings, validate_security_settings
from app.core.logging import configure_logging, get_logger
from app.db.redis import close_redis
from app.integrations.hermes import close_shared_hermes_clients
from app.integrations.openjarvis import close_shared_http_clients
from app.services.agent_runtime import resolve_active_runtime_name
from app.services.api_metrics import record_api_request
from app.services.openjarvis_ws_relay import OpenJarvisWSRelay
from app.services.proactive.background import get_monitor_loop
from app.services.system_health import prime_telemetry

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger("devos.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cfg = get_settings()
    validate_security_settings(cfg)
    prime_telemetry()
    ws_relay: OpenJarvisWSRelay | None = None
    if (
        cfg.openjarvis_configured
        and resolve_active_runtime_name(cfg) == "openjarvis"
        and cfg.env.strip().lower() != "test"
    ):
        ws_relay = OpenJarvisWSRelay(
            base_url=cfg.openjarvis_base_url,
            api_key=cfg.openjarvis_api_key or "",
        )
        ws_relay.start()
    monitor_loop = get_monitor_loop()
    if (
        cfg.proactive_enabled
        and cfg.proactive_monitor_enabled
        and cfg.env.strip().lower() != "test"
    ):
        monitor_loop.interval_seconds = max(10, int(cfg.proactive_tick_seconds))
        monitor_loop.retention_days = max(1, int(cfg.telemetry_retention_days))
        monitor_loop.start()
    logger.info("devos_api_starting", version=__version__, env=cfg.env)
    yield
    await monitor_loop.stop()
    if ws_relay is not None:
        await ws_relay.stop()
    await close_shared_hermes_clients()
    await close_shared_http_clients()
    await close_redis()
    logger.info("devos_api_stopped")


app = FastAPI(
    title="DevOS API",
    description="AI Developer Operating System — Phase 1 control plane",
    version=__version__,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.api_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _record_http_metrics(request: Request, call_next):
    import time as _time

    path = request.url.path
    if path.endswith("/stream") or path.endswith("/events"):
        return await call_next(request)
    started = _time.perf_counter()
    try:
        response = await call_next(request)
        record_api_request((_time.perf_counter() - started) * 1000.0, response.status_code)
        return response
    except Exception:
        record_api_request((_time.perf_counter() - started) * 1000.0, 500)
        raise

app.include_router(api_router)


@app.exception_handler(ConnectionRefusedError)
@app.exception_handler(OperationalError)
async def _service_unavailable_handler(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database or Redis is offline. Start Docker services (scripts/devos up) to enable persistence."
        },
    )


@app.exception_handler(OSError)
async def _os_connect_handler(_request: Request, exc: OSError) -> JSONResponse:
    import errno

    if exc.errno == errno.ECONNREFUSED or "Connect call failed" in str(exc):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Database or Redis is offline. Start Docker services (scripts/devos up) to enable persistence."
            },
        )
    raise exc


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "name": "DevOS API",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
    }
