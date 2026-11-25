"""Git worktree manager — isolated branches per execution session.

Never modifies the user's original working tree checkout contents for coding.
Creates sibling worktrees under DEVOS_WORKTREE_ROOT.
Never auto-deletes worktrees that still have uncommitted changes.
"""

from __future__ import annotations

import asyncio
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.interfaces.workspace import WorkspaceEngine, WorktreeInfo
from app.models.enums import WorktreeStatus
from app.models.worktree import ExecutionWorktree
from app.services.event_bus import publish_system_event

_SAFE_BRANCH = re.compile(r"[^a-zA-Z0-9._/-]+")


class WorktreeError(Exception):
    pass


class WorktreeConflictError(WorktreeError):
    pass


class WorktreeDirtyError(WorktreeError):
    pass


async def _run_git(cwd: Path, *args: str, timeout: float = 60) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        await proc.communicate()
        raise WorktreeError(f"git {' '.join(args)} timed out") from None
    return (
        int(proc.returncode or 0),
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


def _to_info(row: ExecutionWorktree) -> WorktreeInfo:
    return WorktreeInfo(
        id=row.id,
        project_id=row.project_id,
        execution_session_id=row.execution_session_id,
        path=row.path,
        branch_name=row.branch_name,
        base_commit=row.base_commit,
        status=row.status,
        locked=row.locked,
        has_uncommitted_changes=row.has_uncommitted_changes,
        source_repo_path=row.source_repo_path,
    )


class GitWorktreeManager(WorkspaceEngine):
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.settings = get_settings()

    async def create_worktree(
        self,
        *,
        project_id: UUID,
        execution_session_id: UUID,
        source_repo_path: str,
        base_branch: str = "main",
    ) -> WorktreeInfo:
        existing = await self.get_for_session(execution_session_id)
        if existing and existing.status not in {
            WorktreeStatus.REMOVED.value,
            WorktreeStatus.FAILED.value,
        }:
            raise WorktreeConflictError(
                f"Execution {execution_session_id} already has worktree {existing.path}"
            )

        # Prevent two active locked worktrees writing the same path; path is unique per session.
        source = Path(source_repo_path).expanduser().resolve()
        if not source.is_dir():
            raise WorktreeError("source_repo_path is not a directory")
        if not (source / ".git").exists() and not (source / ".git").is_file():
            # Allow bare .git file (worktree) or directory
            code, _, err = await _run_git(source, "rev-parse", "--is-inside-work-tree")
            if code != 0:
                raise WorktreeError(f"source is not a git repository: {err.strip()}")

        root = Path(self.settings.worktree_root).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        branch = _SAFE_BRANCH.sub("-", f"devos/{execution_session_id.hex[:12]}-{uuid4().hex[:6]}")
        target = root / str(project_id) / str(execution_session_id)

        if target.exists():
            raise WorktreeConflictError(f"Worktree path already exists: {target}")

        # Ensure only one active locked worktree per path; also block concurrent session reuse.
        active = await self.db.scalar(
            select(ExecutionWorktree).where(
                ExecutionWorktree.execution_session_id == execution_session_id,
                ExecutionWorktree.status == WorktreeStatus.ACTIVE.value,
            )
        )
        if active is not None:
            raise WorktreeConflictError("Active worktree already locked for this session")

        code, base_sha, err = await _run_git(source, "rev-parse", base_branch)
        if code != 0:
            code, base_sha, err = await _run_git(source, "rev-parse", "HEAD")
            if code != 0:
                raise WorktreeError(f"Cannot resolve base commit: {err.strip()}")
        base_sha = base_sha.strip()

        row = ExecutionWorktree(
            project_id=project_id,
            execution_session_id=execution_session_id,
            path=str(target),
            branch_name=branch,
            base_commit=base_sha,
            status=WorktreeStatus.PENDING.value,
            locked=True,
            source_repo_path=str(source),
        )
        self.db.add(row)
        await self.db.flush()

        target.parent.mkdir(parents=True, exist_ok=True)
        code, out, err = await _run_git(
            source,
            "worktree",
            "add",
            "-b",
            branch,
            str(target),
            base_sha,
            timeout=120,
        )
        if code != 0:
            row.status = WorktreeStatus.FAILED.value
            row.error = (err or out)[:2000]
            row.locked = False
            await self.db.flush()
            raise WorktreeError(f"git worktree add failed: {row.error}")

        row.status = WorktreeStatus.ACTIVE.value
        await publish_system_event(
            self.db,
            subsystem="worktree",
            event_type="worktree.created",
            message=f"Created worktree {branch}",
            project_id=project_id,
            execution_session_id=execution_session_id,
            payload={
                "worktree_id": str(row.id),
                "path": str(target),
                "branch": branch,
                "base_commit": base_sha,
            },
        )
        await self.db.flush()
        return _to_info(row)

    async def get_for_session(self, execution_session_id: UUID) -> WorktreeInfo | None:
        row = await self.db.scalar(
            select(ExecutionWorktree)
            .where(ExecutionWorktree.execution_session_id == execution_session_id)
            .order_by(ExecutionWorktree.created_at.desc())
            .limit(1)
        )
        return _to_info(row) if row else None

    async def list_active(self, project_id: UUID | None = None) -> list[WorktreeInfo]:
        stmt = select(ExecutionWorktree).where(
            ExecutionWorktree.status.in_(
                [WorktreeStatus.ACTIVE.value, WorktreeStatus.DIRTY.value, WorktreeStatus.PENDING.value]
            )
        )
        if project_id is not None:
            stmt = stmt.where(ExecutionWorktree.project_id == project_id)
        result = await self.db.execute(stmt.order_by(ExecutionWorktree.created_at.desc()))
        return [_to_info(r) for r in result.scalars().all()]

    async def refresh_dirty_flag(self, worktree_id: UUID) -> WorktreeInfo:
        row = await self.db.get(ExecutionWorktree, worktree_id)
        if row is None:
            raise WorktreeError("worktree_not_found")
        path = Path(row.path)
        if not path.exists():
            row.has_uncommitted_changes = False
            await self.db.flush()
            return _to_info(row)
        code, out, _ = await _run_git(path, "status", "--porcelain")
        dirty = code == 0 and bool(out.strip())
        row.has_uncommitted_changes = dirty
        if dirty and row.status == WorktreeStatus.ACTIVE.value:
            row.status = WorktreeStatus.DIRTY.value
        elif not dirty and row.status == WorktreeStatus.DIRTY.value:
            row.status = WorktreeStatus.ACTIVE.value
        await self.db.flush()
        return _to_info(row)

    async def rollback(self, worktree_id: UUID, *, force_discard: bool = False) -> WorktreeInfo:
        """Reset worktree to base_commit. Does not touch the original repo working tree."""
        row = await self.db.get(ExecutionWorktree, worktree_id)
        if row is None:
            raise WorktreeError("worktree_not_found")
        path = Path(row.path)
        if not path.exists():
            raise WorktreeError("worktree_path_missing")
        if not force_discard:
            await self.refresh_dirty_flag(worktree_id)
            row = await self.db.get(ExecutionWorktree, worktree_id)
            assert row is not None
        code, out, err = await _run_git(path, "reset", "--hard", row.base_commit or "HEAD")
        if code != 0:
            raise WorktreeError(f"rollback reset failed: {err or out}")
        await _run_git(path, "clean", "-fd")
        row.has_uncommitted_changes = False
        row.status = WorktreeStatus.ACTIVE.value
        await publish_system_event(
            self.db,
            subsystem="worktree",
            event_type="worktree.rollback",
            message="Worktree rolled back to base commit",
            project_id=row.project_id,
            execution_session_id=row.execution_session_id,
            payload={"worktree_id": str(row.id), "base_commit": row.base_commit},
        )
        await self.db.flush()
        return _to_info(row)

    async def cleanup(
        self,
        worktree_id: UUID,
        *,
        allow_discard_uncommitted: bool = False,
    ) -> WorktreeInfo:
        row = await self.db.get(ExecutionWorktree, worktree_id)
        if row is None:
            raise WorktreeError("worktree_not_found")
        await self.refresh_dirty_flag(worktree_id)
        row = await self.db.get(ExecutionWorktree, worktree_id)
        assert row is not None
        if row.has_uncommitted_changes and not allow_discard_uncommitted:
            raise WorktreeDirtyError(
                "Refusing to remove worktree with uncommitted changes. "
                "Pass allow_discard_uncommitted=True after explicit approval."
            )

        row.status = WorktreeStatus.CLEANING.value
        await self.db.flush()
        source = Path(row.source_repo_path)
        path = Path(row.path)
        if source.exists() and path.exists():
            code, out, err = await _run_git(source, "worktree", "remove", "--force", str(path))
            if code != 0 and path.exists():
                # Fallback: remove directory then prune
                shutil.rmtree(path, ignore_errors=True)
                await _run_git(source, "worktree", "prune")
                if path.exists():
                    row.status = WorktreeStatus.FAILED.value
                    row.error = f"cleanup failed: {err or out}"
                    await self.db.flush()
                    raise WorktreeError(row.error)
        elif path.exists():
            shutil.rmtree(path, ignore_errors=True)

        # Best-effort delete branch (may fail if checked out elsewhere)
        if source.exists():
            await _run_git(source, "branch", "-D", row.branch_name)

        row.status = WorktreeStatus.REMOVED.value
        row.locked = False
        row.removed_at = datetime.now(UTC)
        await publish_system_event(
            self.db,
            subsystem="worktree",
            event_type="worktree.removed",
            message="Worktree cleaned up",
            project_id=row.project_id,
            execution_session_id=row.execution_session_id,
            payload={"worktree_id": str(row.id)},
        )
        await self.db.flush()
        return _to_info(row)


def get_worktree_manager(db: AsyncSession) -> GitWorktreeManager:
    return GitWorktreeManager(db)
