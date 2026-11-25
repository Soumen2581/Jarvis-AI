"""Health endpoints."""

from fastapi import APIRouter
from sqlalchemy import text

from app.db.redis import redis_ping
from app.db.session import AsyncSessionLocal

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "devos-api"}


@router.get("/health/ready")
async def ready() -> dict[str, object]:
    db_ok = False
    db_error: str | None = None
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:  # noqa: BLE001 — readiness must surface errors
        db_error = str(exc)

    redis_ok = await redis_ping()
    status = "ready" if db_ok and redis_ok else "degraded"
    return {
        "status": status,
        "database": {"ok": db_ok, "error": db_error},
        "redis": {"ok": redis_ok},
    }
