"""AI status, routing, usage, and budget routes — Phase 9 M4."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.registry import TASK_DEFAULT_TIER, TaskClass, get_model_registry
from app.ai.router import ModelRouter, get_model_router
from app.core.auth import AuthPrincipal, require_operator
from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.ai import AIStatusResponse
from app.services.budget import BudgetDenied, upsert_budget_limit, usage_summary

router = APIRouter(prefix="/ai", tags=["ai"])


class BudgetLimitUpsert(BaseModel):
    scope_type: str = Field(pattern="^(global|user|project|execution|conversation)$")
    scope_id: UUID | None = None
    period: str = Field(pattern="^(daily|monthly|total)$")
    limit_usd: float = Field(gt=0)
    warn_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    max_request_usd: float | None = Field(default=None, gt=0)
    enabled: bool = True


class RoutingPreviewRequest(BaseModel):
    task_class: str = TaskClass.CHAT
    tier: str | None = None
    preferred_provider: str | None = None
    preferred_model: str | None = None


@router.get("/status", response_model=AIStatusResponse)
async def ai_status(router_dep: ModelRouter = Depends(get_model_router)) -> AIStatusResponse:
    return router_dep.status()


@router.get("/routing")
async def ai_routing(
    router_dep: ModelRouter = Depends(get_model_router),
    _: AuthPrincipal = Depends(require_operator),
) -> dict[str, Any]:
    """Active providers, last decision, and registry catalog (no credentials)."""
    registry = get_model_registry()
    settings = get_settings()
    last = router_dep.last_decision
    return {
        "any_configured": router_dep.status().any_configured,
        "budget_enforcement": settings.ai_budget_enforcement,
        "last_decision": (
            {
                "provider": last.provider,
                "model": last.model,
                "tier": last.tier,
                "task_class": last.task_class,
                "rationale": last.rationale,
                "pricing_unknown": last.pricing_unknown,
            }
            if last
            else None
        ),
        "task_defaults": {
            (tc.value if hasattr(tc, "value") else str(tc)): {
                "default_tier": TASK_DEFAULT_TIER.get(
                    tc.value if hasattr(tc, "value") else str(tc), "standard"
                ),
            }
            for tc in TaskClass
        },
        "models": [
            {
                "provider": s.provider,
                "model": s.model,
                "capabilities": s.capabilities,
                "context_window": s.context_window,
                "input_price_per_1k": s.input_price_per_1k,
                "output_price_per_1k": s.output_price_per_1k,
                "latency_tier": s.latency_tier,
                "performance_tier": s.performance_tier,
                "available": s.available,
                "suitable_tasks": s.suitable_tasks,
                "pricing_source": s.pricing_source,
                "pricing_unknown": s.input_price_per_1k is None,
                "notes": s.notes,
            }
            for s in registry.all()
        ],
        "pricing_note": (
            "Prices are configuration estimates for budgeting, not live market quotes. "
            "Unknown prices never count as zero."
        ),
    }


@router.post("/routing/preview")
async def ai_routing_preview(
    body: RoutingPreviewRequest,
    router_dep: ModelRouter = Depends(get_model_router),
    _: AuthPrincipal = Depends(require_operator),
) -> dict[str, Any]:
    if not router_dep.status().any_configured:
        # Soft preview: still show registry pick without requiring keys for rationale
        registry = get_model_registry()
        spec, rationale = registry.find(
            task_class=body.task_class,
            tier=body.tier,
            provider_configured={"openai", "anthropic"},
            preferred_provider=body.preferred_provider,
            preferred_model=body.preferred_model,
        )
        return {
            "provider": spec.provider if spec else None,
            "model": spec.model if spec else None,
            "rationale": rationale,
            "simulated": True,
        }
    try:
        choice = router_dep.select_for_task(
            body.task_class,
            tier=body.tier,
            preferred_provider=body.preferred_provider,
            preferred_model=body.preferred_model,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "provider": choice.provider,
        "model": choice.model,
        "tier": choice.tier,
        "task_class": choice.task_class,
        "rationale": choice.rationale,
        "pricing_unknown": choice.pricing_unknown,
        "simulated": False,
    }


@router.get("/usage")
async def ai_usage(
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
    project_id: UUID | None = Query(default=None),
    days: int = Query(default=30, ge=1, le=365),
) -> dict[str, Any]:
    # Operators see system usage; scoped by project when requested
    del principal
    return await usage_summary(db, project_id=project_id, days=days)


@router.get("/budgets")
async def list_budgets(
    db: AsyncSession = Depends(get_db),
    _: AuthPrincipal = Depends(require_operator),
) -> dict[str, Any]:
    summary = await usage_summary(db, days=30)
    return {
        "limits": summary.get("limits") or [],
        "daily_spend_usd": summary.get("daily_spend_usd"),
        "monthly_spend_usd": summary.get("monthly_spend_usd"),
        "daily_remaining_usd": summary.get("daily_remaining_usd"),
        "monthly_remaining_usd": summary.get("monthly_remaining_usd"),
        "warn_ratio": summary.get("warn_ratio"),
        "max_request_usd": summary.get("max_request_usd"),
        "pricing_note": summary.get("pricing_note"),
    }


@router.put("/budgets")
async def put_budget(
    body: BudgetLimitUpsert,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict[str, Any]:
    """Configure budget limits (operator). Users cannot change another user's budget."""
    if body.scope_type == "user" and body.scope_id is not None:
        if principal.user_id is not None and body.scope_id != principal.user_id:
            if not principal.is_operator:
                raise HTTPException(status_code=403, detail="Cannot modify another user's budget")
            # Operators may set other users' budgets; still record actor in response
    try:
        lim = await upsert_budget_limit(
            db,
            scope_type=body.scope_type,
            scope_id=body.scope_id,
            period=body.period,
            limit_usd=Decimal(str(body.limit_usd)),
            warn_ratio=Decimal(str(body.warn_ratio)) if body.warn_ratio is not None else None,
            max_request_usd=(
                Decimal(str(body.max_request_usd)) if body.max_request_usd is not None else None
            ),
            enabled=body.enabled,
            actor_user_id=principal.user_id,
            target_user_id=body.scope_id if body.scope_type == "user" else None,
        )
    except BudgetDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    await db.commit()
    return {
        "id": str(lim.id),
        "scope_type": lim.scope_type,
        "scope_id": str(lim.scope_id) if lim.scope_id else None,
        "period": lim.period,
        "limit_usd": float(lim.limit_usd),
        "warn_ratio": float(lim.warn_ratio),
        "max_request_usd": float(lim.max_request_usd) if lim.max_request_usd else None,
        "enabled": lim.enabled == "true",
    }
