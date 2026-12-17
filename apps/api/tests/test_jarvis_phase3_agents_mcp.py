"""Phase 3 tests: custom OpenJarvis agents, MCP tool policy, SSE hub, endpoints."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

# Add packages/devos-agents/src to sys.path so we test the isolated package directly
_AGENTS_SRC = Path(__file__).resolve().parents[3] / "packages" / "devos-agents" / "src"
if str(_AGENTS_SRC) not in sys.path:
    sys.path.insert(0, str(_AGENTS_SRC))

from devos_agents import (
    DEVOS_AGENT_CLASSES,
    AssistantAgent,
    CodingAgent,
    OrchestratorAgent,
    SystemAgent,
    register_all_agents,
)
from devos_agents.base import AgentContext

from app.api.v1.jarvis_agents import get_openjarvis_client
from app.core.config import Settings, get_settings
from app.integrations.openjarvis import OpenJarvisClient
from app.main import app
from app.schemas.jarvis_platform import ActionRiskClass, AssistantOrbState
from app.services.realtime_hub import JarvisEventHub
from app.services.tool_policy import (
    can_execute_tool,
    classify_tool_permission,
    read_mcp_server_config,
)


class _FakeRegistry:
    def __init__(self) -> None:
        self._store: dict[str, object] = {}

    def get(self, key: str):
        return self._store[key]

    def register_value(self, key: str, value: object):
        if key in self._store:
            raise ValueError(f"duplicate {key}")
        self._store[key] = value
        return value


class _FakeEngine:
    def __init__(self, reply: str = "ok") -> None:
        self.reply = reply
        self.calls: list[list[dict[str, str]]] = []

    async def generate(self, messages, *, model: str):
        self.calls.append(messages)
        return self.reply


class _FakeBus:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def emit(self, name: str, payload: dict) -> None:
        self.events.append((name, payload))


def test_seven_distinct_custom_agents_and_idempotent_registration():
    assert len(DEVOS_AGENT_CLASSES) == 7
    ids = [c.agent_id for c in DEVOS_AGENT_CLASSES]
    assert set(ids) == {
        "assistant_agent",
        "reasoning_agent",
        "research_agent",
        "coding_agent",
        "system_agent",
        "memory_agent",
        "orchestrator_agent",
    }
    # Prompts and output schemas are distinct (no trivial wrappers)
    assert len({c.system_prompt for c in DEVOS_AGENT_CLASSES}) == 7
    assert len({c.output_schema for c in DEVOS_AGENT_CLASSES}) == 7

    reg = _FakeRegistry()
    first = register_all_agents(reg)
    second = register_all_agents(reg)  # idempotent
    assert first == second
    assert len(reg._store) == 7


@pytest.mark.asyncio
async def test_agent_run_trace_events_tool_filtering_and_cancellation():
    engine = _FakeEngine("Hello from assistant")
    bus = _FakeBus()
    agent = AssistantAgent(
        engine,
        "gemma4:e2b",
        bus=bus,
        tools=[{"name": "devos_health"}, {"name": "shell"}],
    )
    # Disallowed tool filtered out
    assert [t["name"] for t in agent._tools] == ["devos_health"]

    ctx = AgentContext(memory_results=["User prefers dark mode"], metadata={"trace_id": "tr-abc"})
    res = await agent.run("Say hi", ctx)
    assert res.content == "Hello from assistant"
    assert res.metadata["trace_id"] == "tr-abc"
    assert any(name == "agent_turn_start" for name, _ in bus.events)
    assert any(name == "agent_turn_end" and p["status"] == "ok" for name, p in bus.events)
    # Context wrapped as untrusted data
    assert "<<<DEVOS_CONTEXT_DATA>>>" in engine.calls[0][1]["content"]

    # Cancellation
    cancel = asyncio.Event()
    cancel.set()
    c_agent = AssistantAgent(engine, "gemma4:e2b", bus=bus, cancel_event=cancel)
    with pytest.raises(asyncio.CancelledError):
        await c_agent.run("Abort me")


@pytest.mark.asyncio
async def test_orchestrator_delegates_to_specialist():
    engine = _FakeEngine("CPU is 12%")
    sys_agent = SystemAgent(engine, "qwen3.5:0.8b")
    code_agent = CodingAgent(_FakeEngine("patch"), "qwen3:14b")
    orch = OrchestratorAgent(
        engine,
        "qwen3:14b",
        sub_agents={"system_agent": sys_agent, "coding_agent": code_agent},
    )
    assert orch.choose_delegate("Check CPU and ollama status") == "system_agent"
    assert orch.choose_delegate("Refactor this Python function") == "coding_agent"

    res = await orch.run("Check CPU and disk health")
    assert res.content == "CPU is 12%"
    assert res.metadata["delegated_to"] == "system_agent"
    assert res.turns == 2


def test_tool_permission_policy_and_approval_gate():
    read_meta = classify_tool_permission({"name": "fs_read", "description": "Read file"})
    assert read_meta.risk_class == ActionRiskClass.READ_ONLY
    assert read_meta.requires_approval is False
    assert can_execute_tool(read_meta, "viewer")[0] is True

    write_meta = classify_tool_permission({"name": "fs_write"})
    assert write_meta.risk_class == ActionRiskClass.REVERSIBLE
    assert write_meta.requires_approval is True
    assert can_execute_tool(write_meta, "viewer", approved=True)[0] is False
    assert can_execute_tool(write_meta, "operator", approved=False)[0] is False
    assert can_execute_tool(write_meta, "operator", approved=True)[0] is True

    del_meta = classify_tool_permission({"name": "delete_database"})
    assert del_meta.risk_class == ActionRiskClass.DESTRUCTIVE
    assert can_execute_tool(del_meta, "operator", approved=False)[0] is False

    shell_meta = classify_tool_permission({"name": "shell"})
    assert shell_meta.status == "disabled"
    assert can_execute_tool(shell_meta, "operator", approved=True)[0] is False

    unknown_meta = classify_tool_permission({"name": "mystery_widget"})
    assert unknown_meta.risk_class == ActionRiskClass.EXTERNAL_SIDE_EFFECT
    assert unknown_meta.requires_approval is True


def test_read_mcp_server_config_missing_and_present(tmp_path: Path):
    missing = read_mcp_server_config(tmp_path / "nope.json")
    assert missing.exists is False
    assert missing.servers == []

    cfg = tmp_path / "mcp_servers.json"
    cfg.write_text(
        json.dumps({"servers": [{"name": "github", "url": "http://127.0.0.1:9001"}]}),
        encoding="utf-8",
    )
    snap = read_mcp_server_config(cfg)
    assert snap.exists is True
    assert len(snap.servers) == 1
    assert snap.servers[0].name == "github"
    assert snap.servers[0].transport == "http"


@pytest.mark.asyncio
async def test_realtime_hub_replay_and_state():
    hub = JarvisEventHub(history_size=10)
    e1 = hub.publish("voice.listening", {"session_id": "s1"})
    e2 = hub.set_orb_state(AssistantOrbState.LISTENING, audio_level=0.5)
    assert e2.id == e1.id + 1
    assert hub.orb_state == AssistantOrbState.LISTENING
    assert [e.id for e in hub.replay_since(e1.id)] == [e2.id]

    tok = hub.register_cancel_token("s1")
    assert hub.trigger_cancel("s1") == 1
    assert tok.is_set()
    hub.clear_cancel_token("s1")

    sub = hub.subscribe(last_event_id=e1.id, heartbeat_seconds=1.0)
    snap_line = await anext(sub)
    assert "assistant.state" in snap_line
    replay_line = await anext(sub)
    assert f"id: {e2.id}" in replay_line
    await sub.aclose()


@pytest.mark.asyncio
async def test_agents_mcp_traces_endpoints_disabled_and_enabled():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r_agents = await ac.get("/api/v1/jarvis/agents")
        assert r_agents.status_code == 200
        assert r_agents.json()["openjarvis_status"] == "disabled"
        assert len(r_agents.json()["agents"]) == 7

        r_msg = await ac.post("/api/v1/jarvis/agents/assistant_agent/message", json={"message": "hi"})
        assert r_msg.status_code == 503

    # Mocked online OpenJarvis
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/agents":
            return httpx.Response(
                200,
                json={"agents": [{"id": "assistant_agent", "name": "Assistant", "status": "idle"}]},
            )
        if req.url.path == "/v1/tools":
            return httpx.Response(
                200,
                json={"tools": [{"name": "fs_read", "description": "Read"}, {"name": "shell"}]},
            )
        if req.url.path == "/v1/traces":
            return httpx.Response(
                200,
                json={"traces": [{"trace_id": "tr-9", "agent_id": "assistant_agent", "status": "ok"}]},
            )
        return httpx.Response(404)

    enabled_settings = Settings(
        OPENJARVIS_ENABLED=True,
        OPENJARVIS_API_KEY="test-oj-key",
        OPENJARVIS_BASE_URL="http://127.0.0.1:8000",
    )
    mock_client = OpenJarvisClient(
        base_url="http://127.0.0.1:8000", transport=httpx.MockTransport(handler)
    )
    app.dependency_overrides[get_settings] = lambda: enabled_settings
    app.dependency_overrides[get_openjarvis_client] = lambda: mock_client
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            ra = await ac.get("/api/v1/jarvis/agents")
            assert ra.json()["openjarvis_status"] == "ok"
            asst = next(a for a in ra.json()["agents"] if a["id"] == "assistant_agent")
            assert asst["metadata"]["live"] is True

            rm = await ac.get("/api/v1/jarvis/mcp")
            assert rm.json()["openjarvis_status"] == "ok"
            tools_by_name = {t["name"]: t for t in rm.json()["tools"]}
            assert tools_by_name["fs_read"]["risk_class"] == "read_only"
            assert tools_by_name["shell"]["status"] == "disabled"

            rt = await ac.get("/api/v1/jarvis/traces")
            assert rt.json()["openjarvis_status"] == "ok"
            assert rt.json()["traces"][0]["trace_id"] == "tr-9"
    finally:
        app.dependency_overrides.clear()
