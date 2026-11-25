"""Dashboard overview schemas."""

from decimal import Decimal

from pydantic import BaseModel


class OverviewStats(BaseModel):
    projects_total: int
    projects_active: int
    tasks_total: int
    tasks_by_status: dict[str, int]
    agents_defined: int
    memory_entries: int
    usage_tokens_total: int
    usage_cost_usd: Decimal
    ai_providers: dict[str, bool]
    redis_ok: bool
    database_ok: bool
