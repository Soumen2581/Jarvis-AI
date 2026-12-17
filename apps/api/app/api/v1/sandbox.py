"""Sandbox capability discovery (no unrestricted shell)."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, get_current_principal, require_operator
from app.db.session import get_db
from app.services.sandbox import ALLOWED_COMMANDS, get_sandbox
from app.services.worktrees import get_worktree_manager

router = APIRouter(prefix="/sandbox", tags=["sandbox"])


@router.get("/status")
async def sandbox_status(
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    del principal
    adapter = get_sandbox(db)
    return {
        **adapter.describe(),
        "allowed_command_details": {
            name: {
                "subcommands": sorted(meta.get("subcommands") or []),
                "requires_approval_subcommands": sorted(
                    meta.get("requires_approval_subcommands") or []
                ),
                "deny_subcommands": sorted(meta.get("deny_subcommands") or []),
            }
            for name, meta in ALLOWED_COMMANDS.items()
        },
    }


@router.get("/worktrees")
async def list_worktrees(
    project_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[dict]:
    from uuid import UUID

    from app.core.auth import assert_project_access
    from app.models.project import Project

    pid = UUID(project_id) if project_id else None
    if pid is not None:
        project = await db.get(Project, pid)
        if project is not None:
            await assert_project_access(db, project, principal)
    items = await get_worktree_manager(db).list_active(pid)
    return [i.model_dump(mode="json") for i in items]
