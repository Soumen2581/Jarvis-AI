"""Filesystem tool adapters — worktree-jailed only."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.tools import ToolResult
from app.services import fs_ops


def _worktree_path(arguments: dict[str, Any]) -> str | None:
    return arguments.get("worktree_path") or arguments.get("cwd")


async def fs_read(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    _ = db
    root = _worktree_path(arguments)
    path = arguments.get("path")
    if not root or not path:
        return ToolResult(
            tool_id="fs_read",
            ok=False,
            executed=False,
            error="missing_arguments",
            message="fs_read requires worktree_path and path",
        )
    if dry_run:
        return ToolResult(
            tool_id="fs_read",
            ok=True,
            executed=False,
            output={"dry_run": True, "path": path},
            message="fs_read validated (dry_run)",
        )
    try:
        content = fs_ops.read_file(root, str(path))
    except fs_ops.FsOpsError as exc:
        return ToolResult(
            tool_id="fs_read",
            ok=False,
            executed=False,
            error=str(exc),
            message=f"fs_read failed: {exc}",
        )
    return ToolResult(
        tool_id="fs_read",
        ok=True,
        executed=True,
        output={"path": path, "content": content, "untrusted": True},
        message=f"Read {path}",
    )


async def fs_write(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    _ = db
    root = _worktree_path(arguments)
    path = arguments.get("path")
    content = arguments.get("content")
    approved = bool(arguments.get("approved") or arguments.get("DEVOS_APPROVED_WRITE"))
    if not root or path is None or content is None:
        return ToolResult(
            tool_id="fs_write",
            ok=False,
            executed=False,
            error="missing_arguments",
            message="fs_write requires worktree_path, path, content",
        )
    if dry_run:
        return ToolResult(
            tool_id="fs_write",
            ok=True,
            executed=False,
            output={"dry_run": True, "path": path, "bytes": len(str(content))},
            message="fs_write validated (dry_run)",
        )
    if not approved:
        return ToolResult(
            tool_id="fs_write",
            ok=False,
            executed=False,
            error="approval_required",
            message="fs_write requires approved=true from an authorized execution gate",
        )
    try:
        meta = fs_ops.write_file(root, str(path), str(content))
    except fs_ops.FsOpsError as exc:
        return ToolResult(
            tool_id="fs_write",
            ok=False,
            executed=False,
            error=str(exc),
            message=f"fs_write failed: {exc}",
        )
    return ToolResult(
        tool_id="fs_write",
        ok=True,
        executed=True,
        output=meta,
        message=f"Wrote {path}",
    )


async def fs_delete(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    _ = db
    root = _worktree_path(arguments)
    path = arguments.get("path")
    approved = bool(arguments.get("approved") or arguments.get("DEVOS_APPROVED_DELETE"))
    if not root or not path:
        return ToolResult(
            tool_id="fs_delete",
            ok=False,
            executed=False,
            error="missing_arguments",
            message="fs_delete requires worktree_path and path",
        )
    if dry_run:
        return ToolResult(
            tool_id="fs_delete",
            ok=True,
            executed=False,
            output={"dry_run": True, "path": path},
            message="fs_delete validated (dry_run)",
        )
    if not approved:
        return ToolResult(
            tool_id="fs_delete",
            ok=False,
            executed=False,
            error="approval_required",
            message="fs_delete requires explicit approved=true",
        )
    try:
        meta = fs_ops.delete_file(root, str(path))
    except fs_ops.FsOpsError as exc:
        return ToolResult(
            tool_id="fs_delete",
            ok=False,
            executed=False,
            error=str(exc),
            message=f"fs_delete failed: {exc}",
        )
    return ToolResult(
        tool_id="fs_delete",
        ok=True,
        executed=True,
        output=meta,
        message=f"Deleted {path}",
    )
