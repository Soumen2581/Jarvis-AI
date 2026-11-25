"""Diff / changeset tracking for autonomous executions."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.changeset import ExecutionChangeset
from app.models.enums import AgentEventType, ChangeReviewStatus
from app.models.worktree import ExecutionWorktree
from app.services import events as event_service


async def _git(cwd: Path, *args: str) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out_b, err_b = await proc.communicate()
    return (
        int(proc.returncode or 0),
        out_b.decode("utf-8", errors="replace"),
        err_b.decode("utf-8", errors="replace"),
    )


async def capture_changeset(
    db: AsyncSession,
    *,
    execution_session_id: UUID,
    worktree_id: UUID | None,
    agent_run_id: UUID | None = None,
    agent_id: str | None = None,
    summary: str | None = None,
    test_results: dict | None = None,
) -> ExecutionChangeset:
    wt = None
    if worktree_id:
        wt = await db.get(ExecutionWorktree, worktree_id)
    if wt is None:
        wt = await db.scalar(
            select(ExecutionWorktree)
            .where(ExecutionWorktree.execution_session_id == execution_session_id)
            .order_by(ExecutionWorktree.created_at.desc())
            .limit(1)
        )
    if wt is None:
        raise ValueError("no_worktree")

    root = Path(wt.path)
    code, name_status, _ = await _git(root, "diff", "--name-status", wt.base_commit or "HEAD")
    if code != 0:
        code, name_status, _ = await _git(root, "status", "--porcelain")

    files: list[dict] = []
    added = modified = deleted = 0
    for line in name_status.splitlines():
        line = line.strip()
        if not line:
            continue
        # name-status: "A\tpath" or porcelain: " M path"
        if "\t" in line:
            status, path = line.split("\t", 1)
            status = status.strip()[:1]
        else:
            status, path = line[:2].strip()[:1] or "M", line[3:].strip()
        action = {"A": "added", "M": "modified", "D": "deleted", "?": "added"}.get(status, "modified")
        if action == "added":
            added += 1
        elif action == "deleted":
            deleted += 1
        else:
            modified += 1
        files.append({"path": path, "action": action})

    _, diff_text, _ = await _git(root, "diff", wt.base_commit or "HEAD")
    if not diff_text.strip():
        _, untracked_diff, _ = await _git(root, "diff", "--no-index", "/dev/null", ".")
        # ignore failure for empty
        diff_text = diff_text or ""

    # Include untracked via status porcelain if needed
    if not files:
        _, porcelain, _ = await _git(root, "status", "--porcelain")
        for line in porcelain.splitlines():
            if not line.strip():
                continue
            path = line[3:].strip()
            status = line[:2]
            if "??" in status:
                added += 1
                files.append({"path": path, "action": "added"})
                # Append file content as a synthetic diff hunk
                try:
                    content = (root / path).read_text(encoding="utf-8", errors="replace")
                    diff_text += f"\ndiff --git a/{path} b/{path}\n--- /dev/null\n+++ b/{path}\n"
                    for ln in content.splitlines():
                        diff_text += f"+{ln}\n"
                except OSError:
                    pass
            elif "D" in status:
                deleted += 1
                files.append({"path": path, "action": "deleted"})
            else:
                modified += 1
                files.append({"path": path, "action": "modified"})

    changeset = ExecutionChangeset(
        execution_session_id=execution_session_id,
        worktree_id=wt.id,
        agent_run_id=agent_run_id,
        agent_id=agent_id,
        files_added=added,
        files_modified=modified,
        files_deleted=deleted,
        changed_files=files,
        diff_text=diff_text[:500_000],
        summary=summary,
        test_results=test_results or {},
        review_status=ChangeReviewStatus.PENDING.value,
    )
    db.add(changeset)
    await db.flush()

    await event_service.emit_event(
        db,
        session_id=execution_session_id,
        event_type=AgentEventType.DIFF_GENERATED,
        message=f"Changeset: +{added} ~{modified} -{deleted}",
        agent_run_id=agent_run_id,
        payload={
            "changeset_id": str(changeset.id),
            "files_added": added,
            "files_modified": modified,
            "files_deleted": deleted,
            "files": files[:100],
        },
    )
    return changeset


async def list_changesets(
    db: AsyncSession, execution_session_id: UUID
) -> list[ExecutionChangeset]:
    result = await db.execute(
        select(ExecutionChangeset)
        .where(ExecutionChangeset.execution_session_id == execution_session_id)
        .order_by(ExecutionChangeset.created_at.asc())
    )
    return list(result.scalars().all())


async def aggregate_diff(db: AsyncSession, execution_session_id: UUID) -> dict:
    items = await list_changesets(db, execution_session_id)
    if not items:
        return {
            "files_added": 0,
            "files_modified": 0,
            "files_deleted": 0,
            "changed_files": [],
            "diff_text": "",
            "changesets": [],
        }
    latest = items[-1]
    return {
        "files_added": latest.files_added,
        "files_modified": latest.files_modified,
        "files_deleted": latest.files_deleted,
        "changed_files": latest.changed_files,
        "diff_text": latest.diff_text,
        "changesets": [
            {
                "id": str(c.id),
                "agent_id": c.agent_id,
                "files_added": c.files_added,
                "files_modified": c.files_modified,
                "files_deleted": c.files_deleted,
                "review_status": c.review_status,
                "summary": c.summary,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in items
        ],
    }
