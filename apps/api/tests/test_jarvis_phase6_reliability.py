"""Phase 6 reliability, security, auth, failure, and architectural invariant tests."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1.jarvis_agents import get_openjarvis_client
from app.core.config import Settings, get_settings
from app.integrations.openjarvis import OpenJarvisClient
from app.main import app
from app.schemas.jarvis_platform import AssistantOrbState
from app.services.realtime_hub import JarvisEventHub, get_event_hub

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.asyncio
async def test_auth_and_rbac_on_jarvis_endpoints():
    auth_settings = Settings(
        DEVOS_AUTH_REQUIRED=True,
        DEVOS_API_TOKENS="op-tok-123:operator,view-tok-123:viewer",
        OPENJARVIS_ENABLED=False,
    )
    app.dependency_overrides[get_settings] = lambda: auth_settings
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            # No token -> 401
            assert (await ac.get("/api/v1/jarvis/flags")).status_code == 401
            assert (
                await ac.post(
                    "/api/v1/compat/v1/chat/completions",
                    json={"messages": [{"role": "user", "content": "hi"}]},
                )
            ).status_code == 401
            assert (await ac.post("/api/v1/voice/interrupt")).status_code == 401

            # Viewer -> read ok, write 403
            vh = {"Authorization": "Bearer view-tok-123"}
            assert (await ac.get("/api/v1/jarvis/flags", headers=vh)).status_code == 200
            assert (
                await ac.put(
                    "/api/v1/jarvis/models/routing",
                    headers=vh,
                    json={"fast": "m1"},
                )
            ).status_code == 403
            assert (
                await ac.post(
                    "/api/v1/jarvis/agents/assistant_agent/message",
                    headers=vh,
                    json={"message": "hi"},
                )
            ).status_code == 403
            assert (await ac.post("/api/v1/voice/interrupt", headers=vh)).status_code == 403

            # Operator -> allowed (returns 200 on interrupt, 503 when OJ disabled)
            oh = {"Authorization": "Bearer op-tok-123"}
            assert (await ac.post("/api/v1/voice/interrupt", headers=oh)).status_code == 200
            assert (
                await ac.post(
                    "/api/v1/jarvis/agents/assistant_agent/message",
                    headers=oh,
                    json={"message": "hi"},
                )
            ).status_code == 503
    finally:
        app.dependency_overrides.clear()
        get_event_hub().reset()


@pytest.mark.asyncio
async def test_graceful_degradation_when_openjarvis_is_offline():
    get_event_hub().reset()
    enabled = Settings(
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="test-oj-key",
        OPENJARVIS_BASE_URL="http://127.0.0.1:8000",
    )

    def boom(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    dead_client = OpenJarvisClient(
        base_url="http://127.0.0.1:8000",
        transport=httpx.MockTransport(boom),
    )
    app.dependency_overrides[get_settings] = lambda: enabled
    app.dependency_overrides[get_openjarvis_client] = lambda: dead_client
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            ra = await ac.get("/api/v1/jarvis/agents")
            assert ra.status_code == 200
            assert ra.json()["openjarvis_status"] == "offline"

            rm = await ac.get("/api/v1/jarvis/mcp")
            assert rm.status_code == 200
            assert rm.json()["openjarvis_status"] == "offline"

            rt = await ac.get("/api/v1/jarvis/traces")
            assert rt.status_code == 200
            assert rt.json()["openjarvis_status"] == "offline"

            # Direct agent invocation must fail loudly (502) and mark orb ERROR
            r_run = await ac.post(
                "/api/v1/jarvis/agents/assistant_agent/message",
                json={"message": "hello"},
            )
            assert r_run.status_code == 502
            assert get_event_hub().orb_state == AssistantOrbState.ERROR
    finally:
        app.dependency_overrides.clear()
        get_event_hub().reset()


@pytest.mark.asyncio
async def test_compat_rejects_empty_messages():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r = await ac.post("/api/v1/compat/v1/chat/completions", json={"messages": []})
    assert r.status_code == 422


def test_realtime_hub_history_is_bounded():
    hub = JarvisEventHub(history_size=5)
    for i in range(20):
        hub.publish("tick", {"i": i})
    replayed = hub.replay_since(0)
    assert len(replayed) == 5
    assert [e.data["i"] for e in replayed] == [15, 16, 17, 18, 19]


def test_architectural_invariants_static():
    # 1. Frontend must never call OpenJarvis (:8000) or Ollama (:11434) directly
    web_src = REPO_ROOT / "apps" / "web" / "src"
    bad_url = re.compile(r"https?://(127\.0\.0\.1|localhost):(8000|11434)")
    offenders: list[str] = []
    for path in web_src.rglob("*"):
        if path.suffix not in {".ts", ".tsx", ".js", ".jsx"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if bad_url.search(text):
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == [], f"Frontend must not call inference endpoints directly: {offenders}"

    # 2. OpenJarvis example config disables duplicate memory injection
    oj_cfg = (REPO_ROOT / "config" / "openjarvis" / "config.toml.example").read_text(
        encoding="utf-8"
    )
    assert "context_from_memory = false" in oj_cfg

    # 3. isair/jarvis example config disables duplicate MCPs and routes through DevOS compat shim
    vj_cfg = json.loads(
        (REPO_ROOT / "config" / "voicejarvis" / "config.json.example").read_text(encoding="utf-8")
    )
    assert vj_cfg["mcps"] == {}
    assert vj_cfg["llm_provider"] == "openai_compatible"
    assert vj_cfg["llm_base_url"] == "http://127.0.0.1:8100/api/v1/compat/v1"
