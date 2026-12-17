"""Tool adapters bridging the tool registry to IntegrationService."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.integrations import IntegrationInvokeRequest
from app.interfaces.tools import ToolResult
from app.services.integrations import get_integration_service


async def github_invoke(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    capability = str(arguments.get("capability") or arguments.get("capability_id") or "list_repos")
    approved = bool(arguments.get("approved", False))
    service = get_integration_service(db)
    result = await service.invoke(
        integration_id="github",
        request=IntegrationInvokeRequest(
            capability_id=capability,
            arguments={k: v for k, v in arguments.items() if k not in {"capability", "capability_id", "approved"}},
            project_id=UUID(str(arguments["project_id"])) if arguments.get("project_id") else None,
            approved=approved,
            dry_run=dry_run,
        ),
    )
    return ToolResult(
        tool_id="github",
        ok=result.ok,
        executed=result.executed,
        output=result.output,
        error=result.error,
        message=result.message,
    )


async def github_pr_invoke(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    args = {
        **arguments,
        "capability": arguments.get("capability") or "create_pull_request",
        "approved": bool(arguments.get("approved", False)),
    }
    result = await github_invoke(db, arguments=args, dry_run=dry_run)
    return ToolResult(
        tool_id="github_pr",
        ok=result.ok,
        executed=result.executed,
        output=result.output,
        error=result.error,
        message=result.message,
    )


async def browser_invoke(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    capability = str(arguments.get("capability") or "open_url")
    service = get_integration_service(db)
    result = await service.invoke(
        integration_id="browser",
        request=IntegrationInvokeRequest(
            capability_id=capability,
            arguments=arguments,
            approved=bool(arguments.get("approved", False)),
            dry_run=dry_run,
        ),
    )
    return ToolResult(
        tool_id="browser",
        ok=result.ok,
        executed=result.executed,
        output=result.output,
        error=result.error,
        message=result.message,
    )
