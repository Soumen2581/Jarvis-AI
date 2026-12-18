"""Proactive Center API — schedules, events, recommendations, autonomy, notifications."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, assert_project_access, get_current_principal, require_operator
from app.db.session import get_db
from app.interfaces.proactive import ProactiveAutonomyLevel
from app.models.project import Project
from app.models.proactive import (
    ProactiveEvent,
    ProactiveRecommendationRow,
    ProactiveSchedule,
    ProactiveScheduleRun,
)
from app.services import notifications as notif_service
from app.services.proactive.autonomy import FORBIDDEN_ALWAYS, LEVEL3_ALLOWED_DEFAULT, get_or_create_settings, parse_level
from app.services.proactive.engine import get_proactive_engine
from app.services.proactive import scheduler as scheduler_service

router = APIRouter(prefix="/proactive", tags=["proactive"])


class AutonomyUpdate(BaseModel):
    autonomy_level: str = Field(description="0–3 only; 4 not implemented")
    monitoring_enabled: bool | None = None
    allowed_action_categories: list[str] | None = None
    project_id: UUID | None = None


class ScheduleCreate(BaseModel):
    name: str
    kind: str = "interval"
    workflow_type: str = "health_report"
    project_id: UUID | None = None
    interval_seconds: int | None = 86400
    cron_expr: str | None = None
    run_at: datetime | None = None
    timezone: str = "UTC"
    payload: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = True
    enabled: bool = True


class ScheduleUpdate(BaseModel):
    name: str | None = None
    interval_seconds: int | None = None
    cron_expr: str | None = None
    timezone: str | None = None
    payload: dict[str, Any] | None = None
    requires_approval: bool | None = None
    enabled: bool | None = None


def _level_guard(level: str) -> str:
    if level in {"4", "LEVEL_4"}:
        raise HTTPException(status_code=400, detail="Autonomy LEVEL 4 is not implemented")
    parsed = parse_level(level)
    return parsed.value


@router.get("/status")
async def proactive_status(
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    from app.core.config import get_settings
    from app.services.proactive.background import get_monitor_loop

    settings = get_settings()
    engine = get_proactive_engine(db)
    workflows = await engine.list_workflows()
    alerts = await engine.evaluate()
    monitor = get_monitor_loop().status()
    return {
        "enabled": settings.proactive_enabled,
        "monitor_running": monitor["running"],
        "monitor": monitor,
        "default_autonomy_level": ProactiveAutonomyLevel.LEVEL_1_RECOMMEND.value,
        "level4_implemented": False,
        "workflows": len(workflows),
        "open_recommendations": len(alerts),
        "forbidden_auto_actions": sorted(FORBIDDEN_ALWAYS),
        "level3_default_allowlist": sorted(LEVEL3_ALLOWED_DEFAULT),
        "note": (
            "Proactive engine recommends by default (LEVEL 1). "
            "LLMs never authorize actions. External event content is untrusted."
        ),
        "principal": principal.username,
    }


@router.post("/tick")
async def proactive_tick(
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    del principal
    engine = get_proactive_engine(db)
    return await engine.tick(worker_id="api-manual")


@router.get("/settings")
async def get_settings_api(
    project_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    if project_id is not None:
        project = await db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        await assert_project_access(db, project, principal)
    row = await get_or_create_settings(db, user_id=principal.user_id, project_id=project_id)
    return {
        "id": str(row.id),
        "user_id": str(row.user_id) if row.user_id else None,
        "project_id": str(row.project_id) if row.project_id else None,
        "autonomy_level": row.autonomy_level,
        "monitoring_enabled": row.monitoring_enabled,
        "allowed_action_categories": row.allowed_action_categories,
        "paused_at": row.paused_at.isoformat() if row.paused_at else None,
    }


@router.put("/settings")
async def update_settings_api(
    payload: AutonomyUpdate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    if payload.project_id is not None:
        project = await db.get(Project, payload.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        await assert_project_access(db, project, principal)
    level = _level_guard(payload.autonomy_level)
    row = await get_or_create_settings(
        db, user_id=principal.user_id, project_id=payload.project_id
    )
    prev = row.autonomy_level
    # Never silently upgrade: client must send explicit level
    row.autonomy_level = level
    if payload.monitoring_enabled is not None:
        row.monitoring_enabled = payload.monitoring_enabled
        if payload.monitoring_enabled:
            row.paused_at = None
        else:
            from datetime import UTC, datetime

            row.paused_at = datetime.now(UTC)
    if payload.allowed_action_categories is not None:
        cleaned = [c for c in payload.allowed_action_categories if c not in FORBIDDEN_ALWAYS]
        row.allowed_action_categories = cleaned
    await db.flush()
    return {
        "autonomy_level": row.autonomy_level,
        "previous_level": prev,
        "monitoring_enabled": row.monitoring_enabled,
        "allowed_action_categories": row.allowed_action_categories,
    }


@router.get("/schedules")
async def list_schedules(
    project_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[dict]:
    del principal
    stmt = (
        select(ProactiveSchedule)
        .where(ProactiveSchedule.cancelled_at.is_(None))
        .order_by(ProactiveSchedule.created_at.desc())
        .limit(100)
    )
    if project_id:
        stmt = stmt.where(ProactiveSchedule.project_id == project_id)
    rows = (await db.execute(stmt)).scalars().all()
    return [_schedule_dict(r) for r in rows]


@router.post("/schedules", status_code=status.HTTP_201_CREATED)
async def create_schedule(
    payload: ScheduleCreate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    if payload.project_id is not None:
        project = await db.get(Project, payload.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        await assert_project_access(db, project, principal)
    row = await scheduler_service.create_schedule(
        db,
        name=payload.name,
        kind=payload.kind,
        workflow_type=payload.workflow_type,
        project_id=payload.project_id,
        user_id=principal.user_id,
        interval_seconds=payload.interval_seconds,
        cron_expr=payload.cron_expr,
        run_at=payload.run_at,
        timezone=payload.timezone,
        payload=payload.payload,
        requires_approval=payload.requires_approval,
        enabled=payload.enabled,
    )
    return _schedule_dict(row)


@router.patch("/schedules/{schedule_id}")
async def edit_schedule(
    schedule_id: UUID,
    payload: ScheduleUpdate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    del principal
    row = await db.get(ProactiveSchedule, schedule_id)
    if row is None or row.cancelled_at is not None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    if row.next_run_at is None and row.enabled and not row.paused:
        row.next_run_at = scheduler_service.compute_next_run(row)
    await db.flush()
    return _schedule_dict(row)


@router.post("/schedules/{schedule_id}/pause")
async def pause_schedule(
    schedule_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    del principal
    row = await scheduler_service.pause_schedule(db, schedule_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return _schedule_dict(row)


@router.post("/schedules/{schedule_id}/resume")
async def resume_schedule(
    schedule_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    del principal
    row = await scheduler_service.resume_schedule(db, schedule_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return _schedule_dict(row)


@router.post("/schedules/{schedule_id}/cancel")
async def cancel_schedule(
    schedule_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    del principal
    row = await scheduler_service.cancel_schedule(db, schedule_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return _schedule_dict(row)


@router.get("/schedules/{schedule_id}/runs")
async def list_runs(
    schedule_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[dict]:
    del principal
    rows = (
        await db.execute(
            select(ProactiveScheduleRun)
            .where(ProactiveScheduleRun.schedule_id == schedule_id)
            .order_by(ProactiveScheduleRun.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "status": r.status,
            "attempt": r.attempt,
            "scheduled_for": r.scheduled_for.isoformat(),
            "error": r.error,
            "dead_letter": r.dead_letter,
            "result": r.result,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        }
        for r in rows
    ]


@router.get("/events")
async def list_events(
    project_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[dict]:
    del principal
    stmt = select(ProactiveEvent).order_by(ProactiveEvent.created_at.desc()).limit(limit)
    if project_id:
        stmt = stmt.where(ProactiveEvent.project_id == project_id)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": str(r.id),
            "source": r.source,
            "event_type": r.event_type,
            "title": r.title,
            "severity": r.severity,
            "processed": r.processed,
            "untrusted": r.untrusted,
            "project_id": str(r.project_id) if r.project_id else None,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/recommendations")
async def list_recommendations(
    project_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(default="open", alias="status"),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[dict]:
    del principal
    stmt = select(ProactiveRecommendationRow).order_by(ProactiveRecommendationRow.created_at.desc()).limit(100)
    if project_id:
        stmt = stmt.where(ProactiveRecommendationRow.project_id == project_id)
    if status_filter:
        stmt = stmt.where(ProactiveRecommendationRow.status == status_filter)
    rows = (await db.execute(stmt)).scalars().all()
    return [_rec_dict(r) for r in rows]


@router.post("/recommendations/{recommendation_id}/dismiss")
async def dismiss_recommendation(
    recommendation_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    del principal
    row = await db.get(ProactiveRecommendationRow, recommendation_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    row.status = "dismissed"
    await db.flush()
    return _rec_dict(row)


@router.get("/notifications")
async def list_notifications(
    unread_only: bool = Query(default=False),
    project_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[dict]:
    rows = await notif_service.list_notifications(
        db, user_id=principal.user_id, project_id=project_id, unread_only=unread_only
    )
    return [
        {
            "id": str(r.id),
            "category": r.category,
            "priority": r.priority,
            "title": r.title,
            "body": r.body,
            "read": r.read,
            "project_id": str(r.project_id) if r.project_id else None,
            "execution_session_id": str(r.execution_session_id) if r.execution_session_id else None,
            "recommendation_id": str(r.recommendation_id) if r.recommendation_id else None,
            "channels": r.channels,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/notifications/{notification_id}/read")
async def read_notification(
    notification_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    ok = await notif_service.mark_read(db, notification_id, user_id=principal.user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"ok": True}


@router.post("/notifications/{notification_id}/dismiss")
async def dismiss_notification(
    notification_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    ok = await notif_service.dismiss(db, notification_id, user_id=principal.user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"ok": True}


@router.get("/notification-preferences")
async def get_notif_prefs(
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    prefs = await notif_service.get_or_create_preferences(db, user_id=principal.user_id)
    return {
        "in_app_enabled": prefs.in_app_enabled,
        "email_enabled": prefs.email_enabled,
        "push_enabled": prefs.push_enabled,
        "voice_enabled": prefs.voice_enabled,
        "muted_categories": prefs.muted_categories,
        "active_channels": ["in_app"],
        "note": "Email, push, and voice notification delivery are not active yet.",
    }


@router.put("/notification-preferences")
async def put_notif_prefs(
    payload: dict[str, Any],
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    prefs = await notif_service.update_preferences(db, user_id=principal.user_id, updates=payload)
    return {
        "in_app_enabled": prefs.in_app_enabled,
        "email_enabled": prefs.email_enabled,
        "push_enabled": prefs.push_enabled,
        "voice_enabled": prefs.voice_enabled,
        "muted_categories": prefs.muted_categories,
        "active_channels": ["in_app"] if prefs.in_app_enabled else [],
    }


def _schedule_dict(r: ProactiveSchedule) -> dict:
    return {
        "id": str(r.id),
        "name": r.name,
        "kind": r.kind,
        "workflow_type": r.workflow_type,
        "interval_seconds": r.interval_seconds,
        "cron_expr": r.cron_expr,
        "timezone": r.timezone,
        "project_id": str(r.project_id) if r.project_id else None,
        "enabled": r.enabled,
        "paused": r.paused,
        "requires_approval": r.requires_approval,
        "next_run_at": r.next_run_at.isoformat() if r.next_run_at else None,
        "last_run_at": r.last_run_at.isoformat() if r.last_run_at else None,
    }


def _rec_dict(r: ProactiveRecommendationRow) -> dict:
    return {
        "id": str(r.id),
        "title": r.title,
        "summary": r.summary,
        "priority": r.priority,
        "impact": r.impact,
        "status": r.status,
        "fingerprint": r.fingerprint,
        "provenance": r.provenance,
        "proposed_action": r.proposed_action,
        "requires_approval": r.requires_approval,
        "autonomy_min_level": r.autonomy_min_level,
        "project_id": str(r.project_id) if r.project_id else None,
        "execution_session_id": str(r.execution_session_id) if r.execution_session_id else None,
        "created_at": r.created_at.isoformat(),
    }
