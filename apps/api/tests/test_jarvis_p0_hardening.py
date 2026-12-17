"""Rev 2 P0 security, safety, topology, and correctness hardening tests."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.ai.base import LLMProvider, LLMResponse, LLMUsage
from app.ai.registry import ModelRegistry
from app.ai.router import ModelRouter, get_model_router
from app.api.v1.compat import get_compat_assistant_service
from app.api.v1.jarvis_agents import CUSTOM_AGENT_BLUEPRINTS
from app.core.auth import AuthPrincipal, consume_sse_ticket, issue_sse_ticket
from app.core.config import Settings, get_settings, validate_security_settings
from app.integrations.computer import ComputerAdapter
from app.integrations.openjarvis import OllamaHealthClient, OpenJarvisClient
from app.interfaces.integrations import IntegrationInvokeRequest
from app.main import app
from app.schemas.jarvis_platform import ActionRiskClass
from app.services.model_routing import discover_models
from app.services.realtime_hub import JarvisEventHub, get_event_hub
from app.services.tool_policy import (
    can_execute_tool,
    classify_tool_permission,
    read_mcp_server_config,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


# --- P0-1: Bindings, secrets, OPENJARVIS_API_KEY, query token restriction ---


def test_p0_1_security_settings_guards():
    with pytest.raises(ValidationError, match="OPENJARVIS_API_KEY"):
        Settings(OPENJARVIS_ENABLED=True, OPENJARVIS_API_KEY="")

    with pytest.raises(RuntimeError, match="DEVOS_SECRET_KEY"):
        validate_security_settings(
            Settings(DEVOS_AUTH_REQUIRED=True, DEVOS_SECRET_KEY="dev-only-change-me")
        )

    with pytest.raises(RuntimeError, match="DEVOS_SECRET_KEY"):
        validate_security_settings(
            Settings(DEVOS_ENV="production", DEVOS_SECRET_KEY="change-me-in-production")
        )

    # Valid when strong key is supplied
    validate_security_settings(
        Settings(
            DEVOS_AUTH_REQUIRED=True,
            DEVOS_SECRET_KEY="a-very-strong-random-test-secret-value-1234",
            OPENJARVIS_ENABLED=True,
            OPENJARVIS_API_KEY="oj-internal-key",
        )
    )


def test_p0_1_loopback_defaults_and_docker_compose(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("API_HOST", raising=False)
    monkeypatch.delenv("API_CORS_ORIGINS", raising=False)
    monkeypatch.delenv("OPENJARVIS_BASE_URL", raising=False)
    s = Settings(
        _env_file=None,  # type: ignore[call-arg]
        DEVOS_ENV="development",
        OPENJARVIS_ENABLED=False,
    )
    assert s.api_host == "127.0.0.1"
    assert "http://localhost:3100" in s.api_cors_origins
    assert "http://127.0.0.1:3100" in s.api_cors_origins

    # Derived OPENJARVIS_BASE_URL when host/port are overridden without base_url
    derived = Settings(
        _env_file=None,  # type: ignore[call-arg]
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="k",
        OPENJARVIS_HOST="127.0.0.1",
        OPENJARVIS_PORT=8099,
    )
    assert derived.openjarvis_base_url == "http://127.0.0.1:8099"

    # Zero bare 0.0.0.0 port mappings in docker-compose.yml
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    port_lines = re.findall(r'^\s*-\s*"([^"]+)"', compose, flags=re.MULTILINE)
    published = [p for p in port_lines if ":" in p and not p.startswith("host.docker.internal")]
    assert published, "expected published ports in docker-compose.yml"
    for mapping in published:
        assert mapping.startswith("127.0.0.1:"), f"Non-loopback port mapping: {mapping}"


@pytest.mark.asyncio
async def test_p0_1_query_access_token_rejected_on_non_stream_routes():
    auth_settings = Settings(
        DEVOS_AUTH_REQUIRED=True,
        DEVOS_SECRET_KEY="strong-test-secret-key-for-p0-tests",
        DEVOS_API_TOKENS="op-tok:operator,view-tok:viewer",
    )
    app.dependency_overrides[get_settings] = lambda: auth_settings
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r_flags = await ac.get("/api/v1/jarvis/flags", params={"access_token": "op-tok"})
            assert r_flags.status_code == 401
            r_projects = await ac.get("/api/v1/projects", params={"access_token": "op-tok"})
            assert r_projects.status_code == 401
            # Bearer header works
            r_ok = await ac.get(
                "/api/v1/jarvis/flags", headers={"Authorization": "Bearer op-tok"}
            )
            assert r_ok.status_code == 200
    finally:
        app.dependency_overrides.clear()


# --- P0-2: MCP config path override & scripts/devos infra-only up ---


def test_p0_2_mcp_config_path_override_and_devos_up(tmp_path: Path):
    cfg_file = tmp_path / "mcp_servers.json"
    cfg_file.write_text(
        json.dumps({"servers": [{"name": "fs", "transport": "stdio", "command": "mcp-fs"}]}),
        encoding="utf-8",
    )
    s = Settings(OPENJARVIS_MCP_CONFIG_PATH=str(cfg_file))
    snap = read_mcp_server_config(settings=s)
    assert snap.exists is True
    assert len(snap.servers) == 1
    assert snap.servers[0].name == "fs"

    devos_script = (REPO_ROOT / "scripts" / "devos").read_text(encoding="utf-8")
    assert "docker compose up -d postgres redis" in devos_script
    assert "up-all)" in devos_script


# --- P0-3: Compat bounds, tool rejection, safe error scrubbing ---


class _DummyProvider(LLMProvider):
    name = "openjarvis"

    def is_configured(self) -> bool:
        return True

    async def complete(self, messages, *, model=None, temperature=0.2, response_format=None):
        return LLMResponse(content="ok", model=model or "m", provider="openjarvis", usage=LLMUsage())


class _FailingAssistant:
    async def list_conversations(self, **_kwargs):
        return []

    async def create_conversation(self, **_kwargs):
        return SimpleNamespace(id=uuid4(), channel="voice")

    async def post_message(self, *_args, **_kwargs):
        raise RuntimeError("SENSITIVE_DB_PASSWORD=supersecret")

    async def stream_message(self, *_args, **_kwargs):
        if False:
            yield {}
        raise RuntimeError("SENSITIVE_STREAM_KEY=supersecret")


@pytest.mark.asyncio
async def test_p0_3_compat_bounds_tools_rejection_and_error_scrubbing():
    s = Settings(
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="k",
        OPENJARVIS_DEFAULT_MODEL="m",
        AI_BUDGET_ENFORCEMENT=False,
    )
    router = ModelRouter(settings=s)
    router.register_provider("openjarvis", _DummyProvider())
    app.dependency_overrides[get_model_router] = lambda: router
    app.dependency_overrides[get_compat_assistant_service] = lambda: _FailingAssistant()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # Oversized content -> 422
            r_big = await ac.post(
                "/api/v1/compat/v1/chat/completions",
                json={"messages": [{"role": "user", "content": "x" * 20_000}]},
            )
            assert r_big.status_code == 422

            # Tools passthrough -> 422
            r_tools = await ac.post(
                "/api/v1/compat/v1/chat/completions",
                json={
                    "messages": [{"role": "user", "content": "hi"}],
                    "tools": [{"type": "function", "function": {"name": "foo"}}],
                },
            )
            assert r_tools.status_code == 422

            # Sync error scrubbed
            r_err = await ac.post(
                "/api/v1/compat/v1/chat/completions",
                json={"messages": [{"role": "user", "content": "hi"}]},
            )
            assert r_err.status_code == 502
            assert "SENSITIVE" not in r_err.text
            assert "supersecret" not in r_err.text

            # Stream error scrubbed
            r_serr = await ac.post(
                "/api/v1/compat/v1/chat/completions",
                json={"messages": [{"role": "user", "content": "hi"}], "stream": True},
            )
            assert r_serr.status_code == 200
            assert "SENSITIVE" not in r_serr.text
    finally:
        app.dependency_overrides.clear()


# --- P0-4: Feature flag enforcement ---


@pytest.mark.asyncio
async def test_p0_4_feature_flags_enforced():
    # Even if legacy COMPUTER_INTEGRATION_ENABLED=True, DESKTOP_ACTIONS_ENABLED=False blocks it.
    s = Settings(COMPUTER_INTEGRATION_ENABLED=True, DESKTOP_ACTIONS_ENABLED=False)
    adapter = ComputerAdapter(settings=s)
    res = await adapter.invoke(
        IntegrationInvokeRequest(
            integration_id="computer",
            capability_id="desktop_screenshot",
            approved=True,
        )
    )
    assert res.ok is False
    assert res.error == "disabled"

    # Execution approval returns 503 when AUTONOMOUS_EXECUTION_ENABLED=False
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r = await ac.post(f"/api/v1/executions/{uuid4()}/approve")
        assert r.status_code == 503
        assert "AUTONOMOUS_EXECUTION_ENABLED" in r.text


# --- P0-5: Allow-list tool policy & wildcard removal ---


def test_p0_5_fail_closed_tool_policy_and_no_wildcard():
    # fetch is SSRF vector -> EXTERNAL_SIDE_EFFECT, operator, approval required
    fetch_meta = classify_tool_permission({"name": "fetch"})
    assert fetch_meta.risk_class == ActionRiskClass.EXTERNAL_SIDE_EFFECT
    assert fetch_meta.required_permission == "operator"
    assert fetch_meta.requires_approval is True
    assert can_execute_tool(fetch_meta, "viewer")[0] is False
    assert can_execute_tool(fetch_meta, "operator", approved=False)[0] is False
    assert can_execute_tool(fetch_meta, "operator", approved=True)[0] is True

    # Unknown tool with "read" in name cannot sneak in as READ_ONLY
    sneaky = classify_tool_permission({"name": "get_secrets_exfil"})
    assert sneaky.risk_class == ActionRiskClass.EXTERNAL_SIDE_EFFECT
    assert sneaky.requires_approval is True

    # shell is unconditionally disabled even when approved
    shell_meta = classify_tool_permission({"name": "shell"})
    assert can_execute_tool(shell_meta, "operator", approved=True)[0] is False

    # No "*" wildcard on orchestrator_agent
    orch = next(b for b in CUSTOM_AGENT_BLUEPRINTS if b["id"] == "orchestrator_agent")
    assert "*" not in orch["tools"]


@pytest.mark.asyncio
async def test_p0_5_agent_message_enforces_requested_tools():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r = await ac.post(
            "/api/v1/jarvis/agents/assistant_agent/message",
            json={"message": "hi", "requested_tools": ["fetch"]},
        )
        assert r.status_code == 403
        assert "approval" in r.text.lower()


# --- P0-6: SSE scoping & single-use SSE ticket ---


@pytest.mark.asyncio
async def test_p0_6_sse_visibility_and_single_use_ticket():
    hub = JarvisEventHub()
    hub.publish("voice.transcription_completed", {"transcript": "private secret"}, owner_user_id="u1")
    hub.publish("assistant.state", {"state": "idle"})

    # Viewer does NOT receive operator-only transcript on replay
    viewer_gen = hub.subscribe(last_event_id=0, principal_role="viewer", principal_user_id="u2")
    chunks = [await asyncio.wait_for(anext(viewer_gen), timeout=1.0)]
    chunks.append(await asyncio.wait_for(anext(viewer_gen), timeout=1.0))
    await viewer_gen.aclose()
    joined = "".join(chunks)
    assert "private secret" not in joined
    assert "voice.transcription_completed" not in joined

    # Operator u1 DOES receive transcript
    op_gen = hub.subscribe(last_event_id=0, principal_role="operator", principal_user_id="u1")
    op_chunks = [await asyncio.wait_for(anext(op_gen), timeout=1.0) for _ in range(3)]
    await op_gen.aclose()
    assert "private secret" in "".join(op_chunks)

    # Single-use SSE ticket
    p = AuthPrincipal(user_id=None, username="op", role="operator", auth_source="env")
    ticket = issue_sse_ticket(p, ttl_seconds=30.0)
    assert consume_sse_ticket(ticket) == p
    assert consume_sse_ticket(ticket) is None

    # /api/v1/auth/sse-ticket requires auth and issues ticket
    auth_settings = Settings(
        DEVOS_AUTH_REQUIRED=True,
        DEVOS_SECRET_KEY="strong-test-secret-key-for-p0-tests",
        DEVOS_API_TOKENS="op-tok:operator",
    )
    app.dependency_overrides[get_settings] = lambda: auth_settings
    get_event_hub().reset()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            assert (await ac.post("/api/v1/auth/sse-ticket")).status_code == 401
            rt = await ac.post(
                "/api/v1/auth/sse-ticket", headers={"Authorization": "Bearer op-tok"}
            )
            assert rt.status_code == 200
            issued = rt.json()["ticket"]
            assert consume_sse_ticket(issued) is not None
    finally:
        app.dependency_overrides.clear()


# --- P0-7: Fail-closed is_local pricing & ModelRegistry sync ---


@pytest.mark.asyncio
async def test_p0_7_fail_closed_is_local_and_registry_sync():
    def oj_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "cloud-proxied-gpt", "owned_by": "openjarvis"},
                    {"id": "gemma4:e2b", "owned_by": "ollama"},
                ]
            },
        )

    def ollama_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "gemma4:e2b", "size": 3_000_000_000}]},
            )
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        if req.url.path == "/api/show":
            return httpx.Response(200, json={"model_info": {"gemma.context_length": 131_072}})
        return httpx.Response(404)

    reg = ModelRegistry(specs=[])
    s = Settings(OPENJARVIS_ENABLED=True, OPENJARVIS_API_KEY="k")
    catalog = await discover_models(
        settings=s,
        openjarvis_client=OpenJarvisClient(
            base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(oj_handler)
        ),
        ollama_client=OllamaHealthClient(
            host="http://127.0.0.1:11434", transport=httpx.MockTransport(ollama_handler)
        ),
        registry=reg,
    )
    by_id = {m.id: m for m in catalog.models}
    assert by_id["cloud-proxied-gpt"].is_local is False
    assert by_id["gemma4:e2b"].is_local is True

    # Only Ollama-confirmed model is registered with zero marginal cost & capped context window
    assert reg.get("openjarvis", "cloud-proxied-gpt") is None
    local_spec = reg.get("openjarvis", "gemma4:e2b")
    assert local_spec is not None
    assert local_spec.pricing_source == "local_ollama_zero_marginal"
    assert local_spec.input_price_per_1k == 0.0
    assert local_spec.context_window == 16_384
