"""Decision layer — evaluate events, retrieve memory, produce provenance-backed recommendations.

LLMs never authorize actions. Recommendations are suggestions unless autonomy + approval allow.
"""

from __future__ import annotations

import hashlib
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.proactive import (
    ProactiveAutonomyLevel,
    ProactiveRecommendation,
    RecommendationProvenance,
    RecommendationStatus,
)
from app.models.proactive import ProactiveEvent, ProactiveRecommendationRow
from app.services.memory import retrieve_for_context
from app.services.notifications import create_notification
from app.services.proactive.autonomy import get_or_create_settings, may_create_recommendation


def _fingerprint(*parts: str) -> str:
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


async def evaluate_event(
    db: AsyncSession,
    event: ProactiveEvent,
    *,
    user_id: UUID | None = None,
) -> ProactiveRecommendation | None:
    settings = await get_or_create_settings(
        db, user_id=user_id, project_id=event.project_id
    )
    if not may_create_recommendation(settings):
        return None

    memory_titles: list[str] = []
    if event.project_id is not None:
        bundle = await retrieve_for_context(
            db,
            query=f"{event.title} {event.body}",
            project_id=event.project_id,
            include_global=True,
            limit=5,
        )
        memory_titles = [h.title for h in bundle.hits]

    priority, impact, proposed, min_level = _classify(event)
    fp = _fingerprint(event.source, event.event_type, event.title, str(event.project_id or ""))

    existing = await db.scalar(
        select(ProactiveRecommendationRow).where(
            ProactiveRecommendationRow.fingerprint == fp,
            ProactiveRecommendationRow.project_id == event.project_id,
        )
    )
    if existing is not None and existing.status == RecommendationStatus.OPEN.value:
        return ProactiveRecommendation(
            id=str(existing.id),
            project_id=existing.project_id,
            title=existing.title,
            summary=existing.summary,
            priority=existing.priority,
            impact=existing.impact,
            status=RecommendationStatus(existing.status),
            fingerprint=existing.fingerprint,
            provenance=RecommendationProvenance.model_validate(existing.provenance or {}),
            proposed_action=existing.proposed_action,
            requires_approval=existing.requires_approval,
            autonomy_min_level=ProactiveAutonomyLevel(existing.autonomy_min_level),
        )

    provenance = RecommendationProvenance(
        event_ids=[str(event.id)],
        memory_titles=memory_titles,
        signals=[event.source, event.event_type, f"severity={event.severity}"],
        rationale=(
            f"Detected {event.event_type} from {event.source}. "
            f"Untrusted external payload treated as data only. "
            + (f"Related memories: {', '.join(memory_titles)}." if memory_titles else "No matching memories.")
        ),
    )
    summary = (
        f"{event.body or event.title}\n\n"
        f"Why: {provenance.rationale}\n"
        f"Suggested next step: {proposed or 'Review in Proactive Center'}."
    )

    row = ProactiveRecommendationRow(
        project_id=event.project_id,
        user_id=user_id,
        title=event.title,
        summary=summary,
        priority=priority,
        impact=impact,
        status=RecommendationStatus.OPEN.value,
        fingerprint=fp,
        provenance=provenance.model_dump(mode="json"),
        proposed_action=proposed,
        requires_approval=True,
        autonomy_min_level=min_level.value,
        source_event_id=event.id,
    )
    db.add(row)
    await db.flush()

    await create_notification(
        db,
        title=f"Recommendation: {event.title}",
        body=summary[:500],
        category="recommendation",
        dedupe_key=f"notif:rec:{fp}",
        user_id=user_id,
        project_id=event.project_id,
        priority=priority if priority in {"low", "normal", "high", "critical"} else "normal",
        source_event_id=event.id,
        recommendation_id=row.id,
    )

    return ProactiveRecommendation(
        id=str(row.id),
        project_id=row.project_id,
        title=row.title,
        summary=row.summary,
        priority=row.priority,
        impact=row.impact,
        status=RecommendationStatus.OPEN,
        fingerprint=row.fingerprint,
        provenance=provenance,
        proposed_action=row.proposed_action,
        requires_approval=True,
        autonomy_min_level=min_level,
    )


def _classify(event: ProactiveEvent) -> tuple[str, str, str | None, ProactiveAutonomyLevel]:
    et = event.event_type.lower()
    if et == "system.disk.critical" or event.severity == "critical":
        return (
            "critical",
            "high",
            "schedule.health_check",
            ProactiveAutonomyLevel.LEVEL_1_RECOMMEND,
        )
    if et.startswith("system."):
        return (
            "high",
            "medium",
            "schedule.health_check",
            ProactiveAutonomyLevel.LEVEL_1_RECOMMEND,
        )
    if "actions.failed" in et or "execution.failed" in et or "test.fail" in et:
        return (
            "high",
            "high",
            "execution.plan",
            ProactiveAutonomyLevel.LEVEL_2_APPROVED_EXECUTION,
        )
    if "stale" in et or "health" in et:
        return (
            "medium",
            "medium",
            "schedule.health_check",
            ProactiveAutonomyLevel.LEVEL_1_RECOMMEND,
        )
    if "github" in event.source:
        return (
            "medium",
            "medium",
            "integrations.github.read",
            ProactiveAutonomyLevel.LEVEL_1_RECOMMEND,
        )
    return (
        "medium",
        "low",
        None,
        ProactiveAutonomyLevel.LEVEL_1_RECOMMEND,
    )


async def build_health_recommendation(
    db: AsyncSession,
    *,
    project_id: UUID,
    signals: list[str],
    user_id: UUID | None = None,
) -> ProactiveRecommendation | None:
    """Structured health report recommendation from scheduled workflow."""
    settings = await get_or_create_settings(db, user_id=user_id, project_id=project_id)
    if not may_create_recommendation(settings):
        return None

    title = "Daily project health summary"
    fp = _fingerprint("health", str(project_id), "|".join(sorted(signals)[:10]))
    existing = await db.scalar(
        select(ProactiveRecommendationRow).where(
            ProactiveRecommendationRow.fingerprint == fp,
            ProactiveRecommendationRow.project_id == project_id,
        )
    )
    if existing is not None:
        return None

    bundle = await retrieve_for_context(
        db, query="project health outstanding issues", project_id=project_id, limit=5
    )
    memory_titles = [h.title for h in bundle.hits]
    provenance = RecommendationProvenance(
        event_ids=[],
        memory_titles=memory_titles,
        signals=signals,
        rationale="Scheduled health check aggregated internal project signals.",
    )
    summary = "Health signals:\n- " + "\n- ".join(signals or ["No critical signals"])
    if memory_titles:
        summary += "\n\nRelevant memory: " + ", ".join(memory_titles)

    row = ProactiveRecommendationRow(
        project_id=project_id,
        user_id=user_id,
        title=title,
        summary=summary,
        priority="medium",
        impact="medium",
        fingerprint=fp,
        provenance=provenance.model_dump(mode="json"),
        proposed_action="review.health",
        requires_approval=False,
        autonomy_min_level=ProactiveAutonomyLevel.LEVEL_1_RECOMMEND.value,
    )
    db.add(row)
    await db.flush()
    await create_notification(
        db,
        title=title,
        body=summary[:500],
        category="scheduled_summary",
        dedupe_key=f"notif:health:{fp}",
        user_id=user_id,
        project_id=project_id,
        recommendation_id=row.id,
    )
    return ProactiveRecommendation(
        id=str(row.id),
        project_id=project_id,
        title=title,
        summary=summary,
        fingerprint=fp,
        provenance=provenance,
        proposed_action="review.health",
        requires_approval=False,
    )
