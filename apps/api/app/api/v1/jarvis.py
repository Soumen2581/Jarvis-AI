"""JARVIS foundation endpoints — intent routing, approval policies, health, flags."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, get_current_principal
from app.db.session import get_db
from app.interfaces.intent import IntentRequest, IntentRoute
from app.schemas.jarvis_platform import FeatureFlagsResponse, RuntimeHealthResponse
from app.services.approvals import ApprovalPolicy, list_approval_policies
from app.services.event_bus import publish_system_event
from app.services.intent import get_intent_router
from app.services.system_health import collect_runtime_health, get_feature_flags

router = APIRouter(prefix="/jarvis", tags=["jarvis"])


@router.post("/intent", response_model=IntentRoute)
async def route_intent(
    payload: IntentRequest,
    db: AsyncSession = Depends(get_db),
) -> IntentRoute:
    router_impl = get_intent_router()
    route = await router_impl.route(payload)
    await publish_system_event(
        db,
        subsystem="jarvis.core",
        event_type="intent.routed",
        message=f"Routed to {route.domain.value}:{route.action}",
        project_id=payload.project_id,
        payload=route.model_dump(mode="json"),
    )
    return route


@router.get("/approvals", response_model=list[ApprovalPolicy])
async def get_approval_policies() -> list[ApprovalPolicy]:
    return list_approval_policies()


@router.get("/flags", response_model=FeatureFlagsResponse)
async def get_jarvis_flags(
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> FeatureFlagsResponse:
    return get_feature_flags()


@router.get("/health", response_model=RuntimeHealthResponse)
async def get_jarvis_health(
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> RuntimeHealthResponse:
    return await collect_runtime_health()
