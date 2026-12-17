"""Tests for the DevOS ↔ Hermes Agent integration (adapter, runtime, events, routes)."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.integrations.hermes import (
    HermesAuthError,
    HermesClient,
    HermesError,
    HermesTimeoutError,
    close_shared_hermes_clients,
    map_hermes_event,
    publish_hermes_event,
    session_key_for_conversation,
)
from app.main import app
from app.schemas.jarvis_platform import AssistantOrbState
from app.services.agent_runtime import (
    HermesRuntime,
    OpenJarvisRuntime,
    UnavailableRuntime,
    resolve_active_runtime_name,
    resolve_agent_runtime,
)
from app.services.realtime_hub import JarvisEventHub
from app.services.system_health import collect_runtime_health


def test_hermes_config_requires_api_key_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HERMES_BASE_URL", raising=False)
    monkeypatch.delenv("HERMES_API_KEY", raising=False)
    monkeypatch.delenv("HERMES_ENABLED", raising=False)
    with pytest.raises(ValueError, match="HERMES_API_KEY"):
        Settings(_env_file=None, HERMES_ENABLED=True, HERMES_API_KEY=None)

    cfg = Settings(_env_file=None, HERMES_ENABLED=True, HERMES_API_KEY="test-key-123", HERMES_PORT=9999)
    assert cfg.hermes_configured is True
    assert cfg.hermes_base_url == "http://127.0.0.1:9999"


def test_runtime_resolution_prefers_hermes_and_prevents_dual_orchestration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JARVIS_AGENT_RUNTIME", raising=False)
    monkeypatch.delenv("HERMES_ENABLED", raising=False)
    monkeypatch.delenv("OPENJARVIS_ENABLED", raising=False)
    none_cfg = Settings(_env_file=None, HERMES_ENABLED=False, OPENJARVIS_ENABLED=False)
    assert resolve_active_runtime_name(none_cfg) == "unavailable"
    assert isinstance(resolve_agent_runtime(none_cfg), UnavailableRuntime)

    oj_cfg = Settings(_env_file=None, HERMES_ENABLED=False, OPENJARVIS_ENABLED=True, OPENJARVIS_API_KEY="oj")
    assert resolve_active_runtime_name(oj_cfg) == "openjarvis"
    assert isinstance(resolve_agent_runtime(oj_cfg), OpenJarvisRuntime)

    both_cfg = Settings(
        _env_file=None,
        JARVIS_AGENT_RUNTIME="auto",
        HERMES_ENABLED=True,
        HERMES_API_KEY="h",
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="oj",
    )
    assert resolve_active_runtime_name(both_cfg) == "hermes"
    assert isinstance(resolve_agent_runtime(both_cfg), HermesRuntime)

    explicit_oj = Settings(
        _env_file=None,
        JARVIS_AGENT_RUNTIME="openjarvis",
        HERMES_ENABLED=True,
        HERMES_API_KEY="h",
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="oj",
    )
    assert resolve_active_runtime_name(explicit_oj) == "openjarvis"

    missing_hermes = Settings(_env_file=None, JARVIS_AGENT_RUNTIME="hermes", HERMES_ENABLED=False)
    assert resolve_active_runtime_name(missing_hermes) == "unavailable"


def test_session_key_mapping() -> None:
    assert session_key_for_conversation(None) is None
    assert session_key_for_conversation("   ") is None
    assert session_key_for_conversation("abc-123") == "devos-conv-abc-123"


def test_hermes_event_mapping_and_hub_publish() -> None:
    sse, payload, orb = map_hermes_event({"event": "tool.started", "tool": "devos_health"})
    assert sse == "agent.tool_started"
    assert orb == AssistantOrbState.EXECUTING_TOOL
    assert payload["runtime"] == "hermes"

    sse2, _, orb2 = map_hermes_event({"event": "approval.request", "run_id": "r1"})
    assert sse2 == "agent.approval_required"
    assert orb2 == AssistantOrbState.INTERRUPTED

    sse3, _, orb3 = map_hermes_event({"event": "run.completed", "run_id": "r1"})
    assert sse3 == "agent.completed"
    assert orb3 == AssistantOrbState.IDLE

    hub = JarvisEventHub()
    publish_hermes_event({"event": "message.delta", "delta": "hi"}, hub=hub)
    assert hub.orb_state == AssistantOrbState.REASONING
    # Per-token deltas update orb state without flooding the global event ring with agent.message_delta.
    assert not any(ev.event == "agent.message_delta" for ev in hub._history)


@pytest.mark.asyncio
async def test_hermes_client_lifecycle_and_errors() -> None:
    seen_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "platform": "hermes-agent"})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "jarvis-hermes"}]})
        if request.url.path == "/v1/skills":
            return httpx.Response(200, json={"skills": [{"name": "developer"}]})
        if request.url.path == "/v1/runs" and request.method == "POST":
            seen_headers.update({k.lower(): v for k, v in request.headers.items()})
            return httpx.Response(202, json={"run_id": "run-42", "status": "queued"})
        if request.url.path == "/v1/runs/run-42/approval":
            return httpx.Response(200, json={"resolved": True})
        if request.url.path == "/v1/runs/run-42/steer":
            return httpx.Response(200, json={"accepted": True})
        if request.url.path == "/v1/runs/run-42/stop":
            return httpx.Response(200, json={"status": "stopping"})
        if request.url.path == "/v1/runs/run-42/events":
            body = (
                "event: tool.started\n"
                'data: {"event":"tool.started","tool":"devos_health"}\n\n'
                "event: run.completed\n"
                'data: {"event":"run.completed","run_id":"run-42"}\n\n'
            )
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        if request.url.path == "/unauth":
            return httpx.Response(401, json={"error": "bad key"})
        if request.url.path == "/badjson":
            return httpx.Response(200, text="not-json")
        if request.url.path == "/timeout":
            raise httpx.ReadTimeout("boom")
        return httpx.Response(404)

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8642",
        transport=httpx.MockTransport(handler),
    ) as mock_http:
        client = HermesClient(
            base_url="http://127.0.0.1:8642",
            api_key="secret-test-key",
            client=mock_http,
        )
        assert (await client.health())["status"] == "ok"
        assert (await client.list_models())[0]["id"] == "jarvis-hermes"
        assert (await client.list_skills())[0]["name"] == "developer"

        run = await client.create_run(
            user_input="Check health",
            session_key="devos-conv-99",
            idempotency_key="idem-1",
        )
        assert run["run_id"] == "run-42"
        assert seen_headers["authorization"] == "Bearer secret-test-key"
        assert seen_headers["x-hermes-session-key"] == "devos-conv-99"
        assert seen_headers["idempotency-key"] == "idem-1"

        events = [ev async for ev in client.stream_run_events("run-42")]
        assert len(events) == 2
        assert events[0][0] == "tool.started"
        assert events[1][1]["run_id"] == "run-42"

        assert (await client.submit_approval("run-42", choice="once"))["resolved"] is True
        assert (await client.steer_run("run-42", message="Focus on disk"))["accepted"] is True
        assert (await client.stop_run("run-42"))["status"] == "stopping"

        with pytest.raises(HermesAuthError):
            await client._request_json("GET", "/unauth")
        with pytest.raises(HermesError, match="malformed JSON"):
            await client._request_json("GET", "/badjson")
        with pytest.raises(HermesTimeoutError):
            await client._request_json("GET", "/timeout")

    await close_shared_hermes_clients()


@pytest.mark.asyncio
async def test_health_includes_hermes_and_active_runtime() -> None:
    def ok_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok", "platform": "hermes-agent"})

    class _FakeOllama:
        host = "http://127.0.0.1:11434"

        async def list_tags(self) -> list[dict[str, str]]:
            return [{"name": "qwen3.5:0.8b"}]

        async def list_running(self) -> list[str]:
            return []

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8642",
        transport=httpx.MockTransport(ok_handler),
    ) as mock_http:
        cfg = Settings(_env_file=None, HERMES_ENABLED=True, HERMES_API_KEY="k")
        hc = HermesClient(base_url="http://127.0.0.1:8642", api_key="k", client=mock_http)
        health = await collect_runtime_health(
            settings=cfg,
            hermes_client=hc,
            ollama_client=_FakeOllama(),  # type: ignore[arg-type]
            check_core_stores=False,
        )
        assert health.active_runtime == "hermes"
        assert health.flags.hermes_enabled is True
        hermes_svc = next(s for s in health.services if s.name == "hermes")
        assert hermes_svc.status == "ok"


def test_hermes_api_routes_when_disabled() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        DEVOS_ENV="test",
        DEVOS_AUTH_REQUIRED=False,
        HERMES_ENABLED=False,
    )
    try:
        client = TestClient(app)
        st = client.get("/api/v1/jarvis/hermes/status")
        assert st.status_code == 200
        assert st.json()["status"] == "disabled"
        assert st.json()["active_runtime"] == "unavailable"

        sk = client.get("/api/v1/jarvis/hermes/skills")
        assert sk.status_code == 200
        body = sk.json()
        assert body["source"] == "local_curated"
        names = {s["name"] for s in body["skills"]}
        assert {
            "personal-assistant",
            "developer",
            "research",
            "system-admin",
            "music-production",
            "devos-management",
        }.issubset(names)

        run_resp = client.post("/api/v1/jarvis/hermes/runs", json={"input": "hello"})
        assert run_resp.status_code == 503
    finally:
        app.dependency_overrides.clear()
