"""Git / sandbox command tool adapters."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.sandbox import SandboxRequest
from app.interfaces.tools import ToolResult
from app.services.sandbox import get_sandbox


async def git_diff(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    cwd = arguments.get("worktree_path") or arguments.get("cwd")
    if not cwd:
        return ToolResult(
            tool_id="git_diff",
            ok=False,
            executed=False,
            error="missing_cwd",
            message="git_diff requires worktree_path",
        )
    if dry_run:
        return ToolResult(
            tool_id="git_diff",
            ok=True,
            executed=False,
            output={"dry_run": True},
            message="git_diff validated (dry_run)",
        )
    base = arguments.get("base") or "HEAD"
    sandbox = get_sandbox(db)
    result = await sandbox.run(
        SandboxRequest(
            argv=["git", "diff", str(base)],
            cwd=str(cwd),
            worktree_id=UUID(str(arguments["worktree_id"])) if arguments.get("worktree_id") else None,
            execution_session_id=(
                UUID(str(arguments["execution_session_id"]))
                if arguments.get("execution_session_id")
                else None
            ),
            project_id=UUID(str(arguments["project_id"])) if arguments.get("project_id") else None,
        )
    )
    return ToolResult(
        tool_id="git_diff",
        ok=result.ok,
        executed=result.executed,
        output={
            "diff": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "audit_id": str(result.audit_id) if result.audit_id else None,
        },
        error=result.denial_reason,
        message="git diff captured" if result.executed else (result.denial_reason or "not executed"),
    )


async def run_pytest(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    cwd = arguments.get("worktree_path") or arguments.get("cwd")
    if not cwd:
        return ToolResult(
            tool_id="pytest",
            ok=False,
            executed=False,
            error="missing_cwd",
            message="pytest requires worktree_path",
        )
    extra = arguments.get("args") or []
    if not isinstance(extra, list):
        return ToolResult(
            tool_id="pytest",
            ok=False,
            executed=False,
            error="invalid_args",
            message="pytest args must be a list",
        )
    argv = ["pytest", "-q", *[str(a) for a in extra]]
    if dry_run:
        return ToolResult(
            tool_id="pytest",
            ok=True,
            executed=False,
            output={"dry_run": True, "argv": argv},
            message="pytest validated (dry_run)",
        )
    sandbox = get_sandbox(db)
    result = await sandbox.run(
        SandboxRequest(
            argv=argv,
            cwd=str(cwd),
            timeout_seconds=int(arguments.get("timeout_seconds") or 120),
            worktree_id=UUID(str(arguments["worktree_id"])) if arguments.get("worktree_id") else None,
            execution_session_id=(
                UUID(str(arguments["execution_session_id"]))
                if arguments.get("execution_session_id")
                else None
            ),
            project_id=UUID(str(arguments["project_id"])) if arguments.get("project_id") else None,
            agent_run_id=(
                UUID(str(arguments["agent_run_id"])) if arguments.get("agent_run_id") else None
            ),
        )
    )
    return ToolResult(
        tool_id="pytest",
        ok=result.ok,
        executed=result.executed,
        output={
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "audit_id": str(result.audit_id) if result.audit_id else None,
        },
        error=result.denial_reason,
        message="pytest finished" if result.executed else (result.denial_reason or "not executed"),
    )
