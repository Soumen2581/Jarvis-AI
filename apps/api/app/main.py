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

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger("devos.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_security_settings(get_settings())
    logger.info("devos_api_starting", version=__version__, env=settings.env)
    yield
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
