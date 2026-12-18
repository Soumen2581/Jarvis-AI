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


@pytest.mark.asyncio
async def test_hermes_completion_error_detected_inside_http_200() -> None:
    def err_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-err",
                "model": "jarvis-hermes",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "bad"}, "finish_reason": "error"}],
                "hermes": {"completed": False, "failed": True, "error": "HTTP 400: model is required"},
            },
        )

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8642",
        transport=httpx.MockTransport(err_handler),
    ) as mock_http:
        client = HermesClient(base_url="http://127.0.0.1:8642", api_key="k", client=mock_http)
        with pytest.raises(HermesError, match="model is required"):
            await client.chat_completions(messages=[{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_orb_hub_snapshot_includes_detail_and_lifecycle() -> None:
    import json

    hub = JarvisEventHub()
    hub.set_orb_state(AssistantOrbState.PROCESSING, detail="hermes · routing")
    gen = hub.subscribe(heartbeat_seconds=1.0)
    first_chunk = await anext(gen)
    await gen.aclose()
    data_line = next(line[5:].strip() for line in first_chunk.splitlines() if line.startswith("data:"))
    snap = json.loads(data_line)
    assert snap["snapshot"] is True
    assert snap["state"] == "processing"
    assert snap["detail"] == "hermes · routing"

    for state in (
        AssistantOrbState.REASONING,
        AssistantOrbState.EXECUTING_TOOL,
        AssistantOrbState.INTERRUPTED,
        AssistantOrbState.ERROR,
        AssistantOrbState.IDLE,
    ):
        hub.set_orb_state(state, detail=f"step:{state.value}")
        assert hub.orb_state == state
    assert hub.orb_detail is None


@pytest.mark.asyncio
async def test_assistant_service_answer_routes_to_hermes(monkeypatch: pytest.MonkeyPatch) -> None:
    from uuid import uuid4

    from app.services.assistant import AssistantService
    from app.services.realtime_hub import get_event_hub

    seen_headers: dict[str, str] = {}

    def ok_handler(req: httpx.Request) -> httpx.Response:
        seen_headers.update({k.lower(): v for k, v in req.headers.items()})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "model": "jarvis-hermes",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "I am JARVIS on Hermes."}, "finish_reason": "stop"}],
            },
        )

    monkeypatch.setenv("JARVIS_AGENT_RUNTIME", "hermes")
    monkeypatch.setenv("HERMES_ENABLED", "true")
    monkeypatch.setenv("HERMES_API_KEY", "test-hermes-key")
    get_settings.cache_clear()
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8642",
            transport=httpx.MockTransport(ok_handler),
        ) as mock_http:
            hc = HermesClient(base_url="http://127.0.0.1:8642", api_key="test-hermes-key", client=mock_http)
            svc = AssistantService(db=None, hermes_client=hc)  # type: ignore[arg-type]
            cid = uuid4()
            reply = await svc._answer(
                text="Identify yourself",
                history="",
                memory_note="",
                hint="action=conversation.reply",
                conversation_id=cid,
            )
            assert reply == "I am JARVIS on Hermes."
            assert seen_headers["x-hermes-session-key"] == f"devos-conv-{cid}"
            assert svc._last_answer_meta == {
                "runtime": "hermes",
                "model": "jarvis-hermes",
                "session_key": f"devos-conv-{cid}",
            }
            assert get_event_hub().orb_state == AssistantOrbState.REASONING
    finally:
        get_settings.cache_clear()
        get_event_hub().reset()


def test_internal_memory_propose_enforces_scope_and_never_auto_approves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from uuid import uuid4

    from app.db.session import get_db
    from app.services import memory as memory_service

    captured: dict[str, object] = {}

    async def fake_ingest(_db, **kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        return SimpleNamespace(id=uuid4(), title=kwargs["title"], status="candidate")

    async def fake_db():  # type: ignore[no-untyped-def]
        yield None

    monkeypatch.setattr(memory_service, "ingest_candidate", fake_ingest)
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        DEVOS_ENV="test",
        DEVOS_AUTH_REQUIRED=False,
        DEVOS_INTERNAL_TOOL_TOKEN="tok-123",
    )
    app.dependency_overrides[get_db] = fake_db
    try:
        client = TestClient(app)
        hdrs = {"X-DevOS-Internal-Token": "tok-123"}

        # Global scope denied with 403 (never 500)
        r_global = client.post(
            "/api/v1/jarvis/internal/memory/propose",
            headers=hdrs,
            json={"title": "Pref", "content": "Concise", "scope": "global"},
        )
        assert r_global.status_code == 403

        # Project scope without project_id rejected with 422 (never 500)
        r_noproj = client.post(
            "/api/v1/jarvis/internal/memory/propose",
            headers=hdrs,
            json={"title": "Pref", "content": "Concise", "scope": "project"},
        )
        assert r_noproj.status_code == 422

        # Valid project-scoped proposal ignores injected approve_global/status bypass fields
        pid = str(uuid4())
        r_ok = client.post(
            "/api/v1/jarvis/internal/memory/propose",
            headers=hdrs,
            json={
                "title": "Response style",
                "content": "I prefer concise technical explanations.",
                "category": "personal_preference",
                "project_id": pid,
                "source": "hermes:mcp",
                "approve_global": True,
                "status": "approved",
            },
        )
        assert r_ok.status_code == 201
        assert r_ok.json()["approved"] is False
        assert r_ok.json()["status"] == "candidate"
        assert captured["approve_global"] is False
        assert captured["extra_data"] == {"proposed_by": "hermes_mcp_tool"}
    finally:
        app.dependency_overrides.clear()


def test_hermes_approval_lifecycle_guard_and_audit(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.v1 import jarvis_hermes as jh
    from app.services.realtime_hub import get_event_hub

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/runs" and req.method == "POST":
            return httpx.Response(200, json={"run_id": "run-audit-1", "status": "started"})
        if req.url.path == "/v1/runs/run-audit-1/approval":
            body = req.read().decode()
            assert "request_id" in body
            return httpx.Response(200, json={"resolved": True})
        if req.url.path == "/v1/runs/run-audit-1/stop":
            return httpx.Response(200, json={"status": "stopping"})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(base_url="http://127.0.0.1:8642", transport=httpx.MockTransport(handler))
    fake_client = HermesClient(base_url="http://127.0.0.1:8642", api_key="k", client=mock_http)
    monkeypatch.setattr(jh, "_require_hermes", lambda _s: fake_client)
    jh._AUDIT_LOG.clear()
    jh._RUN_META.clear()
    get_event_hub().reset()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        DEVOS_ENV="test",
        DEVOS_AUTH_REQUIRED=False,
        HERMES_ENABLED=True,
        HERMES_API_KEY="k",
    )
    try:
        client = TestClient(app)
        r = client.post("/api/v1/jarvis/hermes/runs", json={"input": "check", "conversation_id": "conv-7"})
        assert r.status_code == 200

        # Unconfirmed 'always' rejected with 400
        r_perm = client.post(
            "/api/v1/jarvis/hermes/runs/run-audit-1/approval",
            json={"choice": "always", "request_id": "req-98", "tool_name": "shell_exec"},
        )
        assert r_perm.status_code == 400

        # Approve Once -> 200, orb REASONING
        r_once = client.post(
            "/api/v1/jarvis/hermes/runs/run-audit-1/approval",
            json={"choice": "once", "request_id": "req-99", "tool_name": "shell_exec"},
        )
        assert r_once.status_code == 200
        assert get_event_hub().orb_state == AssistantOrbState.REASONING

        # Deny -> 200, orb INTERRUPTED
        r_deny = client.post(
            "/api/v1/jarvis/hermes/runs/run-audit-1/approval",
            json={"choice": "deny", "request_id": "req-100", "tool_name": "file_delete"},
        )
        assert r_deny.status_code == 200
        assert get_event_hub().orb_state == AssistantOrbState.INTERRUPTED

        # Stop -> 200, orb INTERRUPTED
        r_stop = client.post("/api/v1/jarvis/hermes/runs/run-audit-1/stop")
        assert r_stop.status_code == 200
        assert get_event_hub().orb_state == AssistantOrbState.INTERRUPTED

        audit = client.get("/api/v1/jarvis/hermes/audit?limit=10").json()
        assert audit["count"] == 5
        required_keys = {
            "timestamp",
            "user",
            "conversation_id",
            "hermes_run_id",
            "tool_name",
            "permission_decision",
            "approval_identity",
            "execution_outcome",
        }
        for entry in audit["entries"]:
            assert required_keys.issubset(entry.keys())
            assert entry["conversation_id"] == "conv-7"
            assert entry["hermes_run_id"] == "run-audit-1"
        decisions = [e["permission_decision"] for e in audit["entries"]]
        assert decisions == ["stopped", "denied", "approved_once", "denied", "allow"]
    finally:
        app.dependency_overrides.clear()
        get_event_hub().reset()


def test_hermes_specialists_skills_enrichment_and_delegation_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from pathlib import Path

    from app.api.v1 import jarvis_hermes as jh
    from app.integrations.hermes import CURATED_SKILL_NAMES
    from app.services.realtime_hub import get_event_hub

    # Validate curated skill files directly
    skills_root = Path(__file__).resolve().parents[3] / "config" / "hermes" / "skills"
    for name in CURATED_SKILL_NAMES:
        md = (skills_root / name / "SKILL.md").read_text(encoding="utf-8")
        assert "## When to Use" in md, f"{name} missing '## When to Use'"
        for line in md.splitlines():
            if line.startswith("description:"):
                desc = line.split(":", 1)[1].strip().strip('"\'')
                assert len(desc) <= 60, f"{name} description too long ({len(desc)} chars)"

    captured_run_body: dict[str, object] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/skills":
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "data": [
                        {"name": "aaa-bundled", "description": "Bundled skill", "category": "misc"},
                        {"name": "research", "description": "Evidence-backed technical research, comparison, synthesis."},
                    ],
                },
            )
        if req.url.path == "/v1/runs" and req.method == "POST":
            captured_run_body.update(json.loads(req.read().decode()))
            return httpx.Response(200, json={"run_id": "run-spec-1", "status": "started"})
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(base_url="http://127.0.0.1:8642", transport=httpx.MockTransport(handler))
    fake_client = HermesClient(base_url="http://127.0.0.1:8642", api_key="k", client=mock_http)
    monkeypatch.setattr(jh, "_require_hermes", lambda _s: fake_client)
    monkeypatch.setattr(jh.HermesClient, "from_settings", classmethod(lambda cls, _s=None: fake_client))
    jh._AUDIT_LOG.clear()
    jh._RUN_META.clear()
    get_event_hub().reset()
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        DEVOS_ENV="test",
        DEVOS_AUTH_REQUIRED=False,
        HERMES_ENABLED=True,
        HERMES_API_KEY="k",
    )
    try:
        client = TestClient(app)
        spec_resp = client.get("/api/v1/jarvis/hermes/specialists")
        assert spec_resp.status_code == 200
        spec_body = spec_resp.json()
        assert spec_body["count"] == 8
        assert spec_body["shared_runtime_model"] is True
        assert spec_body["inherits_devos_permissions"] is True
        assert spec_body["execution_model"] == "ephemeral_delegate_task"
        spec_ids = {s["id"] for s in spec_body["specialists"]}
        assert spec_ids == {
            "research",
            "developer",
            "system",
            "personal-assistant",
            "music-production",
            "data-analysis",
            "devops",
            "project-manager",
        }

        sk_resp = client.get("/api/v1/jarvis/hermes/skills").json()
        assert sk_resp["curated_count"] == 1
        assert sk_resp["skills"][0]["name"] == "research"
        assert sk_resp["skills"][0]["curated"] is True
        assert sk_resp["skills"][0]["version"] == "0.2.0"
        assert len(sk_resp["skills"][0]["tags"]) > 0
        assert sk_resp["skills"][1]["name"] == "aaa-bundled"
        assert sk_resp["skills"][1]["curated"] is False

        bad = client.post("/api/v1/jarvis/hermes/runs", json={"input": "hi", "specialist": "unknown"})
        assert bad.status_code == 400

        ok = client.post(
            "/api/v1/jarvis/hermes/runs",
            json={"input": "Compare two tools", "specialist": "research"},
        )
        assert ok.status_code == 200
        ok_body = ok.json()
        assert ok_body["specialist"] == "research"
        assert ok_body["skill"] == "research"
        assert "Research Specialist" in str(captured_run_body.get("instructions", ""))
        assert "Inherit DevOS permissions" in str(captured_run_body.get("instructions", ""))

        # Subagent SSE event mapping
        s_ev, s_payload, s_orb = map_hermes_event(
            {"event": "subagent.start", "subagent_id": "sub-1", "goal": "Inspect docs", "task_count": 2, "task_index": 0}
        )
        assert s_ev == "agent.subagent_started"
        assert s_orb == AssistantOrbState.REASONING
        assert s_payload["goal"] == "Inspect docs"

        c_ev, c_payload, c_orb = map_hermes_event(
            {"event": "subagent.complete", "subagent_id": "sub-1", "status": "completed", "summary": "Done"}
        )
        assert c_ev == "agent.subagent_completed"
        assert c_orb == AssistantOrbState.REASONING
        assert c_payload["summary"] == "Done"

        x_ev, _, x_orb = map_hermes_event({"event": "run.cancelled", "run_id": "r1"})
        assert x_ev == "agent.cancelled"
        assert x_orb == AssistantOrbState.INTERRUPTED
    finally:
        app.dependency_overrides.clear()
        get_event_hub().reset()
