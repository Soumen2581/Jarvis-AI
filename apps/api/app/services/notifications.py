"""In-app notification center — email/push/voice channels reserved, not active."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.proactive import Notification, NotificationPreference
from app.services.event_bus import publish_system_event


async def create_notification(
    db: AsyncSession,
    *,
    title: str,
    body: str,
    category: str,
    dedupe_key: str,
    user_id: UUID | None = None,
    project_id: UUID | None = None,
    priority: str = "normal",
    source_event_id: UUID | None = None,
    execution_session_id: UUID | None = None,
    recommendation_id: UUID | None = None,
) -> Notification | None:
    """Create in-app notification; returns None if dedupe hit or preferences mute it."""
    existing = await db.scalar(
        select(Notification).where(Notification.dedupe_key == dedupe_key)
    )
    if existing is not None:
        return None

    if user_id is not None:
        prefs = await db.scalar(
            select(NotificationPreference).where(NotificationPreference.user_id == user_id)
        )
        if prefs is not None:
            if not prefs.in_app_enabled:
                return None
            muted = set(prefs.muted_categories or [])
            if category in muted:
                return None

    row = Notification(
        user_id=user_id,
        project_id=project_id,
        category=category,
        priority=priority,
        title=title,
        body=body,
        source_event_id=source_event_id,
        execution_session_id=execution_session_id,
        recommendation_id=recommendation_id,
        dedupe_key=dedupe_key,
        channels={"in_app": True, "email": False, "push": False, "voice": False},
    )
    db.add(row)
    await db.flush()
    await publish_system_event(
        db,
        subsystem="proactive.notifications",
        event_type="notification.created",
        message=title,
        project_id=project_id,
        payload={"notification_id": str(row.id), "category": category},
    )
    return row


async def list_notifications(
    db: AsyncSession,
    *,
    user_id: UUID | None = None,
    project_id: UUID | None = None,
    unread_only: bool = False,
    limit: int = 50,
) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.dismissed.is_(False))
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    if user_id is not None:
        stmt = stmt.where(Notification.user_id == user_id)
    if project_id is not None:
        stmt = stmt.where(Notification.project_id == project_id)
    if unread_only:
        stmt = stmt.where(Notification.read.is_(False))
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def mark_read(db: AsyncSession, notification_id: UUID, *, user_id: UUID | None) -> bool:
    row = await db.get(Notification, notification_id)
    if row is None:
        return False
    if user_id is not None and row.user_id is not None and row.user_id != user_id:
        return False
    row.read = True
    row.read_at = datetime.now(UTC)
    await db.flush()
    return True


async def dismiss(db: AsyncSession, notification_id: UUID, *, user_id: UUID | None) -> bool:
    row = await db.get(Notification, notification_id)
    if row is None:
        return False
    if user_id is not None and row.user_id is not None and row.user_id != user_id:
        return False
    row.dismissed = True
    row.read = True
    row.read_at = row.read_at or datetime.now(UTC)
    await db.flush()
    return True


async def get_or_create_preferences(
    db: AsyncSession, *, user_id: UUID | None
) -> NotificationPreference:
    if user_id is not None:
        row = await db.scalar(
            select(NotificationPreference).where(NotificationPreference.user_id == user_id)
        )
        if row is not None:
            return row
    row = NotificationPreference(user_id=user_id)
    db.add(row)
    await db.flush()
    return row


async def update_preferences(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    updates: dict[str, Any],
) -> NotificationPreference:
    prefs = await get_or_create_preferences(db, user_id=user_id)
    for key in ("in_app_enabled", "email_enabled", "push_enabled", "voice_enabled", "muted_categories"):
        if key in updates:
            # Never silently claim unsupported channels are delivering
            if key in {"email_enabled", "push_enabled", "voice_enabled"} and updates[key]:
                # Allow storing preference intent, but channels remain inactive until implemented
                pass
            setattr(prefs, key, updates[key])
    await db.flush()
    return prefs
