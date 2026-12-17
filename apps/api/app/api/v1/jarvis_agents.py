"""Agents, centralized MCP, traces, and real-time SSE stream endpoints."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.auth import AuthPrincipal, get_current_principal, require_operator
from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_jarvis_rate_limit
from app.integrations.hermes import HermesClient, HermesError
from app.integrations.openjarvis import OpenJarvisClient, OpenJarvisError
from app.schemas.jarvis_platform import (
    AssistantOrbState,
    OpenJarvisAgent,
    OpenJarvisTrace,
    ToolPermissionMeta,
)
from app.services.agent_runtime import resolve_active_runtime_name
from app.services.realtime_hub import get_event_hub
from app.services.tool_policy import (
    MCPConfigSnapshot,
    classify_tool_permission,
    enforce_requested_tools,
    read_hermes_mcp_config,
    read_mcp_server_config,
)

router = APIRouter(prefix="/jarvis", tags=["jarvis-agents-mcp"])

# Fallback blueprints used only when packages/devos-agents/src/devos_agents/manifest.json
# is absent (e.g. minimal container image without the workspace monorepo mounted).
_FALLBACK_AGENT_BLUEPRINTS: list[dict[str, Any]] = [
    {
        "id": "assistant_agent",
        "name": "Assistant Agent",
        "agent_type": "custom",
        "preferred_tier": "standard",
        "description": "Primary conversational interface for ordinary user requests.",
        "tools": ["devos_health", "devos_memory_search"],
    },
    {
        "id": "reasoning_agent",
        "name": "Reasoning Agent",
        "agent_type": "custom",
        "preferred_tier": "reasoning",
        "description": "Complex reasoning, multi-step problem solving, and planning.",
        "tools": [],
    },
    {
        "id": "research_agent",
        "name": "Research Agent",
        "agent_type": "custom",
        "preferred_tier": "standard",
        "description": "Information gathering, source analysis, and research summaries.",
        "tools": ["web_fetch", "web_search", "repo_search", "devos_memory_search"],
    },
    {
        "id": "coding_agent",
        "name": "Coding Agent",
        "agent_type": "custom",
        "preferred_tier": "reasoning",
        "description": "Code analysis, repository understanding, and minimal patch proposals.",
        "tools": ["fs_read", "repo_search", "git_diff", "pytest"],
    },
    {
        "id": "system_agent",
        "name": "System Agent",
        "agent_type": "custom",
        "preferred_tier": "fast",
        "description": "System diagnostics, resource monitoring, and application health.",
        "tools": ["devos_health", "devos_telemetry", "devos_models"],
    },
    {
        "id": "memory_agent",
        "name": "Memory Agent",
        "agent_type": "custom",
        "preferred_tier": "fast",
        "description": "Memory retrieval, context enrichment, and gated memory proposals.",
        "tools": ["devos_memory_search", "devos_memory_propose"],
    },
    {
        "id": "orchestrator_agent",
        "name": "Orchestrator Agent",
        "agent_type": "custom",
        "preferred_tier": "reasoning",
        "description": "Delegates complex tasks to specialist agents and tracks execution.",
        "tools": ["devos_health", "devos_memory_search"],
    },
]


def _load_agent_blueprints() -> list[dict[str, Any]]:
    manifest_path = (
        Path(__file__).resolve().parents[4]
        / "packages"
        / "devos-agents"
        / "src"
        / "devos_agents"
        / "manifest.json"
    )
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                return [entry for entry in loaded if isinstance(entry, dict)]
        except (OSError, json.JSONDecodeError):
            pass
    return list(_FALLBACK_AGENT_BLUEPRINTS)


CUSTOM_AGENT_BLUEPRINTS: list[dict[str, Any]] = _load_agent_blueprints()


class AgentsCatalogResponse(BaseModel):
    openjarvis_status: str  # ok | offline | disabled
    agents: list[OpenJarvisAgent] = Field(default_factory=list)
    detail: str | None = None


class AgentMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=16_000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    requested_tools: list[str] = Field(default_factory=list)
    approved_tools: list[str] = Field(default_factory=list)


class MCPControlResponse(BaseModel):
    openjarvis_status: str  # ok | offline | disabled
    active_runtime: str | None = None
    hermes_status: str | None = None  # ok | offline | disabled
    config: MCPConfigSnapshot
    tools: list[ToolPermissionMeta] = Field(default_factory=list)
    detail: str | None = None


class TracesListResponse(BaseModel):
    openjarvis_status: str  # ok | offline | disabled
    traces: list[OpenJarvisTrace] = Field(default_factory=list)
    detail: str | None = None


def get_openjarvis_client(settings: Settings = Depends(get_settings)) -> OpenJarvisClient:
    return OpenJarvisClient.from_settings(settings)


@router.get("/agents", response_model=AgentsCatalogResponse)
async def list_jarvis_agents(
    _principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    client: OpenJarvisClient = Depends(get_openjarvis_client),
) -> AgentsCatalogResponse:
    by_id: dict[str, OpenJarvisAgent] = {
        bp["id"]: OpenJarvisAgent(
            id=bp["id"],
            name=bp["name"],
            status="registered_blueprint",
            agent_type=bp["agent_type"],
            description=bp["description"],
            tools=list(bp["tools"]),
            metadata={"preferred_tier": bp["preferred_tier"], "live": False},
        )
        for bp in CUSTOM_AGENT_BLUEPRINTS
    }

    if not settings.openjarvis_enabled:
        return AgentsCatalogResponse(
            openjarvis_status="disabled",
            agents=list(by_id.values()),
            detail="OpenJarvis is disabled. Showing DevOS custom agent blueprints only.",
        )

    try:
        live_agents = await client.list_agents(timeout=5.0)
        for ag in live_agents:
            if ag.id in by_id:
                existing = by_id[ag.id]
                by_id[ag.id] = existing.model_copy(
                    update={
                        "status": ag.status,
                        "model": ag.model or existing.model,
                        "tools": ag.tools or existing.tools,
                        "metadata": {**existing.metadata, **ag.metadata, "live": True},
                    }
                )
            else:
                by_id[ag.id] = ag.model_copy(
                    update={"metadata": {**ag.metadata, "live": True}}
                )
        return AgentsCatalogResponse(openjarvis_status="ok", agents=list(by_id.values()))
    except OpenJarvisError as exc:
        return AgentsCatalogResponse(
            openjarvis_status="offline",
            agents=list(by_id.values()),
            detail=str(exc),
        )


@router.post("/agents/{agent_id}/message")
async def message_jarvis_agent(
    agent_id: str,
    payload: AgentMessageRequest,
    principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
    client: OpenJarvisClient = Depends(get_openjarvis_client),
    _rate: None = Depends(enforce_jarvis_rate_limit),
) -> dict[str, Any]:
    if payload.requested_tools:
        allowed, reason = enforce_requested_tools(
            payload.requested_tools,
            principal.role,
            approved_tools=set(payload.approved_tools),
        )
        if not allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)
    if not settings.openjarvis_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OpenJarvis is disabled. Set OPENJARVIS_ENABLED=true to execute agents.",
        )
    hub = get_event_hub()
    session_key = str(payload.metadata.get("session_id") or f"agent:{agent_id}:{uuid.uuid4().hex[:8]}")
    cancel_ev = hub.register_cancel_token(session_key)
    hub.set_orb_state(AssistantOrbState.REASONING, detail=f"Running {agent_id}")
    hub.publish("agent.started", {"agent_id": agent_id, "session_id": session_key})
    send_task = asyncio.create_task(
        client.send_agent_message(
            agent_id,
            message=payload.message,
            metadata=payload.metadata,
        )
    )
    cancel_task = asyncio.create_task(cancel_ev.wait())
    try:
        done, pending = await asyncio.wait(
            {send_task, cancel_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for p in pending:
            p.cancel()
        if cancel_task in done and not send_task.done():
            try:
                await send_task
            except asyncio.CancelledError:
                pass
            hub.publish("agent.cancelled", {"agent_id": agent_id, "session_id": session_key})
            hub.set_orb_state(AssistantOrbState.INTERRUPTED)
            raise HTTPException(
                status_code=499,
                detail="Agent invocation interrupted.",
            )
        result = send_task.result()
        hub.publish("agent.completed", {"agent_id": agent_id, "status": "ok"})
        hub.set_orb_state(AssistantOrbState.IDLE)
        return result
    except OpenJarvisError as exc:
        hub.publish("agent.error", {"agent_id": agent_id, "error": str(exc)})
        hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc))
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Agent invocation failed: {exc}",
        ) from exc
    finally:
        if not send_task.done():
            send_task.cancel()
        if not cancel_task.done():
            cancel_task.cancel()
        hub.clear_cancel_token(session_key)


@router.get("/mcp", response_model=MCPControlResponse)
async def get_mcp_control(
    _principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    client: OpenJarvisClient = Depends(get_openjarvis_client),
) -> MCPControlResponse:
    active = resolve_active_runtime_name(settings)
    if active == "hermes":
        hermes_status = "offline"
        detail: str | None = None
        try:
            await HermesClient.from_settings(settings).health()
            hermes_status = "ok"
        except HermesError as exc:
            detail = str(exc)
        cfg_snapshot, raw_tools = read_hermes_mcp_config(
            status="connected" if hermes_status == "ok" else "offline"
        )
        tools = [classify_tool_permission(t) for t in raw_tools]
        return MCPControlResponse(
            openjarvis_status="disabled" if not settings.openjarvis_enabled else "ok",
            active_runtime="hermes",
            hermes_status=hermes_status,
            config=cfg_snapshot,
            tools=tools,
            detail=detail,
        )

    cfg_snapshot = read_mcp_server_config(settings=settings)
    if not settings.openjarvis_enabled:
        return MCPControlResponse(
            openjarvis_status="disabled",
            active_runtime=active,
            hermes_status="disabled",
            config=cfg_snapshot,
            tools=[],
            detail="No active MCP owner runtime is enabled.",
        )
    try:
        raw_tools = await client.list_tools(timeout=5.0)
        tools = [classify_tool_permission(t) for t in raw_tools]
        return MCPControlResponse(
            openjarvis_status="ok",
            active_runtime=active,
            hermes_status="disabled",
            config=cfg_snapshot,
            tools=tools,
        )
    except OpenJarvisError as exc:
        return MCPControlResponse(
            openjarvis_status="offline",
            active_runtime=active,
            hermes_status="disabled",
            config=cfg_snapshot,
            tools=[],
            detail=str(exc),
        )


@router.get("/traces", response_model=TracesListResponse)
async def list_jarvis_traces(
    limit: int = Query(default=20, ge=1, le=200),
    _principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    client: OpenJarvisClient = Depends(get_openjarvis_client),
) -> TracesListResponse:
    if not settings.openjarvis_enabled:
        return TracesListResponse(
            openjarvis_status="disabled",
            traces=[],
            detail="OpenJarvis is disabled.",
        )
    try:
        traces = await client.list_traces(limit=limit, timeout=5.0)
        return TracesListResponse(openjarvis_status="ok", traces=traces)
    except OpenJarvisError as exc:
        return TracesListResponse(openjarvis_status="offline", traces=[], detail=str(exc))


@router.get("/traces/{trace_id}")
async def get_jarvis_trace(
    trace_id: str,
    _principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    client: OpenJarvisClient = Depends(get_openjarvis_client),
) -> dict[str, Any]:
    if not settings.openjarvis_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OpenJarvis is disabled.",
        )
    try:
        return await client.get_trace(trace_id, timeout=5.0)
    except OpenJarvisError as exc:
        raise HTTPException(
            status_code=exc.status_code or status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get("/stream")
async def stream_jarvis_events(
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after: int | None = Query(default=None, ge=0),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> StreamingResponse:
    since: int | None = after
    if since is None and last_event_id:
        try:
            since = int(last_event_id)
        except ValueError:
            since = None

    hub = get_event_hub()
    principal_uid = str(principal.user_id) if principal.user_id is not None else None

    async def generator() -> AsyncIterator[str]:
        async for chunk in hub.subscribe(
            last_event_id=since,
            heartbeat_seconds=15.0,
            principal_role=principal.role,
            principal_user_id=principal_uid,
        ):
            if await request.is_disconnected():
                return
            yield chunk

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
