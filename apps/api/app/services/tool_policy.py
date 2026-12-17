"""MCP & OpenJarvis tool permission overlay (DevOS control plane).

OpenJarvis owns all MCP server connections and lifecycle. DevOS does NOT open
duplicate MCP connections; it layers risk classification, permission checks,
and approval requirements onto discovered tools.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.jarvis_platform import ActionRiskClass, ToolPermissionMeta

_READ_ONLY_KEYWORDS = (
    "read",
    "get",
    "list",
    "search",
    "find",
    "status",
    "health",
    "info",
    "telemetry",
    "diff",
    "log",
    "inspect",
    "fetch",
    "recall",
    "query",
    "models",
    "traces",
)

_DESTRUCTIVE_KEYWORDS = (
    "delete",
    "remove",
    "drop",
    "rm",
    "purge",
    "wipe",
    "destroy",
    "reset",
    "force_push",
    "kill",
    "shutdown",
    "shell",
    "exec",
    "bash",
    "sudo",
    "format",
    "truncate",
)

_REVERSIBLE_KEYWORDS = (
    "write",
    "edit",
    "update",
    "patch",
    "create",
    "rename",
    "move",
    "mkdir",
    "propose",
    "stage",
    "commit",
    "save",
    "store",
)

_EXTERNAL_KEYWORDS = (
    "send",
    "email",
    "post",
    "publish",
    "push",
    "deploy",
    "webhook",
    "slack",
    "tweet",
    "issue",
    "pr",
    "pull_request",
    "message",
    "call",
    "notify",
    "pay",
    "transfer",
    "purchase",
    "upload",
    "http",
)


def classify_tool_permission(tool: dict[str, Any]) -> ToolPermissionMeta:
    """Derive safe-by-default risk & approval metadata for a discovered tool."""
    name = str(tool.get("name") or tool.get("id") or "unknown").strip()
    description = str(tool.get("description") or "").strip()
    server = tool.get("server") or tool.get("mcp_server")
    schema = tool.get("input_schema") or tool.get("inputSchema") or tool.get("parameters") or {}
    status = str(tool.get("status") or "available")
    if name.lower() in {"shell", "bash", "sh", "exec"}:
        status = "disabled"

    low = name.lower()
    tokens = {tok for tok in re.split(r"[\W_]+", low) if tok}
    has_destructive = bool(tokens & set(_DESTRUCTIVE_KEYWORDS)) or "force_push" in low
    has_external = bool(tokens & set(_EXTERNAL_KEYWORDS)) or "pull_request" in low
    has_reversible = bool(tokens & set(_REVERSIBLE_KEYWORDS))
    has_read_only = bool(tokens & set(_READ_ONLY_KEYWORDS))

    if has_destructive:
        risk = ActionRiskClass.DESTRUCTIVE
        perm = "operator"
        requires_approval = True
        timeout = 30
    elif has_external:
        risk = ActionRiskClass.EXTERNAL_SIDE_EFFECT
        perm = "operator"
        requires_approval = True
        timeout = 30
    elif has_reversible:
        risk = ActionRiskClass.REVERSIBLE
        perm = "operator"
        requires_approval = True
        timeout = 60
    elif has_read_only:
        risk = ActionRiskClass.READ_ONLY
        perm = "viewer"
        requires_approval = False
        timeout = 20
    else:
        # Unknown tools default to external side effect + explicit approval required
        risk = ActionRiskClass.EXTERNAL_SIDE_EFFECT
        perm = "operator"
        requires_approval = True
        timeout = 30

    return ToolPermissionMeta(
        name=name,
        description=description,
        server=str(server) if server else None,
        input_schema=schema if isinstance(schema, dict) else {},
        risk_class=risk,
        required_permission=perm,
        requires_approval=requires_approval,
        timeout_seconds=timeout,
        status=status,
    )


def can_execute_tool(
    meta: ToolPermissionMeta,
    principal_role: str,
    *,
    approved: bool = False,
) -> tuple[bool, str]:
    """Enforce role and approval gate before allowing a tool invocation."""
    if meta.status == "disabled":
        return False, f"Tool '{meta.name}' is disabled by security policy."
    if meta.required_permission == "operator" and principal_role != "operator":
        return False, f"Tool '{meta.name}' requires operator role (got '{principal_role}')."
    if meta.requires_approval and not approved:
        return (
            False,
            f"Tool '{meta.name}' ({meta.risk_class.value}) requires explicit user approval.",
        )
    return True, "allowed"


class MCPServerSummary(BaseModel):
    name: str
    transport: str = "unknown"
    command_or_url: str | None = None
    enabled: bool = True
    status: str = "configured"
    tool_count: int = 0


class MCPConfigSnapshot(BaseModel):
    config_path: str
    exists: bool
    servers: list[MCPServerSummary] = Field(default_factory=list)
    note: str | None = None


def default_mcp_config_path() -> Path:
    # apps/api/app/services/tool_policy.py -> repo root is parents[4]
    return Path(__file__).resolve().parents[4] / "config" / "openjarvis" / "mcp_servers.json"


def read_mcp_server_config(config_path: Path | None = None) -> MCPConfigSnapshot:
    """Read the central OpenJarvis MCP config file without connecting to any server."""
    path = config_path or default_mcp_config_path()
    if not path.is_file():
        return MCPConfigSnapshot(
            config_path=str(path),
            exists=False,
            servers=[],
            note="Copy config/openjarvis/mcp_servers.json.example to mcp_servers.json to configure MCP servers.",
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return MCPConfigSnapshot(
            config_path=str(path),
            exists=True,
            servers=[],
            note=f"Failed to parse MCP config: {exc}",
        )

    entries = raw.get("servers", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    servers: list[MCPServerSummary] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("id") or "unnamed")
        transport = str(entry.get("transport") or ("http" if entry.get("url") else "stdio"))
        target = entry.get("url") or entry.get("command")
        servers.append(
            MCPServerSummary(
                name=name,
                transport=transport,
                command_or_url=str(target) if target else None,
                enabled=bool(entry.get("enabled", True)),
            )
        )
    return MCPConfigSnapshot(config_path=str(path), exists=True, servers=servers)
