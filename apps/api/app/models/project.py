"""Project ORM model."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import AutonomyLevel, ProjectStatus

if TYPE_CHECKING:
    from app.models.execution import ExecutionSession
    from app.models.intelligence import ProjectIndexRun
    from app.models.memory import MemoryEntry
    from app.models.task import Task


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    git_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    local_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    default_branch: Mapped[str] = mapped_column(String(100), nullable=False, default="main")
    autonomy_level: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=AutonomyLevel.SUGGEST.value,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ProjectStatus.ACTIVE.value,
        index=True,
    )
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

    tasks: Mapped[list[Task]] = relationship("Task", back_populates="project", cascade="all, delete-orphan")
    memory_entries: Mapped[list[MemoryEntry]] = relationship(
        "MemoryEntry",
        back_populates="project",
        cascade="all, delete-orphan",
    )
    execution_sessions: Mapped[list[ExecutionSession]] = relationship(
        "ExecutionSession",
        back_populates="project",
        cascade="all, delete-orphan",
    )
    index_runs: Mapped[list[ProjectIndexRun]] = relationship(
        "ProjectIndexRun",
        back_populates="project",
        cascade="all, delete-orphan",
    )
