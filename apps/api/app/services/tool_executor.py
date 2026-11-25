"""Permission-aware tool executor.

Does not fabricate successful tool runs. Disabled or unavailable adapters
return executed=False with an explicit message.
"""

from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.tools import ToolExecutor, ToolInvocation, ToolResult
from app.services.agents import get_agent
from app.tools.registry import get_tool

AdapterFn = Callable[..., Awaitable[ToolResult]]


def _load_adapter(path: str) -> AdapterFn | None:
    """Load `module.sub:callable` adapter reference."""
    if ":" not in path:
        return None
    module_name, attr = path.split(":", 1)
    try:
        module = importlib.import_module(module_name)
        fn = getattr(module, attr, None)
        if callable(fn):
            return fn  # type: ignore[return-value]
    except Exception:  # noqa: BLE001
        return None
    return None


class RegistryToolExecutor(ToolExecutor):
    def __init__(self, db: AsyncSession | None = None) -> None:
        self.db = db

    async def invoke(self, invocation: ToolInvocation) -> ToolResult:
        tool = get_tool(invocation.tool_id)
        if tool is None:
            return ToolResult(
                tool_id=invocation.tool_id,
                ok=False,
                executed=False,
                error="unknown_tool",
                message=f"Unknown tool '{invocation.tool_id}'",
            )

        if not tool.enabled:
            return ToolResult(
                tool_id=tool.id,
                ok=False,
                executed=False,
                error="tool_disabled",
                message=(
                    f"Tool '{tool.id}' is registered but not enabled in this phase. "
                    "No action was executed."
                ),
            )

        if invocation.agent_id:
            agent = get_agent(invocation.agent_id)
            if agent is None:
                return ToolResult(
                    tool_id=tool.id,
                    ok=False,
                    executed=False,
                    error="unknown_agent",
                    message=f"Unknown agent '{invocation.agent_id}'",
                )
            # Agent catalog is the allow-list; permissions are an additional gate.
            if tool.id not in agent.tools:
                return ToolResult(
                    tool_id=tool.id,
                    ok=False,
                    executed=False,
                    error="permission_denied",
                    message=(
                        f"Agent '{invocation.agent_id}' is not permitted to use tool '{tool.id}'"
                    ),
                )
            missing = [p for p in tool.permissions_required if p not in agent.permissions]
            if missing:
                return ToolResult(
                    tool_id=tool.id,
                    ok=False,
                    executed=False,
                    error="permission_denied",
                    message=f"Agent lacks permissions: {', '.join(missing)}",
                )

        if tool.requires_approval and not invocation.dry_run:
            return ToolResult(
                tool_id=tool.id,
                ok=False,
                executed=False,
                error="approval_required",
                message=(
                    f"Tool '{tool.id}' requires an explicit approval gate before execution. "
                    "No action was executed."
                ),
            )

        arguments: dict[str, Any] = dict(invocation.arguments or {})
        if invocation.execution_session_id and "execution_session_id" not in arguments:
            arguments["execution_session_id"] = str(invocation.execution_session_id)

        if tool.adapter:
            adapter = _load_adapter(tool.adapter)
            if adapter is None:
                return ToolResult(
                    tool_id=tool.id,
                    ok=False,
                    executed=False,
                    error="adapter_unavailable",
                    message=(
                        f"Adapter '{tool.adapter}' could not be loaded. No action was executed."
                    ),
                )
            if self.db is None:
                if invocation.dry_run:
                    return ToolResult(
                        tool_id=tool.id,
                        ok=True,
                        executed=False,
                        output={"dry_run": True, "arguments": arguments},
                        message=f"Tool '{tool.id}' validated (dry_run; no DB session).",
                    )
                return ToolResult(
                    tool_id=tool.id,
                    ok=False,
                    executed=False,
                    error="adapter_session_required",
                    message=(
                        f"Tool '{tool.id}' adapter requires a database session. "
                        "No action was executed."
                    ),
                )
            return await adapter(self.db, arguments=arguments, dry_run=invocation.dry_run)

        # No adapter: dry-run / catalog validation only
        return ToolResult(
            tool_id=tool.id,
            ok=True,
            executed=False,
            output={"dry_run": True, "arguments": arguments},
            message=(
                f"Tool '{tool.id}' validated. Adapter not executed "
                f"(dry_run={invocation.dry_run}, adapter=unset)."
            ),
        )


def get_tool_executor(db: AsyncSession | None = None) -> ToolExecutor:
    return RegistryToolExecutor(db)
