"""DevOS FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.redis import close_redis

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger("devos.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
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


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "name": "DevOS API",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
    }
