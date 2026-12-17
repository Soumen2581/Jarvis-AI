"""Scoped internal DevOS tool adapter endpoints for OpenJarvis custom agents (C2 / P2-3).

Allows OpenJarvis ``system_agent`` and ``memory_agent`` to query DevOS health,
telemetry, models, and approved memory, or submit *pending* memory proposals
without direct Postgres access.
"""

from __future__ import annotations

import hmac
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.router import ModelRouter, get_model_router
from app.core.auth import AuthPrincipal, get_current_principal
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.enums import MemoryCategory, MemoryScope, MemoryStatus
from app.schemas.jarvis_platform import RuntimeHealthResponse, SystemTelemetry
from app.services import memory as memory_service
from app.services.model_routing import ModelCatalogResponse, discover_models
from app.services.system_health import collect_runtime_health, collect_system_telemetry

router = APIRouter(prefix="/jarvis/internal", tags=["jarvis-internal-tools"])


async def require_internal_tool_caller(
    settings: Settings = Depends(get_settings),
    x_internal_token: str | None = Header(default=None, alias="X-DevOS-Internal-Token"),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> AuthPrincipal:
    """Authorize OpenJarvis internal tool callers via dedicated token or operator role."""
    configured = (settings.internal_tool_token or "").strip()
    if configured:
        if x_internal_token and hmac.compare_digest(x_internal_token.strip(), configured):
            return principal
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid X-DevOS-Internal-Token required for internal tool endpoints.",
        )
    if not principal.is_operator:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator role required for internal tool endpoints.",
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
        extra_data={"proposed_by": "openjarvis_internal_tool"},
    )
    return {
        "id": str(entry.id),
        "title": entry.title,
        "status": entry.status,
        "approved": False,
    }
