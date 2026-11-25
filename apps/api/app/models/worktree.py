"""Isolated Git worktree bound to an execution session."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import WorktreeStatus

if TYPE_CHECKING:
    from app.models.execution import ExecutionSession
    from app.models.project import Project


class ExecutionWorktree(Base):
    __tablename__ = "execution_worktrees"
    __table_args__ = (
        UniqueConstraint("execution_session_id", name="uq_worktree_execution_session"),
        UniqueConstraint("path", name="uq_worktree_path"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    execution_session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("execution_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    path: Mapped[str] = mapped_column(String(1200), nullable=False)
    branch_name: Mapped[str] = mapped_column(String(200), nullable=False)
    base_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=WorktreeStatus.PENDING.value,
        index=True,
    )
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    has_uncommitted_changes: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_repo_path: Mapped[str] = mapped_column(String(1200), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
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
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project] = relationship("Project")
    execution_session: Mapped[ExecutionSession] = relationship(
        "ExecutionSession", back_populates="worktree"
    )
