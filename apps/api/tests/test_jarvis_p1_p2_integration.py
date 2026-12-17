"""Rev 2 P1 & P2 backend integration boundary tests.

Covers:
- P1-1: End-to-end cancellation (ModelRouter, jarvis_agents, voice_bridge exception reset)
- P1-2: TTL-cached model discovery, force_refresh, tier aliases in complete(), param forwarding
- P1-3: Single-model residency config & streaming usage accounting (stream_options.include_usage)
- P1-4: Parallel health probes & pooled httpx.AsyncClient reuse
- P1-5: Voice dispatch=False telemetry-only mode & client_request_id deduplication
- P1-6: Sliding-window rate limiting (429)
- P2-1/P2-2: Shared devos-agents manifest, Python <3.14 constraint, config.toml reconciliation
- P2-3: Scoped /api/v1/jarvis/internal tool adapter auth & RBAC
- P2-4: OpenJarvis WS /v1/agents/events subprotocol encoding & event-to-SSE mapping
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.ai.openjarvis_provider import OpenJarvisProvider
from app.ai.router import ModelRouter
from app.api.v1.jarvis_agents import CUSTOM_AGENT_BLUEPRINTS, get_openjarvis_client
from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter, reset_rate_limiter
from app.integrations.openjarvis import (
    OllamaHealthClient,
    OpenJarvisClient,
    close_shared_http_clients,
)
from app.main import app
from app.schemas.jarvis_platform import (
    AssistantOrbState,
    RoutingTier,
    VoiceEvent,
    VoiceEventType,
)
from app.services.model_routing import clear_model_catalog_cache, discover_models
from app.services.openjarvis_ws_relay import (
    build_ws_subprotocols,
    build_ws_url,
    dispatch_openjarvis_frame,
    map_openjarvis_event,
)
from app.services.realtime_hub import JarvisEventHub, get_event_hub
from app.services.system_health import collect_runtime_health
from app.services.voice_bridge import handle_voice_event, reset_voice_dedup_cache

REPO_ROOT = Path(__file__).resolve().parents[3]


class _RecordingProvider(LLMProvider):
    name = "openjarvis"

    def __init__(self) -> None:
        self.last_complete_kwargs: dict = {}
        self.last_stream_kwargs: dict = {}
        self.last_stream_usage: LLMUsage | None = None

    def is_configured(self) -> bool:
        return True

    async def complete(
        self,
        messages,
        *,
        model=None,
        temperature=0.2,
        max_output_tokens=None,
        response_format=None,
    ):
        self.last_complete_kwargs = {
            "model": model,
            "temperature": temperature,
            "max_output_tokens": max_output_tokens,
        }
        return LLMResponse(
            content="ok",
            model=model or "m",
            provider=self.name,
            usage=LLMUsage(tokens_in=5, tokens_out=3),
        )

    async def complete_stream(
        self,
        messages,
        *,
        model=None,
        temperature=0.2,
        max_output_tokens=None,
    ) -> AsyncIterator[str]:
        self.last_stream_kwargs = {
            "model": model,
            "temperature": temperature,
            "max_output_tokens": max_output_tokens,
        }
        yield "part1 "
        await asyncio.sleep(0.05)
        yield "part2"
        self.last_stream_usage = LLMUsage(tokens_in=11, tokens_out=7)


# --- P1-1: Cancellation & orb state recovery ---


@pytest.mark.asyncio
async def test_p1_1_router_complete_stream_respects_cancel_event():
    s = Settings(
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="k",
        OPENJARVIS_DEFAULT_MODEL="m",
        AI_BUDGET_ENFORCEMENT=False,
    )
    router = ModelRouter(settings=s)
    provider = _RecordingProvider()
    router.register_provider("openjarvis", provider)

    cancel_ev = asyncio.Event()
    got: list[str] = []
    with pytest.raises(asyncio.CancelledError):
        async for delta in router.complete_stream(
            [LLMMessage(role="user", content="hi")],
            provider="openjarvis",
            model="m",
            temperature=0.7,
            max_output_tokens=256,
            cancel_event=cancel_ev,
            enforce_budget=False,
        ):
            got.append(delta)
            cancel_ev.set()

    assert got == ["part1 "]
    assert provider.last_stream_kwargs["temperature"] == 0.7
    assert provider.last_stream_kwargs["max_output_tokens"] == 256


@pytest.mark.asyncio
async def test_p1_1_agent_message_cancellation_via_interrupt():
    get_event_hub().reset()
    reset_rate_limiter()
    started = asyncio.Event()

    async def slow_handler(_req: httpx.Request) -> httpx.Response:
        started.set()
        await asyncio.sleep(10.0)
        return httpx.Response(200, json={"reply": "late"})

    enabled = Settings(
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="k",
        OPENJARVIS_BASE_URL="http://127.0.0.1:8000",
    )
    client = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        api_key="k",
        transport=httpx.MockTransport(slow_handler),
    )
    app.dependency_overrides[get_settings] = lambda: enabled
    app.dependency_overrides[get_openjarvis_client] = lambda: client
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            msg_task = asyncio.create_task(
                ac.post(
                    "/api/v1/jarvis/agents/assistant_agent/message",
                    json={"message": "slow", "metadata": {"session_id": "sess-cancel-1"}},
                )
            )
            await asyncio.wait_for(started.wait(), timeout=1.0)
            r_int = await ac.post("/api/v1/voice/interrupt", json={"session_id": "sess-cancel-1"})
            assert r_int.status_code == 200
            assert r_int.json()["cancelled_count"] >= 1

            r_msg = await asyncio.wait_for(msg_task, timeout=2.0)
            assert r_msg.status_code == 499
    finally:
        app.dependency_overrides.clear()
        get_event_hub().reset()


@pytest.mark.asyncio
async def test_p1_1_voice_bridge_resets_orb_on_dispatch_exception():
    hub = JarvisEventHub()
    reset_voice_dedup_cache()

    async def failing_dispatch(_ev: VoiceEvent) -> dict:
        raise RuntimeError("assistant boom")

    ev = VoiceEvent(event=VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED, transcript="hello")
    with pytest.raises(RuntimeError, match="assistant boom"):
        await handle_voice_event(ev, hub=hub, dispatch_transcript=failing_dispatch)
    assert hub.orb_state == AssistantOrbState.ERROR


# --- P1-2: TTL-cached discovery & tier aliases ---


@pytest.mark.asyncio
async def test_p1_2_discover_models_ttl_cache_and_force_refresh():
    clear_model_catalog_cache()
    calls = {"tags": 0}

    def ollama_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            calls["tags"] += 1
            return httpx.Response(200, json={"models": [{"name": "gemma4:e2b"}]})
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(200, json={})

    oc = OllamaHealthClient(
        host="http://127.0.0.1:11434", transport=httpx.MockTransport(ollama_handler)
    )
    s = Settings(OPENJARVIS_ENABLED=False)
    await discover_models(settings=s, ollama_client=oc, use_cache=True, cache_ttl_seconds=60.0)
    await discover_models(settings=s, ollama_client=oc, use_cache=True, cache_ttl_seconds=60.0)
    assert calls["tags"] == 1

    await discover_models(
        settings=s, ollama_client=oc, use_cache=True, cache_ttl_seconds=60.0, force_refresh=True
    )
    assert calls["tags"] == 2
    clear_model_catalog_cache()


@pytest.mark.asyncio
async def test_p1_2_router_complete_tier_aliases_and_param_forwarding():
    s = Settings(
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="k",
        OPENJARVIS_DEFAULT_MODEL="m",
        AI_BUDGET_ENFORCEMENT=False,
    )
    router = ModelRouter(settings=s)
    provider = _RecordingProvider()
    router.register_provider("openjarvis", provider)

    resp = await router.complete(
        [LLMMessage(role="user", content="hi")],
        provider="openjarvis",
        model="m",
        tier=RoutingTier.FAST.value,
        temperature=0.55,
        max_output_tokens=128,
        enforce_budget=False,
    )
    assert resp.raw is not None
    assert resp.raw["routing"]["tier"] == "economy"
    assert provider.last_complete_kwargs == {
        "model": "m",
        "temperature": 0.55,
        "max_output_tokens": 128,
    }


# --- P1-3: Single-model residency config & streaming usage ---


@pytest.mark.asyncio
async def test_p1_3_stream_options_include_usage_and_residency_defaults(monkeypatch):
    monkeypatch.delenv("OLLAMA_MAX_LOADED_MODELS", raising=False)
    monkeypatch.delenv("OLLAMA_NUM_PARALLEL", raising=False)
    s = Settings(
        _env_file=None,  # type: ignore[call-arg]
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="k",
        OPENJARVIS_DEFAULT_MODEL="gemma4:e2b",
    )
    assert s.ollama_max_loaded_models == 1
    assert s.ollama_num_parallel == 1

    seen_payload: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen_payload.update(json.loads(req.content.decode("utf-8")))
        sse = (
            'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":9,"completion_tokens":4}}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(200, content=sse.encode("utf-8"))

    client = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        api_key="k",
        transport=httpx.MockTransport(handler),
    )
    provider = OpenJarvisProvider(s, client=client)
    chunks = [
        c
        async for c in provider.complete_stream(
            [LLMMessage(role="user", content="hi")],
            max_output_tokens=99,
        )
    ]
    assert chunks == ["hi"]
    assert seen_payload["stream_options"] == {"include_usage": True}
    assert seen_payload["max_tokens"] == 99
    assert provider.last_stream_usage is not None
    assert provider.last_stream_usage.tokens_in == 9
    assert provider.last_stream_usage.tokens_out == 4


# --- P1-4: Parallel health probes & pooled HTTP clients ---


@pytest.mark.asyncio
async def test_p1_4_parallel_health_probes_and_shared_pool(monkeypatch):
    from app.services import system_health

    async def slow_db():
        await asyncio.sleep(0.15)
        return system_health.ServiceStatus(name="postgres", status="ok")

    async def slow_redis():
        await asyncio.sleep(0.15)
        return system_health.ServiceStatus(name="redis", status="ok")

    async def slow_oj(_cfg, _client=None):
        await asyncio.sleep(0.15)
        return system_health.ServiceStatus(name="openjarvis", status="ok")

    async def slow_ollama(_cfg, _client=None):
        await asyncio.sleep(0.15)
        return system_health.ServiceStatus(name="ollama", status="ok"), "gemma4:e2b"

    monkeypatch.setattr(system_health, "_probe_database", slow_db)
    monkeypatch.setattr(system_health, "_probe_redis", slow_redis)
    monkeypatch.setattr(system_health, "_probe_openjarvis", slow_oj)
    monkeypatch.setattr(system_health, "_probe_ollama", slow_ollama)

    started = time.perf_counter()
    res = await collect_runtime_health(
        settings=Settings(_env_file=None, HERMES_ENABLED=False, OPENJARVIS_ENABLED=True, OPENJARVIS_API_KEY="k")
    )
    elapsed = time.perf_counter() - started
    assert res.status == "ok"
    assert elapsed < 0.4, f"Expected parallel probes (<0.4s), took {elapsed:.2f}s"

    # Pooled shared httpx client returns same instance for same base_url
    await close_shared_http_clients()
    c1 = OpenJarvisClient(base_url="http://127.0.0.1:8000", api_key="k")
    c2 = OpenJarvisClient(base_url="http://127.0.0.1:8000", api_key="k")
    async with c1._borrow_client() as h1, c2._borrow_client() as h2:
        assert h1 is h2
    await close_shared_http_clients()


# --- P1-5: Voice telemetry-only & dedup ---


@pytest.mark.asyncio
async def test_p1_5_voice_telemetry_only_and_dedup():
    hub = JarvisEventHub()
    reset_voice_dedup_cache()
    called = 0

    async def dispatcher(_ev: VoiceEvent) -> dict:
        nonlocal called
        called += 1
        return {"reply_text": "done"}

    ev_tel = VoiceEvent(
        event=VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED,
        transcript="hello",
        dispatch=False,
    )
    ack_tel = await handle_voice_event(ev_tel, hub=hub, dispatch_transcript=dispatcher)
    assert ack_tel.reason == "telemetry_only"
    assert called == 0

    ev_dup = VoiceEvent(
        event=VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED,
        transcript="hello",
        client_request_id="req-dup-1",
    )
    ack1 = await handle_voice_event(ev_dup, hub=hub, dispatch_transcript=dispatcher)
    ack2 = await handle_voice_event(ev_dup, hub=hub, dispatch_transcript=dispatcher)
    assert ack1.accepted is True and ack1.reply_text == "done"
    assert ack2.accepted is True and ack2.reason == "duplicate_ignored"
    assert called == 1


# --- P1-6: Rate limiter ---


def test_p1_6_sliding_window_rate_limiter():
    lim = SlidingWindowRateLimiter(window_seconds=60.0)
    assert lim.check("k", limit=2)[0] is True
    assert lim.check("k", limit=2)[0] is True
    allowed, retry = lim.check("k", limit=2)
    assert allowed is False
    assert retry >= 1
    lim.reset()
    assert lim.check("k", limit=2)[0] is True


# --- P2-1 / P2-2: Shared manifest & config reconciliation ---


def test_p2_manifest_and_openjarvis_config_reconciled():
    manifest_path = REPO_ROOT / "packages" / "devos-agents" / "src" / "devos_agents" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest) == 7
    assert [m["id"] for m in manifest] == [b["id"] for b in CUSTOM_AGENT_BLUEPRINTS]
    for entry in manifest:
        assert "*" not in entry["tools"]

    pyproject = (REPO_ROOT / "packages" / "devos-agents" / "pyproject.toml").read_text(
        encoding="utf-8"
    )
    assert ">=3.11,<3.14" in pyproject
    assert 'openjarvis.agents' in pyproject

    cfg_toml = (REPO_ROOT / "config" / "openjarvis" / "config.toml.example").read_text(
        encoding="utf-8"
    )
    assert 'agent = "simple"' in cfg_toml
    assert 'default_agent = "simple"' in cfg_toml


# --- P2-3: Scoped internal tool adapter auth ---


@pytest.mark.asyncio
async def test_p2_3_internal_tool_endpoints_require_token_or_operator():
    s = Settings(
        DEVOS_AUTH_REQUIRED=True,
        DEVOS_SECRET_KEY="strong-test-secret-for-internal-tools",
        DEVOS_API_TOKENS="op:operator,view:viewer",
        DEVOS_INTERNAL_TOOL_TOKEN="internal-svc-secret",
    )
    app.dependency_overrides[get_settings] = lambda: s
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # No internal token header -> 403 even with operator bearer
            r_no_hdr = await ac.get(
                "/api/v1/jarvis/internal/telemetry",
                headers={"Authorization": "Bearer op"},
            )
            assert r_no_hdr.status_code == 403

            # Wrong internal token -> 403
            r_bad = await ac.get(
                "/api/v1/jarvis/internal/telemetry",
                headers={"Authorization": "Bearer op", "X-DevOS-Internal-Token": "wrong"},
            )
            assert r_bad.status_code == 403

            # Valid internal token -> 200
            r_ok = await ac.get(
                "/api/v1/jarvis/internal/telemetry",
                headers={
                    "Authorization": "Bearer op",
                    "X-DevOS-Internal-Token": "internal-svc-secret",
                },
            )
            assert r_ok.status_code == 200
    finally:
        app.dependency_overrides.clear()


# --- P2-4: OpenJarvis WS relay ---


def test_p2_4_ws_relay_subprotocols_and_event_mapping():
    subs = build_ws_subprotocols("my-secret-key")
    assert subs[0] == "openjarvis.auth.v1"
    assert subs[1].startswith("openjarvis.key.b64url.")
    assert "=" not in subs[1]
    assert build_ws_url("http://127.0.0.1:8000/") == "ws://127.0.0.1:8000/v1/agents/events"
    assert build_ws_url("https://oj.local") == "wss://oj.local/v1/agents/events"

    sse_name, payload, orb = map_openjarvis_event(
        {"type": "tool_call_start", "agent_id": "coding_agent", "tool": "fs_read"}
    )
    assert sse_name == "agent.tool_started"
    assert orb == AssistantOrbState.EXECUTING_TOOL
    assert payload["tool"] == "fs_read"

    hub = JarvisEventHub()
    ok = dispatch_openjarvis_frame(
        json.dumps({"type": "tool_call_start", "tool": "repo_search"}), hub
    )
    assert ok is True
    assert hub.orb_state == AssistantOrbState.EXECUTING_TOOL
