"""Phase 1 JARVIS architecture foundation tests (mocked HTTP, no DB/Ollama required)."""

from __future__ import annotations

import json
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.base import LLMMessage
from app.ai.openjarvis_provider import OpenJarvisProvider
from app.ai.router import ModelRouter
from app.core.config import Settings
from app.integrations.openjarvis import (
    OllamaHealthClient,
    OpenJarvisAuthError,
    OpenJarvisClient,
    OpenJarvisError,
    OpenJarvisUnavailableError,
)
from app.main import app
from app.schemas.jarvis_platform import (
    AssistantOrbState,
    VoiceEvent,
    VoiceEventType,
)
from app.services.system_health import (
    collect_runtime_health,
    collect_system_telemetry,
    get_feature_flags,
)


def _mock_settings(**overrides) -> Settings:
    defaults = {
        "OPENJARVIS_ENABLED": False,
        "OPENJARVIS_BASE_URL": "http://127.0.0.1:8000",
        "OPENJARVIS_API_KEY": "",
        "OPENJARVIS_DEFAULT_MODEL": "",
        "OLLAMA_HOST": "http://127.0.0.1:11434",
        "OPENAI_API_KEY": "",
        "ANTHROPIC_API_KEY": "",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_feature_flags_default_safe():
    settings = _mock_settings()
    flags = get_feature_flags(settings)
    assert flags.openjarvis_enabled is False
    assert flags.voice_daemon_enabled is False
    assert flags.wake_word_enabled is False
    assert flags.desktop_actions_enabled is False
    assert flags.autonomous_execution_enabled is False


def test_ollama_host_normalization():
    s1 = _mock_settings(OLLAMA_HOST="127.0.0.1:11434")
    assert s1.normalized_ollama_host == "http://127.0.0.1:11434"
    s2 = _mock_settings(OLLAMA_HOST="http://localhost:11434/")
    assert s2.normalized_ollama_host == "http://localhost:11434"


def test_ollama_client_is_read_only():
    client = OllamaHealthClient()
    for forbidden in ("generate", "chat", "chat_completions", "pull", "delete"):
        assert not hasattr(client, forbidden), f"OllamaHealthClient must not expose {forbidden}"


@pytest.mark.asyncio
async def test_openjarvis_client_health_models_and_chat():
    captured_auth: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_auth.append(request.headers.get("authorization"))
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "version": "1.0.5"})
        if request.url.path == "/v1/models":
            return httpx.Response(
                200,
                json={"object": "list", "data": [{"id": "qwen3.5:0.8b", "owned_by": "ollama"}]},
            )
        if request.url.path == "/v1/chat/completions":
            body = json.loads(request.content)
            assert body["model"] == "qwen3.5:0.8b"
            assert body["stream"] is False
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-123",
                    "model": "qwen3.5:0.8b",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "Hello."}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
                },
            )
        return httpx.Response(404)

    client = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        api_key="oj-secret-token",
        transport=httpx.MockTransport(handler),
    )

    payload, latency = await client.health()
    assert payload["status"] == "ok"
    assert latency >= 0.0

    models = await client.list_models()
    assert [m.id for m in models] == ["qwen3.5:0.8b"]

    chat = await client.chat_completions(
        model="qwen3.5:0.8b",
        messages=[{"role": "user", "content": "hi"}],
    )
    assert chat["choices"][0]["message"]["content"] == "Hello."
    assert all(h == "Bearer oj-secret-token" for h in captured_auth)


@pytest.mark.asyncio
async def test_openjarvis_client_streaming_and_cancellation():
    sse_payload = (
        'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
        "data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse_payload.encode("utf-8"),
        )

    client = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        transport=httpx.MockTransport(handler),
    )

    chunks = [
        c["choices"][0]["delta"]["content"]
        async for c in client.chat_completions_stream(
            model="m1",
            messages=[{"role": "user", "content": "hi"}],
        )
    ]
    assert chunks == ["Hel", "lo"]

    # Verify cancellation closes stream cleanly
    stream = client.chat_completions_stream(model="m1", messages=[{"role": "user", "content": "hi"}])
    first = await anext(stream)
    assert first["choices"][0]["delta"]["content"] == "Hel"
    await stream.aclose()


@pytest.mark.asyncio
async def test_openjarvis_client_error_handling_never_leaks_secret():
    secret = "super-secret-openjarvis-key-999"

    def auth_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": "unauthorized"})

    c_auth = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        api_key=secret,
        transport=httpx.MockTransport(auth_handler),
    )
    with pytest.raises(OpenJarvisAuthError) as exc_info:
        await c_auth.list_models()
    assert secret not in str(exc_info.value)

    def err_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    c_down = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        api_key=secret,
        transport=httpx.MockTransport(err_handler),
    )
    with pytest.raises(OpenJarvisUnavailableError) as exc_down:
        await c_down.health()
    assert secret not in str(exc_down.value)

    def bad_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal boom")

    c_500 = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        transport=httpx.MockTransport(bad_handler),
    )
    with pytest.raises(OpenJarvisError) as exc_500:
        await c_500.list_models()
    assert exc_500.value.status_code == 500


@pytest.mark.asyncio
async def test_openjarvis_client_agents_tools_traces():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/agents":
            return httpx.Response(
                200,
                json={"agents": [{"id": "assistant_agent", "name": "Assistant", "status": "idle"}]},
            )
        if request.url.path == "/v1/tools":
            return httpx.Response(
                200,
                json={"tools": [{"name": "fs_read", "description": "Read a file"}]},
            )
        if request.url.path == "/v1/traces":
            return httpx.Response(
                200,
                json={"traces": [{"trace_id": "tr-1", "agent_id": "assistant_agent", "status": "ok"}]},
            )
        return httpx.Response(404)

    client = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        transport=httpx.MockTransport(handler),
    )
    agents = await client.list_agents()
    assert len(agents) == 1 and agents[0].id == "assistant_agent"
    tools = await client.list_tools()
    assert tools[0]["name"] == "fs_read"
    traces = await client.list_traces()
    assert traces[0].trace_id == "tr-1"


@pytest.mark.asyncio
async def test_ollama_health_client_tags_and_ps():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "gemma4:e2b",
                            "size": 3_000_000_000,
                            "details": {"family": "gemma", "parameter_size": "2.6B"},
                        }
                    ]
                },
            )
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "gemma4:e2b"}]})
        return httpx.Response(404)

    oc = OllamaHealthClient(host="http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    tags = await oc.list_tags()
    assert len(tags) == 1 and tags[0].name == "gemma4:e2b" and tags[0].family == "gemma"
    running = await oc.list_running()
    assert running == ["gemma4:e2b"]


@pytest.mark.asyncio
async def test_openjarvis_provider_and_router_registration():
    disabled_router = ModelRouter(settings=_mock_settings())
    status = disabled_router.status()
    assert status.any_configured is False
    names = [p.provider for p in status.providers]
    assert names == ["openai", "anthropic", "openjarvis", "ollama"]
    assert status.providers[2].configured is False
    assert status.providers[3].configured is False

    enabled_settings = _mock_settings(
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="test-oj-key",
        OPENJARVIS_DEFAULT_MODEL="qwen3.5:0.8b",
    )

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen3.5:0.8b",
                "choices": [{"message": {"content": "pong"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
        )

    provider = OpenJarvisProvider(
        enabled_settings,
        client=OpenJarvisClient(
            base_url="http://127.0.0.1:8000",
            transport=httpx.MockTransport(handler),
        ),
    )
    assert provider.is_configured() is True
    resp = await provider.complete([LLMMessage(role="user", content="ping")])
    assert resp.content == "pong"
    assert resp.provider == "openjarvis"
    assert resp.usage.tokens_in == 3 and resp.usage.tokens_out == 1

    router = ModelRouter(settings=enabled_settings)
    router.register_provider("openjarvis", provider)
    assert router.status().any_configured is True


@pytest.mark.asyncio
async def test_runtime_health_aggregation_without_core_stores():
    def oj_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok"})

    def ollama_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3.5:0.8b"}]})
        return httpx.Response(200, json={"models": [{"name": "qwen3.5:0.8b"}]})

    settings = _mock_settings(OPENJARVIS_ENABLED=True, OPENJARVIS_API_KEY="test-oj-key")
    health = await collect_runtime_health(
        settings=settings,
        openjarvis_client=OpenJarvisClient(
            base_url="http://127.0.0.1:8000",
            transport=httpx.MockTransport(oj_handler),
        ),
        ollama_client=OllamaHealthClient(
            host="http://127.0.0.1:11434",
            transport=httpx.MockTransport(ollama_handler),
        ),
        check_core_stores=False,
    )
    assert health.status == "ok"
    assert health.orb_state == AssistantOrbState.IDLE
    assert health.active_model == "qwen3.5:0.8b"

    # When OpenJarvis is enabled but down -> degraded + error orb
    def down(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    health_down = await collect_runtime_health(
        settings=settings,
        openjarvis_client=OpenJarvisClient(
            base_url="http://127.0.0.1:8000",
            transport=httpx.MockTransport(down),
        ),
        ollama_client=OllamaHealthClient(
            host="http://127.0.0.1:11434",
            transport=httpx.MockTransport(down),
        ),
        check_core_stores=False,
    )
    assert health_down.status == "degraded"
    assert health_down.orb_state == AssistantOrbState.ERROR


def test_system_telemetry_is_valid_or_null():
    tel = collect_system_telemetry()
    assert tel.platform
    assert tel.machine
    assert tel.source in {"psutil", "stdlib"}
    if tel.cpu_percent is not None:
        assert 0.0 <= tel.cpu_percent <= 100.0
    if tel.memory_percent is not None:
        assert 0.0 <= tel.memory_percent <= 100.0


def test_voice_event_schema():
    ev = VoiceEvent(
        event=VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED,
        session_id="sess-1",
        conversation_id=uuid4(),
        transcript="check system health",
        confidence=0.94,
    )
    assert ev.event == "voice.transcription_completed"
    assert ev.confidence == 0.94


@pytest.mark.asyncio
async def test_flags_endpoint_returns_defaults():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/api/v1/jarvis/flags")
    assert resp.status_code == 200
    data = resp.json()
    assert data["openjarvis_enabled"] is False
    assert data["voice_daemon_enabled"] is False
