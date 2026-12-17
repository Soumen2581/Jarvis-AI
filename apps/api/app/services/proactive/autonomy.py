"""Proactive autonomy permissions — default LEVEL 1; never silently upgrade."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.proactive import ProactiveAutonomyLevel
from app.models.proactive import ProactiveSetting

# LEVEL 3 may only auto-run these reversible, low-risk categories.
LEVEL3_ALLOWED_DEFAULT = frozenset(
    {
        "notify.create",
        "recommendation.create",
        "memory.candidate",
        "schedule.health_check",
    }
)

FORBIDDEN_ALWAYS = frozenset(
    {
        "git.merge",
        "git.force_push",
        "deploy.production",
        "shell.exec",
        "purchase",
        "external.message",
        "computer.control",
        "execution.approve",
    }
)


def parse_level(value: str | int | None) -> ProactiveAutonomyLevel:
    raw = str(value if value is not None else "1")
    for level in ProactiveAutonomyLevel:
        if level.value == raw:
            if level == ProactiveAutonomyLevel.LEVEL_3_RESTRICTED:
                return level
            return level
    # Unknown → safest default
    return ProactiveAutonomyLevel.LEVEL_1_RECOMMEND


def level_at_least(current: ProactiveAutonomyLevel, minimum: ProactiveAutonomyLevel) -> bool:
    return int(current.value) >= int(minimum.value)


async def get_or_create_settings(
    db: AsyncSession,
    *,
    user_id: UUID | None = None,
    project_id: UUID | None = None,
) -> ProactiveSetting:
    stmt = select(ProactiveSetting)
    if user_id is not None:
        stmt = stmt.where(ProactiveSetting.user_id == user_id)
    else:
        stmt = stmt.where(ProactiveSetting.user_id.is_(None))
    if project_id is not None:
        stmt = stmt.where(ProactiveSetting.project_id == project_id)
    else:
        stmt = stmt.where(ProactiveSetting.project_id.is_(None))
    row = (await db.execute(stmt.limit(1))).scalar_one_or_none()
    if row is not None:
        return row
    row = ProactiveSetting(
        user_id=user_id,
        project_id=project_id,
        autonomy_level=ProactiveAutonomyLevel.LEVEL_1_RECOMMEND.value,
        monitoring_enabled=True,
        allowed_action_categories=list(LEVEL3_ALLOWED_DEFAULT),
    )
    db.add(row)
    await db.flush()
    return row


def can_auto_execute(
    settings: ProactiveSetting,
    *,
    action_category: str,
) -> tuple[bool, str]:
    """Return whether LEVEL 3 restricted auto-exec is allowed for this action."""
    if action_category in FORBIDDEN_ALWAYS:
        return False, f"Action '{action_category}' is never auto-executable"
    level = parse_level(settings.autonomy_level)
    if level == ProactiveAutonomyLevel.LEVEL_0_MONITOR:
        return False, "Autonomy LEVEL 0 is monitor-only"
    if level == ProactiveAutonomyLevel.LEVEL_1_RECOMMEND:
        return False, "Autonomy LEVEL 1 recommends only — no execution"
    if level == ProactiveAutonomyLevel.LEVEL_2_APPROVED_EXECUTION:
        return False, "Autonomy LEVEL 2 requires explicit human approval"
    # LEVEL 3
    allowed = set(settings.allowed_action_categories or []) or set(LEVEL3_ALLOWED_DEFAULT)
    if action_category not in allowed:
        return False, f"Action '{action_category}' not in LEVEL 3 allow-list"
    if settings.paused_at is not None or not settings.monitoring_enabled:
        return False, "Monitoring paused"
    return True, "LEVEL 3 restricted autonomy allows this action"


def may_create_recommendation(settings: ProactiveSetting) -> bool:
    level = parse_level(settings.autonomy_level)
    return int(level.value) >= 1 and settings.monitoring_enabled and settings.paused_at is None
