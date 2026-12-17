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
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        resp = await client.request(method, url, headers=_headers(), json=payload)
        if resp.status_code >= 400:
            return json.dumps(
                {
                    "ok": False,
                    "status_code": resp.status_code,
                    "error": resp.text[:500],
                },
                indent=2,
            )
        return json.dumps(resp.json(), indent=2)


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
    bounded = max(1, min(int(limit), 20))
    return await _call_devos(
        "POST",
        "/api/v1/jarvis/internal/memory/search",
        {"query": query[:500], "limit": bounded},
    )


@mcp.tool()
async def devos_memory_propose(title: str, content: str, category: str = "other") -> str:
    """Propose a new DevOS memory entry (always created as PENDING/unapproved for human review)."""
    return await _call_devos(
        "POST",
        "/api/v1/jarvis/internal/memory/propose",
        {
            "title": title[:200],
            "content": content[:4000],
            "category": category[:40],
        },
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
