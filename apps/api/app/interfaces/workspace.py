"""Workspace / worktree boundary for isolated autonomous development."""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from pydantic import BaseModel, Field


class WorktreeInfo(BaseModel):
    id: UUID
    project_id: UUID
    execution_session_id: UUID
    path: str
    branch_name: str
    base_commit: str | None = None
    status: str
    locked: bool = True
    has_uncommitted_changes: bool = False
    source_repo_path: str


class WorkspaceEngine(ABC):
    """Manage isolated Git worktrees. Never mutate the user's primary checkout."""

    @abstractmethod
    async def create_worktree(
        self,
        *,
        project_id: UUID,
        execution_session_id: UUID,
        source_repo_path: str,
        base_branch: str = "main",
    ) -> WorktreeInfo:
        raise NotImplementedError

    @abstractmethod
    async def get_for_session(self, execution_session_id: UUID) -> WorktreeInfo | None:
        raise NotImplementedError

    @abstractmethod
    async def list_active(self, project_id: UUID | None = None) -> list[WorktreeInfo]:
        raise NotImplementedError

    @abstractmethod
    async def refresh_dirty_flag(self, worktree_id: UUID) -> WorktreeInfo:
        raise NotImplementedError

    @abstractmethod
    async def rollback(self, worktree_id: UUID, *, force_discard: bool = False) -> WorktreeInfo:
        raise NotImplementedError

    @abstractmethod
    async def cleanup(
        self,
        worktree_id: UUID,
        *,
        allow_discard_uncommitted: bool = False,
    ) -> WorktreeInfo:
        raise NotImplementedError
