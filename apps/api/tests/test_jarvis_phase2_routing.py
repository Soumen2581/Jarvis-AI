"""Phase 2 tests: complexity routing, model discovery, streaming, compat shim."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from types import SimpleNamespace
from uuid import uuid4

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.ai.router import ModelRouter, get_model_router
from app.api.v1.compat import get_compat_assistant_service
from app.core.config import Settings
from app.integrations.openjarvis import OllamaHealthClient, OpenJarvisClient
from app.main import app
from app.schemas.jarvis_platform import RoutingTier
from app.services.complexity import classify_complexity
from app.services.model_routing import (
    DiscoveredModel,
    TierRoutingConfig,
    build_local_model_spec,
    discover_models,
    estimate_param_billions,
    reset_tier_routing_config,
    resolve_tier_model,
    update_tier_routing_config,
)


class _FakeStreamingProvider(LLMProvider):
    name = "openjarvis"

    def __init__(self, chunks: list[str] | None = None, *, delay: float = 0.0) -> None:
        self.chunks = chunks or ["hello ", "world"]
        self.delay = delay
        self.closed_early = False

    def is_configured(self) -> bool:
        return True

    async def complete(self, messages, *, model=None, temperature=0.2, response_format=None):
        return LLMResponse(
            content="".join(self.chunks),
            model=model or "qwen3.5:0.8b",
            provider=self.name,
            usage=LLMUsage(tokens_in=4, tokens_out=2),
        )

    async def complete_stream(self, messages, *, model=None) -> AsyncIterator[str]:
        try:
            for c in self.chunks:
                if self.delay:
                    await asyncio.sleep(self.delay)
                yield c
        except asyncio.CancelledError:
            self.closed_early = True
            raise


def _settings(**overrides) -> Settings:
    base = {
        "OPENJARVIS_ENABLED": True,
        "OPENJARVIS_API_KEY": "test-oj-key",
        "OPENJARVIS_BASE_URL": "http://127.0.0.1:8000",
        "OPENJARVIS_DEFAULT_MODEL": "",
        "OLLAMA_HOST": "http://127.0.0.1:11434",
        "OPENAI_API_KEY": "",
        "ANTHROPIC_API_KEY": "",
        "AI_BUDGET_ENFORCEMENT": False,
    }
    base.update(overrides)
    return Settings(**base)


def test_complexity_classifier_tiers():
    assert classify_complexity("Hey Jarvis").tier == RoutingTier.FAST
    assert classify_complexity("what time is it?").tier == RoutingTier.FAST
    assert classify_complexity("ok", is_voice=True).tier == RoutingTier.FAST

    std = classify_complexity("Can you summarize the main points of this meeting and explain them?")
    assert std.tier == RoutingTier.STANDARD

    reason = classify_complexity(
        "Design a migration plan and refactor the async repository layer with unit tests."
    )
    assert reason.tier == RoutingTier.REASONING

    code = classify_complexity("Fix this:\n```python\ndef foo(): return 1/0\n```")
    assert code.tier == RoutingTier.REASONING

    multi_tool = classify_complexity("Check my repo and open a PR", tool_count=3)
    assert multi_tool.tier == RoutingTier.REASONING

    forced = classify_complexity("hi", preferred_tier=RoutingTier.REASONING)
    assert forced.tier == RoutingTier.REASONING


def test_param_size_estimation():
    assert estimate_param_billions("qwen3.5:0.8b") == 0.8
    assert estimate_param_billions("gemma4:e2b") == 2.0
    assert estimate_param_billions("llama3.1:8b", "8.0B") == 8.0
    assert estimate_param_billions("tiny:350m") == pytest.approx(0.35)


def test_resolve_tier_model_and_loaded_preference():
    reset_tier_routing_config()
    models = [
        DiscoveredModel(id="nomic-embed-text:latest", source="ollama", estimated_billions=0.14),
        DiscoveredModel(id="qwen3.5:0.8b", source="both", estimated_billions=0.8),
        DiscoveredModel(id="gemma4:e2b", source="both", estimated_billions=2.0, running=True),
        DiscoveredModel(id="qwen3:14b", source="both", estimated_billions=14.0),
    ]
    assert resolve_tier_model(RoutingTier.FAST, models, settings=_settings()) == "qwen3.5:0.8b"
    assert (
        resolve_tier_model(RoutingTier.STANDARD, models, settings=_settings(), active_model="gemma4:e2b")
        == "gemma4:e2b"
    )
    assert resolve_tier_model(RoutingTier.REASONING, models, settings=_settings()) == "qwen3:14b"

    # Explicit override wins when installed
    update_tier_routing_config(TierRoutingConfig(fast="gemma4:e2b"))
    assert resolve_tier_model(RoutingTier.FAST, models, settings=_settings()) == "gemma4:e2b"
    reset_tier_routing_config()

    # Empty catalog without default returns None (never hardcodes fake name)
    assert resolve_tier_model(RoutingTier.FAST, [], settings=_settings()) is None


def test_local_model_spec_zero_marginal_cost():
    spec = build_local_model_spec("gemma4:e2b", RoutingTier.STANDARD)
    assert spec.input_price_per_1k == 0.0
    assert spec.output_price_per_1k == 0.0
    assert spec.pricing_source == "local_ollama_zero_marginal"


@pytest.mark.asyncio
async def test_discover_models_merges_openjarvis_and_ollama():
    def oj_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"id": "gemma4:e2b", "owned_by": "ollama"}]})

    def ollama_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "gemma4:e2b", "size": 3_000_000_000, "details": {"family": "gemma"}},
                        {"name": "qwen3.5:0.8b", "size": 800_000_000, "details": {"family": "qwen"}},
                    ]
                },
            )
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "gemma4:e2b"}]})
        return httpx.Response(200, json={"model_info": {"gemma.context_length": 8192}})

    catalog = await discover_models(
        settings=_settings(),
        openjarvis_client=OpenJarvisClient(
            base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(oj_handler)
        ),
        ollama_client=OllamaHealthClient(
            host="http://127.0.0.1:11434", transport=httpx.MockTransport(ollama_handler)
        ),
    )
    assert catalog.openjarvis_status == "ok"
    assert catalog.ollama_status == "ok"
    assert catalog.active_model == "gemma4:e2b"
    by_id = {m.id: m for m in catalog.models}
    assert by_id["gemma4:e2b"].source == "both" and by_id["gemma4:e2b"].running is True
    assert by_id["qwen3.5:0.8b"].source == "ollama"
    assert catalog.resolved_tiers["fast"] == "qwen3.5:0.8b"


@pytest.mark.asyncio
async def test_router_complete_stream_and_cancel():
    s = _settings(OPENJARVIS_DEFAULT_MODEL="qwen3.5:0.8b")
    router = ModelRouter(settings=s)
    fake = _FakeStreamingProvider(["a", "b", "c"], delay=0.05)
    router.register_provider("openjarvis", fake)

    out = [
        d
        async for d in router.complete_stream(
            [LLMMessage(role="user", content="hi")],
            provider="openjarvis",
            model="qwen3.5:0.8b",
            tier="fast",
            enforce_budget=False,
        )
    ]
    assert out == ["a", "b", "c"]

    # Cancel mid-stream
    slow = _FakeStreamingProvider(["x", "y", "z"], delay=0.2)
    router.register_provider("openjarvis", slow)
    got: list[str] = []

    async def consume():
        async for d in router.complete_stream(
            [LLMMessage(role="user", content="hi")],
            provider="openjarvis",
            model="qwen3.5:0.8b",
            enforce_budget=False,
        ):
            got.append(d)
            if len(got) == 1:
                raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await consume()
    assert got == ["x"]


class _FakeAssistantService:
    def __init__(self, reply: str = "Hi there!", *, fail: bool = False) -> None:
        self.reply = reply
        self.fail = fail
        self.conversations: list[SimpleNamespace] = []
        self.messages: list[dict] = []

    async def list_conversations(self, **_kwargs):
        return list(self.conversations)

    async def create_conversation(self, *, user_id=None, title=None, channel="voice", **_kwargs):
        conv = SimpleNamespace(id=uuid4(), user_id=user_id, title=title, channel=channel)
        self.conversations.append(conv)
        return conv

    async def post_message(self, conversation_id, *, text, **kwargs):
        if self.fail:
            raise RuntimeError("secret internal stack trace token=xyz")
        self.messages.append({"conversation_id": conversation_id, "text": text, **kwargs})
        return {
            "conversation_id": str(conversation_id),
            "content": self.reply,
            "model": "qwen3.5:0.8b",
            "status": "completed",
            "usage": {"tokens_in": 4, "tokens_out": 2},
        }

    async def stream_message(self, conversation_id, *, text, **kwargs):
        if self.fail:
            raise RuntimeError("secret internal stream error token=xyz")
        self.messages.append({"conversation_id": conversation_id, "text": text, **kwargs})
        yield {"event": "status", "data": {"phase": "accepted"}}
        yield {"event": "message", "data": {"content": self.reply, "status": "completed"}}
        yield {"event": "done", "data": {"ok": True}}


@pytest.mark.asyncio
async def test_compat_endpoints_sync_stream_and_unconfigured():
    transport = ASGITransport(app=app)
    fake_assistant = _FakeAssistantService("Hi there!")
    app.dependency_overrides[get_compat_assistant_service] = lambda: fake_assistant
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            # Unconfigured -> 503
            r_unconf = await ac.post(
                "/api/v1/compat/v1/chat/completions",
                json={"model": "devos-assistant", "messages": [{"role": "user", "content": "hi"}]},
            )
            assert r_unconf.status_code == 503

            # With mocked provider + AssistantService
            s = _settings(OPENJARVIS_DEFAULT_MODEL="qwen3.5:0.8b")
            fake_router = ModelRouter(settings=s)
            fake_router.register_provider("openjarvis", _FakeStreamingProvider(["Hi ", "there!"]))
            app.dependency_overrides[get_model_router] = lambda: fake_router

            r_sync = await ac.post(
                "/api/v1/compat/v1/chat/completions",
                json={"model": "devos-assistant", "messages": [{"role": "user", "content": "hi"}]},
            )
            assert r_sync.status_code == 200
            body = r_sync.json()
            assert body["choices"][0]["message"]["content"] == "Hi there!"
            assert body["complexity"]["tier"] == "fast"
            assert body["conversation_id"] == str(fake_assistant.conversations[0].id)
            assert len(fake_assistant.messages) == 1

            r_stream = await ac.post(
                "/api/v1/compat/v1/chat/completions",
                json={
                    "model": "devos-assistant",
                    "stream": True,
                    "messages": [{"role": "user", "content": "hi"}],
                },
            )
            assert r_stream.status_code == 200
            assert "data: [DONE]" in r_stream.text
            assert "Hi there!" in r_stream.text
            assert len(fake_assistant.messages) == 2
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_classify_and_routing_api():
    reset_tier_routing_config()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r = await ac.post(
            "/api/v1/jarvis/models/classify",
            json={"prompt": "Architect a new database migration and write unit tests"},
        )
        assert r.status_code == 200
        assert r.json()["tier"] == "reasoning"

        r_put = await ac.put(
            "/api/v1/jarvis/models/routing",
            json={"fast": "qwen3.5:0.8b", "standard": "gemma4:e2b", "prefer_loaded_model": True},
        )
        assert r_put.status_code == 200
        assert r_put.json()["fast"] == "qwen3.5:0.8b"
    reset_tier_routing_config()
