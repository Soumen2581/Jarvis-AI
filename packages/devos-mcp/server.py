"""DevOS MCP stdio server for Hermes Agent.

Runs inside `.envs/hermes` (uses `mcp==2.3.0` and `httpx` already installed there).
Proxies ONLY approved, read-only and proposal-only DevOS internal endpoints over
loopback HTTP using `X-DevOS-Internal-Token` — never touches PostgreSQL directly
and never exposes user credentials or secrets.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

DEVOS_API_URL = os.getenv("DEVOS_API_URL", "http://127.0.0.1:8100").rstrip("/")
DEVOS_INTERNAL_TOKEN = os.getenv("DEVOS_INTERNAL_TOOL_TOKEN", "").strip()
HTTP_TIMEOUT = float(os.getenv("DEVOS_MCP_TIMEOUT_SECONDS", "20"))

mcp = MCPServer("devos-control-plane")


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if DEVOS_INTERNAL_TOKEN:
        headers["X-DevOS-Internal-Token"] = DEVOS_INTERNAL_TOKEN
    return headers


async def _call_devos(method: str, path: str, payload: dict[str, Any] | None = None) -> str:
    url = f"{DEVOS_API_URL}{path}"
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            resp = await client.request(method, url, headers=_headers(), json=payload)
    except httpx.TimeoutException:
        return json.dumps(
            {
                "ok": False,
                "error": "timeout",
                "detail": f"DevOS API timed out after {HTTP_TIMEOUT}s calling {path}",
            },
            indent=2,
        )
    except httpx.HTTPError as exc:
        return json.dumps(
            {
                "ok": False,
                "error": "upstream_unreachable",
                "detail": f"DevOS API request failed ({exc.__class__.__name__})",
            },
            indent=2,
        )

    if resp.status_code >= 400:
        return json.dumps(
            {
                "ok": False,
                "status_code": resp.status_code,
                "error": resp.text[:500],
            },
            indent=2,
        )
    try:
        return json.dumps(resp.json(), indent=2)
    except ValueError:
        return json.dumps(
            {
                "ok": False,
                "status_code": resp.status_code,
                "error": "invalid_json",
                "body": resp.text[:500],
            },
            indent=2,
        )


@mcp.tool()
async def devos_health() -> str:
    """Inspect live DevOS runtime health (API, Postgres, Redis, Ollama, agent runtime, voice)."""
    return await _call_devos("GET", "/api/v1/jarvis/internal/health")


@mcp.tool()
async def devos_telemetry() -> str:
    """Inspect host CPU, unified memory, disk space, and platform telemetry from DevOS."""
    return await _call_devos("GET", "/api/v1/jarvis/internal/telemetry")


@mcp.tool()
async def devos_models() -> str:
    """List discovered local Ollama/provider models, active model, and routing tier resolution."""
    return await _call_devos("GET", "/api/v1/jarvis/internal/models")


@mcp.tool()
async def devos_memory_search(query: str, limit: int = 5) -> str:
    """Search strictly APPROVED DevOS memory entries matching a query."""
    cleaned = query.strip()
    if not cleaned:
        return json.dumps({"ok": False, "error": "validation_error", "detail": "query must not be empty"})
    bounded = max(1, min(int(limit), 20))
    return await _call_devos(
        "POST",
        "/api/v1/jarvis/internal/memory/search",
        {"query": cleaned[:500], "limit": bounded},
    )


@mcp.tool()
async def devos_memory_propose(
    title: str,
    content: str,
    category: str = "other",
    project_id: str | None = None,
    scope: str = "project",
) -> str:
    """Propose a new DevOS memory entry (always created as PENDING/candidate for human review).

    Requires project_id for project-scoped memory. Global-scoped proposals are denied
    unless explicitly approved by the user in DevOS.
    Valid categories include: personal_preference, development_preference,
    project_architecture, project_decision, project_history, technical_knowledge,
    workflow, outstanding_task, known_issue, architecture, convention, instruction, other.
    """
    clean_title = title.strip()
    clean_content = content.strip()
    if not clean_title or not clean_content:
        return json.dumps(
            {
                "ok": False,
                "error": "validation_error",
                "detail": "title and content must not be empty",
            }
        )
    body: dict[str, Any] = {
        "title": clean_title[:200],
        "content": clean_content[:4000],
        "category": category.strip()[:40],
        "scope": scope.strip()[:20],
        "source": "hermes:mcp",
    }
    if project_id and project_id.strip():
        body["project_id"] = project_id.strip()[:64]
    return await _call_devos("POST", "/api/v1/jarvis/internal/memory/propose", body)


@mcp.tool()
async def devos_project_status(project_id: str | None = None) -> str:
    """Inspect read-only project status: live git branch/changes/commits, tasks, executions, and memory."""
    suffix = f"?project_id={project_id.strip()[:64]}" if project_id and project_id.strip() else ""
    return await _call_devos("GET", f"/api/v1/jarvis/internal/project/status{suffix}")


@mcp.tool()
async def devos_docker_status() -> str:
    """Inspect read-only Docker container list, state, and restart counts."""
    return await _call_devos("GET", "/api/v1/jarvis/internal/docker/status")


@mcp.tool()
async def devos_telemetry_history(window: str = "1h", limit: int = 60) -> str:
    """Inspect historical CPU, memory, disk, and API latency telemetry samples (1h|6h|24h|7d)."""
    win = window.strip() if window.strip() in {"1h", "6h", "24h", "7d"} else "1h"
    bounded = max(1, min(int(limit), 360))
    return await _call_devos("GET", f"/api/v1/jarvis/internal/telemetry/history?window={win}&limit={bounded}")


@mcp.tool()
async def devos_logs_tail(service: str = "api", lines: int = 40) -> str:
    """Read a bounded, secret-redacted tail of DevOS logs (service: api|web|hermes)."""
    svc = service.strip().lower()
    bounded = max(1, min(int(lines), 120))
    return await _call_devos("GET", f"/api/v1/jarvis/internal/logs/tail?service={svc}&lines={bounded}")


if __name__ == "__main__":
    mcp.run(transport="stdio")
