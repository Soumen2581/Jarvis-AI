"""Scoped internal DevOS tool adapter endpoints for OpenJarvis custom agents (C2 / P2-3).

Allows OpenJarvis ``system_agent`` and ``memory_agent`` to query DevOS health,
telemetry, models, and approved memory, or submit *pending* memory proposals
without direct Postgres access.
"""

from __future__ import annotations

import hmac
import re
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.router import ModelRouter, get_model_router
from app.core.auth import AuthPrincipal, get_current_principal
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.enums import MemoryCategory, MemoryScope, MemoryStatus
from app.schemas.jarvis_platform import RuntimeHealthResponse, SystemTelemetry
from app.services import memory as memory_service
from app.services.model_routing import ModelCatalogResponse, discover_models
from app.services.system_health import collect_runtime_health, collect_system_telemetry

logger = get_logger("devos.jarvis.internal")
router = APIRouter(prefix="/jarvis/internal", tags=["jarvis-internal-tools"])


async def require_internal_tool_caller(
    request: Request,
    settings: Settings = Depends(get_settings),
    x_internal_token: str | None = Header(default=None, alias="X-DevOS-Internal-Token"),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> AuthPrincipal:
    """Authorize internal tool callers (Hermes MCP / OpenJarvis) via dedicated token or operator role."""
    configured = (settings.internal_tool_token or "").strip()
    tool_path = request.url.path
    if configured:
        if x_internal_token and hmac.compare_digest(x_internal_token.strip(), configured):
            logger.info(
                "jarvis_internal_tool_allowed",
                path=tool_path,
                auth="internal_token",
                role=principal.role,
                user_id=str(principal.user_id) if principal.user_id else None,
            )
            return principal
        logger.warning(
            "jarvis_internal_tool_denied",
            path=tool_path,
            reason="invalid_or_missing_internal_token",
            role=principal.role,
            remote=request.client.host if request.client else None,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid X-DevOS-Internal-Token required for internal tool endpoints.",
        )
    if not principal.is_operator:
        logger.warning(
            "jarvis_internal_tool_denied",
            path=tool_path,
            reason="operator_role_required",
            role=principal.role,
            remote=request.client.host if request.client else None,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator role required for internal tool endpoints.",
        )
    logger.info(
        "jarvis_internal_tool_allowed",
        path=tool_path,
        auth="operator_role",
        role=principal.role,
        user_id=str(principal.user_id) if principal.user_id else None,
    )
    return principal


class InternalMemorySearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    project_id: UUID | None = None
    include_global: bool = True
    limit: int = Field(default=10, ge=1, le=50)


class InternalMemoryProposeRequest(BaseModel):
    project_id: UUID | None = None
    scope: MemoryScope = MemoryScope.PROJECT
    category: MemoryCategory = MemoryCategory.OTHER
    title: str = Field(..., min_length=1, max_length=255)
    content: str = Field(..., min_length=1, max_length=8000)
    source: str = Field(default="openjarvis:memory_agent", max_length=128)
    source_ref: str | None = Field(default=None, max_length=255)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


@router.get("/health", response_model=RuntimeHealthResponse)
async def internal_devos_health(
    _caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> RuntimeHealthResponse:
    return await collect_runtime_health()


@router.get("/telemetry", response_model=SystemTelemetry)
async def internal_devos_telemetry(
    _caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> SystemTelemetry:
    return collect_system_telemetry()


@router.get("/models", response_model=ModelCatalogResponse)
async def internal_devos_models(
    _caller: AuthPrincipal = Depends(require_internal_tool_caller),
    model_router: ModelRouter = Depends(get_model_router),
) -> ModelCatalogResponse:
    return await discover_models(registry=model_router.registry)


@router.post("/memory/search")
async def internal_memory_search(
    payload: InternalMemorySearchRequest,
    db: AsyncSession = Depends(get_db),
    _caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> dict[str, Any]:
    """Search strictly APPROVED memory entries (never unapproved/rejected)."""
    scored = await memory_service.search_memory(
        db,
        query=payload.query,
        project_id=payload.project_id,
        include_global=payload.include_global,
        statuses=[MemoryStatus.APPROVED],
        limit=payload.limit,
        hybrid=True,
    )
    return {
        "results": [
            {
                "id": str(entry.id),
                "title": entry.title,
                "content": entry.content,
                "scope": entry.scope,
                "category": entry.category,
                "score": score,
                "source": entry.source,
            }
            for entry, score, _components in scored
        ]
    }


@router.post("/memory/propose", status_code=status.HTTP_201_CREATED)
async def internal_memory_propose(
    payload: InternalMemoryProposeRequest,
    db: AsyncSession = Depends(get_db),
    caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> dict[str, Any]:
    """Submit a *pending* (unapproved) memory candidate — never auto-approved."""
    if payload.scope == MemoryScope.GLOBAL:
        logger.warning(
            "jarvis_internal_tool_denied",
            path="/api/v1/jarvis/internal/memory/propose",
            reason="global_scope_requires_user_approval",
            role=caller.role,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Global memory requires explicit user approval (approve_global=true); propose project-scoped memory with a project_id instead.",
        )
    if payload.scope == MemoryScope.PROJECT and payload.project_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="project_id is required for project-scoped memory proposals.",
        )
    try:
        entry = await memory_service.ingest_candidate(
            db,
            project_id=payload.project_id,
            scope=payload.scope,
            category=payload.category,
            title=payload.title,
            content=payload.content,
            source=payload.source,
            source_ref=payload.source_ref,
            confidence=payload.confidence,
            approve_global=False,
            created_by_id=caller.user_id,
            extra_data={
                "proposed_by": (
                    "hermes_mcp_tool"
                    if payload.source.startswith("hermes")
                    else "openjarvis_internal_tool"
                )
            },
        )
    except (ValidationError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc)[:400],
        ) from exc
    return {
        "id": str(entry.id),
        "title": entry.title,
        "status": entry.status,
        "approved": False,
    }


_REPO_ROOT = Path(__file__).resolve().parents[5]
_ALLOWED_LOG_FILES: dict[str, Path] = {
    "api": Path("/tmp/devos-api.log"),
    "web": Path("/tmp/devos-web.log"),
    "hermes": _REPO_ROOT / ".envs" / "hermes-home" / "hermes-gateway.log",
}
_LOG_SECRET_PATTERNS = (
    (re.compile(r"(?i)(authorization|bearer)\s*[:=]?\s*[A-Za-z0-9._\-]{12,}"), r"\1 [REDACTED]"),
    (re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*\S+"), r"\1=[REDACTED]"),
    (re.compile(r"sk-[A-Za-z0-9]{16,}"), "[REDACTED_KEY]"),
)


def _redact_log_line(line: str) -> str:
    out = line
    for pat, repl in _LOG_SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


@router.get("/project/status")
async def internal_project_status(
    project_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
    caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> dict[str, Any]:
    """Read-only project continuity snapshot (tasks, executions, approved memory, live git)."""
    from app.services.project_continuity import build_continuation_brief

    return await build_continuation_brief(db, project_id=project_id, user_id=caller.user_id)


@router.get("/docker/status")
async def internal_docker_status(
    _caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> dict[str, Any]:
    """Read-only Docker container list, state, and restart counts."""
    from app.services.system_health import _probe_docker

    svc, available, containers = await _probe_docker()
    return {
        "available": available,
        "status": svc.status,
        "detail": svc.detail,
        "running": sum(1 for c in containers if str(c.get("state") or "").lower() == "running"),
        "total": len(containers),
        "containers": containers,
    }


@router.get("/telemetry/history")
async def internal_telemetry_history(
    window: str = "1h",
    limit: int = 120,
    db: AsyncSession = Depends(get_db),
    _caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> dict[str, Any]:
    """Read-only historical telemetry samples for trend inspection."""
    from app.services.telemetry_history import query_telemetry_history

    return await query_telemetry_history(db, window=window, limit=min(max(1, limit), 360))


@router.get("/logs/tail")
async def internal_logs_tail(
    service: str = "api",
    lines: int = 40,
    _caller: AuthPrincipal = Depends(require_internal_tool_caller),
) -> dict[str, Any]:
    """Read-only, bounded, secret-redacted tail of allow-listed DevOS/Hermes logs."""
    key = (service or "api").strip().lower()
    if key not in _ALLOWED_LOG_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown service '{service}'. Allowed: {', '.join(sorted(_ALLOWED_LOG_FILES))}.",
        )
    bounded = max(1, min(int(lines), 120))
    path = _ALLOWED_LOG_FILES[key]
    if not path.is_file():
        return {"service": key, "available": False, "path": str(path), "lines": []}
    try:
        raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return {"service": key, "available": False, "error": str(exc)[:140], "lines": []}
    tail = [_redact_log_line(ln)[:400] for ln in raw_lines[-bounded:]]
    return {"service": key, "available": True, "count": len(tail), "lines": tail}
