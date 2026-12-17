"""Model discovery and 3-tier complexity routing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.ai.router import ModelRouter, get_model_router
from app.core.auth import AuthPrincipal, get_current_principal, require_operator
from app.schemas.jarvis_platform import RoutingTier
from app.services.complexity import classify_complexity
from app.services.model_routing import (
    ModelCatalogResponse,
    TierRoutingConfig,
    discover_models,
    get_tier_routing_config,
    resolve_tier_model,
    update_tier_routing_config,
)

router = APIRouter(prefix="/jarvis/models", tags=["jarvis-models"])


class ClassifyRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    context_chars: int = Field(default=0, ge=0)
    message_count: int = Field(default=1, ge=1)
    requires_tools: bool = False
    tool_count: int = Field(default=0, ge=0)
    is_voice: bool = False
    task_class: str | None = None
    preferred_tier: RoutingTier | None = None


class ClassifyResponse(BaseModel):
    tier: RoutingTier
    registry_tier: str
    score: float
    rationale: str
    ambiguous: bool
    resolved_model: str | None = None


@router.get("", response_model=ModelCatalogResponse)
async def list_jarvis_models(
    _principal: AuthPrincipal = Depends(get_current_principal),
    model_router: ModelRouter = Depends(get_model_router),
) -> ModelCatalogResponse:
    return await discover_models(registry=model_router.registry)


@router.get("/routing", response_model=TierRoutingConfig)
async def read_tier_routing(
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> TierRoutingConfig:
    return get_tier_routing_config()


@router.put("/routing", response_model=TierRoutingConfig)
async def write_tier_routing(
    payload: TierRoutingConfig,
    _principal: AuthPrincipal = Depends(require_operator),
) -> TierRoutingConfig:
    return update_tier_routing_config(payload)


@router.post("/classify", response_model=ClassifyResponse)
async def classify_prompt(
    payload: ClassifyRequest,
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> ClassifyResponse:
    decision = classify_complexity(
        payload.prompt,
        context_chars=payload.context_chars,
        message_count=payload.message_count,
        requires_tools=payload.requires_tools,
        tool_count=payload.tool_count,
        is_voice=payload.is_voice,
        task_class=payload.task_class,
        preferred_tier=payload.preferred_tier,
    )
    resolved = resolve_tier_model(decision.tier, [])
    return ClassifyResponse(
        tier=decision.tier,
        registry_tier=decision.registry_tier,
        score=decision.score,
        rationale=decision.rationale,
        ambiguous=decision.ambiguous,
        resolved_model=resolved,
    )
