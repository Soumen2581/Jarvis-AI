"""Execution session ORM model — Phase 2 orchestration root."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ExecutionMode, ExecutionStatus

if TYPE_CHECKING:
    from app.models.agent_event import AgentEvent
    from app.models.agent_run import AgentRun
    from app.models.file_lease import FileLease
    from app.models.project import Project
    from app.models.task import Task
    from app.models.worker_job import WorkerJob
    from app.models.worktree import ExecutionWorktree


class ExecutionSession(Base):
    __tablename__ = "execution_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    request_text: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ExecutionMode.ANALYZE.value,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ExecutionStatus.DRAFT.value,
        index=True,
    )
    plan_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    context_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    autonomy_level: Mapped[str] = mapped_column(String(10), nullable=False, default="1")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    project: Mapped[Project] = relationship("Project", back_populates="execution_sessions")
    tasks: Mapped[list[Task]] = relationship(
        "Task",
        back_populates="execution_session",
        cascade="all, delete-orphan",
    )
    agent_runs: Mapped[list[AgentRun]] = relationship(
        "AgentRun",
        back_populates="execution_session",
        cascade="all, delete-orphan",
    )
    events: Mapped[list[AgentEvent]] = relationship(
        "AgentEvent",
        back_populates="execution_session",
        cascade="all, delete-orphan",
        order_by="AgentEvent.sequence",
    )
    file_leases: Mapped[list[FileLease]] = relationship(
        "FileLease",
        back_populates="execution_session",
        cascade="all, delete-orphan",
    )
    worker_jobs: Mapped[list[WorkerJob]] = relationship(
        "WorkerJob",
        back_populates="execution_session",
        cascade="all, delete-orphan",
    )
    worktree: Mapped[ExecutionWorktree | None] = relationship(
        "ExecutionWorktree",
        back_populates="execution_session",
        uselist=False,
        cascade="all, delete-orphan",
    )
