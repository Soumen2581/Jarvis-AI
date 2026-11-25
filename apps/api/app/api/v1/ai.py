"""AI status routes."""

from fastapi import APIRouter, Depends

from app.ai.router import ModelRouter, get_model_router
from app.schemas.ai import AIStatusResponse

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AIStatusResponse)
async def ai_status(router_dep: ModelRouter = Depends(get_model_router)) -> AIStatusResponse:
    return router_dep.status()
