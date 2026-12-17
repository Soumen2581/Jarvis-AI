"""MCP & OpenJarvis tool permission overlay (DevOS control plane).

OpenJarvis owns all MCP server connections and lifecycle. DevOS does NOT open
duplicate MCP connections; it layers an explicit allow-list policy (mapped to
``ToolRisk`` and ``ActionRiskClass``), permission checks, and approval gates
onto discovered tools.

Security invariant (D16 / P0-5):
- Never downgrade an unknown tool to READ_ONLY via name-regex matching.
- Network-fetching tools (``fetch``, ``web_fetch``, etc.) are classified as
  EXTERNAL_SIDE_EFFECT (operator + approval) to mitigate SSRF.
- Unknown tools fail closed to EXTERNAL_SIDE_EFFECT + explicit approval
  (escalated to DESTRUCTIVE if the name contains destructive keywords).
- Unrestricted shell tools (``shell``, ``bash``, ``sh``, ``exec``) are disabled.
"""

from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.schemas.jarvis_platform import ActionRiskClass, ToolPermissionMeta
from app.tools.registry import ToolRisk

# Explicit allow-list manifest: tool_name -> (ActionRiskClass, ToolRisk, permission, requires_approval, timeout)
_PolicyTuple = tuple[ActionRiskClass, ToolRisk, str, bool, int]

_DISABLED_TOOLS = frozenset({"shell", "bash", "sh", "exec"})

_EXPLICIT_TOOL_POLICY: dict[str, _PolicyTuple] = {
    # Verified read-only local/internal tools
    "fs_read": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 20),
    "repo_search": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 20),
    "repo_index": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 30),
    "memory_read": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 20),
    "git_diff": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 20),
    "git_status": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 20),
    "git_log": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 20),
    "devos_health": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 15),
    "devos_telemetry": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 15),
    "devos_models": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 15),
    "devos_memory_search": (ActionRiskClass.READ_ONLY, ToolRisk.LOW, "viewer", False, 20),
    # Network / outbound tools — SSRF vector; operator + approval required
    "fetch": (ActionRiskClass.EXTERNAL_SIDE_EFFECT, ToolRisk.HIGH, "operator", True, 30),
    "web_fetch": (ActionRiskClass.EXTERNAL_SIDE_EFFECT, ToolRisk.HIGH, "operator", True, 30),
    "web_search": (ActionRiskClass.EXTERNAL_SIDE_EFFECT, ToolRisk.HIGH, "operator", True, 30),
    "http_get": (ActionRiskClass.EXTERNAL_SIDE_EFFECT, ToolRisk.HIGH, "operator", True, 30),
    "http_request": (ActionRiskClass.EXTERNAL_SIDE_EFFECT, ToolRisk.HIGH, "operator", True, 30),
    "browser_fetch": (ActionRiskClass.EXTERNAL_SIDE_EFFECT, ToolRisk.HIGH, "operator", True, 30),
    # Reversible local modifications
    "fs_write": (ActionRiskClass.REVERSIBLE, ToolRisk.HIGH, "operator", True, 60),
    "memory_write": (ActionRiskClass.REVERSIBLE, ToolRisk.MEDIUM, "operator", True, 30),
    "devos_memory_propose": (ActionRiskClass.REVERSIBLE, ToolRisk.MEDIUM, "operator", True, 30),
    "git_commit": (ActionRiskClass.REVERSIBLE, ToolRisk.MEDIUM, "operator", True, 30),
    "pytest": (ActionRiskClass.REVERSIBLE, ToolRisk.MEDIUM, "operator", True, 120),
    # Destructive operations
    "fs_delete": (ActionRiskClass.DESTRUCTIVE, ToolRisk.CRITICAL, "operator", True, 30),
    "shell": (ActionRiskClass.DESTRUCTIVE, ToolRisk.CRITICAL, "operator", True, 30),
    "bash": (ActionRiskClass.DESTRUCTIVE, ToolRisk.CRITICAL, "operator", True, 30),
    "sh": (ActionRiskClass.DESTRUCTIVE, ToolRisk.CRITICAL, "operator", True, 30),
    "exec": (ActionRiskClass.DESTRUCTIVE, ToolRisk.CRITICAL, "operator", True, 30),
}

# Used ONLY to escalate unknown tools from EXTERNAL_SIDE_EFFECT -> DESTRUCTIVE (never downgrade).
_DESTRUCTIVE_ESCALATION_KEYWORDS = frozenset(
    {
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
    }
)


def classify_tool_permission(tool: dict[str, Any]) -> ToolPermissionMeta:
    """Derive fail-closed risk & approval metadata for a discovered tool."""
    name = str(tool.get("name") or tool.get("id") or "unknown").strip()
    description = str(tool.get("description") or "").strip()
    server = tool.get("server") or tool.get("mcp_server")
    schema = tool.get("input_schema") or tool.get("inputSchema") or tool.get("parameters") or {}
    low = name.lower()

    status = str(tool.get("status") or "available")
    if low in _DISABLED_TOOLS:
        status = "disabled"

    explicit = _EXPLICIT_TOOL_POLICY.get(low)
    if explicit is not None:
        risk, _tool_risk, perm, requires_approval, timeout = explicit
    else:
        tokens = {tok for tok in re.split(r"[\W_]+", low) if tok}
        if (tokens & _DESTRUCTIVE_ESCALATION_KEYWORDS) or "force_push" in low:
            risk = ActionRiskClass.DESTRUCTIVE
            perm = "operator"
            requires_approval = True
            timeout = 30
        else:
            # Unknown tools always fail closed to external side effect + explicit approval.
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


def enforce_requested_tools(
    tool_names: list[str],
    principal_role: str,
    *,
    approved_tools: set[str] | None = None,
) -> tuple[bool, str]:
    """Validate every requested tool against the policy allow-list before execution."""
    approved = {t.strip().lower() for t in (approved_tools or set()) if t.strip()}
    for raw_name in tool_names:
        name = raw_name.strip()
        if not name:
            continue
        meta = classify_tool_permission({"name": name})
        allowed, reason = can_execute_tool(
            meta,
            principal_role,
            approved=(name.lower() in approved),
        )
        if not allowed:
            return False, reason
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


def default_mcp_config_path(settings: Settings | None = None) -> Path:
    """Resolve central MCP config path (supports OPENJARVIS_MCP_CONFIG_PATH for Docker)."""
    cfg = settings or get_settings()
    override = (cfg.openjarvis_mcp_config_path or "").strip() or os.environ.get(
        "OPENJARVIS_MCP_CONFIG_PATH", ""
    ).strip()
    if override:
        return Path(override)
    # apps/api/app/services/tool_policy.py -> repo root is parents[4]
    return Path(__file__).resolve().parents[4] / "config" / "openjarvis" / "mcp_servers.json"


def read_mcp_server_config(
    config_path: Path | None = None,
    *,
    settings: Settings | None = None,
) -> MCPConfigSnapshot:
    """Read the central OpenJarvis MCP config file without connecting to any server."""
    path = config_path or default_mcp_config_path(settings)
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

    entries = (
        raw.get("servers", [])
        if isinstance(raw, dict)
        else (raw if isinstance(raw, list) else [])
    )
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


def discover_devos_mcp_tools(repo_root: Path | None = None) -> list[dict[str, Any]]:
    """Inspect ``@mcp.tool()`` declarations in ``packages/devos-mcp/server.py`` via AST.

    Returns real tool names and first-line docstrings without spawning the stdio server.
    """
    root = repo_root or Path(__file__).resolve().parents[4]
    server_file = root / "packages" / "devos-mcp" / "server.py"
    if not server_file.is_file():
        return []
    try:
        tree = ast.parse(server_file.read_text(encoding="utf-8"), filename=str(server_file))
    except (OSError, SyntaxError):
        return []

    tools: list[dict[str, Any]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_mcp_tool = False
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            if (
                isinstance(target, ast.Attribute)
                and target.attr == "tool"
                and isinstance(target.value, ast.Name)
                and target.value.id == "mcp"
            ):
                is_mcp_tool = True
                break
        if not is_mcp_tool:
            continue
        doc = (ast.get_docstring(node) or "").strip().splitlines()
        tools.append(
            {
                "name": node.name,
                "description": doc[0].strip() if doc else "",
                "server": "devos",
            }
        )
    return tools


def read_hermes_mcp_config(
    config_path: Path | None = None,
    *,
    repo_root: Path | None = None,
    status: str = "configured",
) -> tuple[MCPConfigSnapshot, list[dict[str, Any]]]:
    """Read Hermes ``mcp_servers`` block without exposing any env/secret values."""
    root = repo_root or Path(__file__).resolve().parents[4]
    path = config_path or (root / ".envs" / "hermes-home" / "config.yaml")
    if not path.is_file():
        return (
            MCPConfigSnapshot(
                config_path=str(path),
                exists=False,
                servers=[],
                note="Hermes config.yaml not found. Run ./scripts/hermes install or check .envs/hermes-home/config.yaml.",
            ),
            [],
        )
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        return (
            MCPConfigSnapshot(
                config_path=str(path),
                exists=True,
                servers=[],
                note=f"Failed to parse Hermes config.yaml: {exc}",
            ),
            [],
        )

    mcp_map = raw.get("mcp_servers") if isinstance(raw, dict) else None
    if not isinstance(mcp_map, dict):
        return (
            MCPConfigSnapshot(
                config_path=str(path),
                exists=True,
                servers=[],
                note="No mcp_servers entries configured in Hermes config.yaml.",
            ),
            [],
        )

    devos_tools = discover_devos_mcp_tools(root)
    servers: list[MCPServerSummary] = []
    discovered_tools: list[dict[str, Any]] = []
    for name, entry in mcp_map.items():
        if not isinstance(entry, dict):
            continue
        enabled = bool(entry.get("enabled", True))
        transport = "http" if entry.get("url") else "stdio"
        args = entry.get("args")
        target = entry.get("url")
        if not target:
            cmd = entry.get("command")
            if cmd and isinstance(args, list) and args:
                target = f"{cmd} {args[0]}"
            elif cmd:
                target = str(cmd)
        tool_count = 0
        if str(name) == "devos" and enabled:
            tool_count = len(devos_tools)
            discovered_tools.extend(devos_tools)
        servers.append(
            MCPServerSummary(
                name=str(name),
                transport=transport,
                command_or_url=str(target) if target else None,
                enabled=enabled,
                status=status if enabled else "disabled",
                tool_count=tool_count,
            )
        )
    return (
        MCPConfigSnapshot(
            config_path=str(path),
            exists=True,
            servers=servers,
            note="Hermes owns all MCP connections; DevOS enforces internal tool tokens and approval policy.",
        ),
        discovered_tools,
    )
