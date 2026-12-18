"""Project continuity service — 'Continue where we left off' briefing builder.

Inspects persisted DevOS state (projects, tasks, executions, recommendations,
approved memory) AND live read-only Git state for `project.local_path` when
accessible. Never mutates the repository and never fabricates missing data.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MemoryCategory, MemoryStatus, ProjectStatus, TaskStatus
from app.models.execution import ExecutionSession
from app.models.memory import MemoryEntry
from app.models.proactive import ProactiveRecommendationRow
from app.models.project import Project
from app.models.task import Task

_GIT_TIMEOUT_SECONDS = 3.0


async def _run_git_readonly(repo_path: Path, *args: str) -> str | None:
    """Execute a read-only git command without a shell; return stdout or None."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "git",
            "-C",
            str(repo_path),
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=_GIT_TIMEOUT_SECONDS)
        if proc.returncode != 0:
            return None
        return stdout.decode("utf-8", errors="replace").strip()
    except (OSError, asyncio.TimeoutError):
        return None


async def inspect_repo_state(local_path: str | None) -> dict[str, Any]:
    """Return observed read-only Git state for a local path (never mutates)."""
    if not local_path or not local_path.strip():
        return {"available": False, "reason": "No local_path configured on project."}
    path = Path(local_path).expanduser()
    if not path.exists() or not path.is_dir():
        return {
            "available": False,
            "path": str(path),
            "reason": "Directory does not exist or external volume is not mounted.",
        }
    is_git = await _run_git_readonly(path, "rev-parse", "--is-inside-work-tree")
    if is_git != "true":
        return {
            "available": False,
            "path": str(path),
            "reason": "Directory is not a Git repository.",
        }
    status_out = await _run_git_readonly(path, "status", "--short", "-b")
    log_out = await _run_git_readonly(path, "log", "-n", "5", "--oneline")

    status_lines = status_out.splitlines() if status_out else []
    branch_line = status_lines[0].removeprefix("## ").strip() if status_lines else "unknown"
    changed_files = [ln for ln in status_lines[1:] if ln.strip()]
    recent_commits = [ln for ln in (log_out.splitlines() if log_out else []) if ln.strip()]

    return {
        "available": True,
        "path": str(path),
        "branch": branch_line,
        "dirty": len(changed_files) > 0,
        "changed_count": len(changed_files),
        "changed_sample": changed_files[:15],
        "recent_commits": recent_commits[:5],
    }


async def resolve_target_project(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    user_id: UUID | None = None,
) -> Project | None:
    if project_id is not None:
        return await db.get(Project, project_id)
    stmt = (
        select(Project)
        .where(Project.status != ProjectStatus.ARCHIVED.value)
        .order_by(Project.updated_at.desc())
        .limit(1)
    )
    if user_id is not None:
        owned = await db.execute(stmt.where(Project.owner_id == user_id))
        hit = owned.scalar_one_or_none()
        if hit is not None:
            return hit
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def build_continuation_brief(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    user_id: UUID | None = None,
) -> dict[str, Any]:
    """Assemble an observed-facts project resumption brief (no side effects)."""
    project = await resolve_target_project(db, project_id=project_id, user_id=user_id)
    if project is None:
        return {
            "found": False,
            "project": None,
            "repo": None,
            "tasks": {"open": [], "blocked_or_failed": [], "recently_completed": []},
            "executions": [],
            "recommendations": [],
            "memories": [],
            "summary_text": (
                "No active project is registered in DevOS yet. "
                "Register a project with its local repository path (or select one) "
                "and I will track where you left off."
            ),
            "next_step": "Create or link a project in DevOS.",
        }

    open_statuses = [
        TaskStatus.PENDING.value,
        TaskStatus.QUEUED.value,
        TaskStatus.RUNNING.value,
    ]
    blocked_statuses = [TaskStatus.BLOCKED.value, TaskStatus.FAILED.value]

    open_tasks = list(
        (
            await db.execute(
                select(Task)
                .where(Task.project_id == project.id, Task.status.in_(open_statuses))
                .order_by(Task.updated_at.desc())
                .limit(8)
            )
        )
        .scalars()
        .all()
    )
    blocked_tasks = list(
        (
            await db.execute(
                select(Task)
                .where(Task.project_id == project.id, Task.status.in_(blocked_statuses))
                .order_by(Task.updated_at.desc())
                .limit(8)
            )
        )
        .scalars()
        .all()
    )
    completed_tasks = list(
        (
            await db.execute(
                select(Task)
                .where(Task.project_id == project.id, Task.status == TaskStatus.COMPLETED.value)
                .order_by(Task.updated_at.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    )

    executions = list(
        (
            await db.execute(
                select(ExecutionSession)
                .where(ExecutionSession.project_id == project.id)
                .order_by(ExecutionSession.updated_at.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    )
    recommendations = list(
        (
            await db.execute(
                select(ProactiveRecommendationRow)
                .where(
                    ProactiveRecommendationRow.project_id == project.id,
                    ProactiveRecommendationRow.status == "open",
                )
                .order_by(ProactiveRecommendationRow.created_at.desc())
                .limit(5)
            )
        )
        .scalars()
        .all()
    )

    continuity_categories = [
        MemoryCategory.OUTSTANDING_TASK.value,
        MemoryCategory.KNOWN_ISSUE.value,
        MemoryCategory.PROJECT_DECISION.value,
        MemoryCategory.PROJECT_HISTORY.value,
    ]
    memories = list(
        (
            await db.execute(
                select(MemoryEntry)
                .where(
                    MemoryEntry.project_id == project.id,
                    MemoryEntry.status == MemoryStatus.APPROVED.value,
                    MemoryEntry.category.in_(continuity_categories),
                )
                .order_by(MemoryEntry.updated_at.desc())
                .limit(6)
            )
        )
        .scalars()
        .all()
    )

    repo = await inspect_repo_state(project.local_path)

    awaiting = [
        e for e in executions if e.status in {"awaiting_approval", "awaiting_change_review"}
    ]
    if awaiting:
        next_step = (
            f"Review and approve/reject pending execution session {str(awaiting[0].id)[:8]} "
            f"({awaiting[0].status})."
        )
    elif blocked_tasks:
        next_step = f"Unblock or inspect failed task: {blocked_tasks[0].title}."
    elif open_tasks:
        next_step = f"Resume next open task: {open_tasks[0].title}."
    elif repo.get("available") and repo.get("dirty"):
        next_step = (
            f"Review {repo['changed_count']} uncommitted change(s) on `{repo['branch']}`."
        )
    else:
        next_step = "No open tasks or uncommitted changes detected; specify your next objective."

    lines = [
        f"**Project:** {project.name} (`{project.status}`)",
        "",
        "**Observed repository state:**",
    ]
    if repo.get("available"):
        lines.append(f"- Path: `{repo['path']}`")
        lines.append(f"- Branch: `{repo['branch']}`")
        if repo["dirty"]:
            lines.append(f"- Working tree: {repo['changed_count']} uncommitted change(s)")
            for item in repo["changed_sample"][:6]:
                lines.append(f"  - `{item}`")
        else:
            lines.append("- Working tree: clean")
        if repo["recent_commits"]:
            lines.append("- Recent commits:")
            for c in repo["recent_commits"]:
                lines.append(f"  - `{c}`")
    else:
        lines.append(f"- Unavailable: {repo.get('reason')}")

    lines.append("")
    lines.append("**Tasks & executions (DevOS DB):**")
    if blocked_tasks:
        lines.append(f"- Blocked/failed ({len(blocked_tasks)}):")
        for t in blocked_tasks[:5]:
            lines.append(f"  - [{t.status}] {t.title}")
    if open_tasks:
        lines.append(f"- Open/in-progress ({len(open_tasks)}):")
        for t in open_tasks[:5]:
            lines.append(f"  - [{t.status}] {t.title}")
    if completed_tasks:
        lines.append(f"- Recently completed ({len(completed_tasks)}):")
        for t in completed_tasks[:3]:
            lines.append(f"  - [completed] {t.title}")
    if not (blocked_tasks or open_tasks or completed_tasks):
        lines.append("- No tasks recorded yet.")

    if executions:
        lines.append(f"- Recent executions ({len(executions)}):")
        for e in executions[:3]:
            req = (e.request_text or "").strip().replace("\n", " ")[:70]
            lines.append(f"  - `{str(e.id)[:8]}` · {e.status} · {req}")

    if memories:
        lines.append("")
        lines.append("**Relevant approved memory:**")
        for m in memories[:5]:
            lines.append(f"- [{m.category}] {m.title}")

    if recommendations:
        lines.append("")
        lines.append(f"**Open proactive recommendations ({len(recommendations)}):**")
        for r in recommendations[:3]:
            lines.append(f"- {r.title} ({r.priority})")

    lines.extend(
        [
            "",
            f"**Recommended next step:** {next_step}",
            "**Actions performed:** Read-only inspection only; no files or services were modified.",
        ]
    )

    return {
        "found": True,
        "project": {
            "id": str(project.id),
            "name": project.name,
            "status": project.status,
            "local_path": project.local_path,
        },
        "repo": repo,
        "tasks": {
            "open": [{"id": str(t.id), "title": t.title, "status": t.status} for t in open_tasks],
            "blocked_or_failed": [
                {"id": str(t.id), "title": t.title, "status": t.status} for t in blocked_tasks
            ],
            "recently_completed": [
                {"id": str(t.id), "title": t.title, "status": t.status} for t in completed_tasks
            ],
        },
        "executions": [
            {"id": str(e.id), "status": e.status, "request_text": (e.request_text or "")[:120]}
            for e in executions
        ],
        "recommendations": [
            {"id": str(r.id), "title": r.title, "priority": r.priority} for r in recommendations
        ],
        "memories": [
            {"id": str(m.id), "category": m.category, "title": m.title} for m in memories
        ],
        "next_step": next_step,
        "summary_text": "\n".join(lines),
    }
