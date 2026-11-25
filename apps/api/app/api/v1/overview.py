"""Overview route."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.router import ModelRouter, get_model_router
from app.db.session import get_db
from app.schemas.overview import OverviewStats
from app.services.overview import get_overview

router = APIRouter(tags=["overview"])


@router.get("/overview", response_model=OverviewStats)
async def overview(
    db: AsyncSession = Depends(get_db),
    router_dep: ModelRouter = Depends(get_model_router),
) -> OverviewStats:
    return await get_overview(db, router_dep)
