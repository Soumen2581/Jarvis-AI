"""Overview / dashboard aggregation service."""

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.router import ModelRouter
from app.db.redis import redis_ping
from app.models.enums import ProjectStatus
from app.models.memory import MemoryEntry
from app.models.project import Project
from app.models.task import Task
from app.models.usage import UsageEvent
from app.schemas.overview import OverviewStats
from app.services.agents import list_agents


async def get_overview(db: AsyncSession, router: ModelRouter) -> OverviewStats:
    projects_total = await db.scalar(select(func.count()).select_from(Project)) or 0
    projects_active = await db.scalar(
        select(func.count()).select_from(Project).where(Project.status == ProjectStatus.ACTIVE.value)
    ) or 0
    tasks_total = await db.scalar(select(func.count()).select_from(Task)) or 0

    status_rows = await db.execute(select(Task.status, func.count()).group_by(Task.status))
    tasks_by_status = {row[0]: row[1] for row in status_rows.all()}

    memory_entries = await db.scalar(select(func.count()).select_from(MemoryEntry)) or 0

    usage_tokens = await db.scalar(
        select(func.coalesce(func.sum(UsageEvent.tokens_in + UsageEvent.tokens_out), 0))
    )
    usage_cost = await db.scalar(select(func.coalesce(func.sum(UsageEvent.cost_usd), 0))) or 0

    ai_status = router.status()
    database_ok = True
    try:
        await db.execute(select(1))
    except Exception:
        database_ok = False

    return OverviewStats(
        projects_total=int(projects_total),
        projects_active=int(projects_active),
        tasks_total=int(tasks_total),
        tasks_by_status=tasks_by_status,
        agents_defined=len(list_agents()),
        memory_entries=int(memory_entries),
        usage_tokens_total=int(usage_tokens or 0),
        usage_cost_usd=Decimal(str(usage_cost)),
        ai_providers={p.provider: p.configured for p in ai_status.providers},
        redis_ok=await redis_ping(),
        database_ok=database_ok,
    )
