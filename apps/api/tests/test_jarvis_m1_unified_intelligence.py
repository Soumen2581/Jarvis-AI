"""Milestone 1 — Unified Intelligence tests.

Covers:
1. OllamaProvider registration, loopback zero-cost vs remote unknown cost,
   discovery caching, and completion/streaming via injected httpx transport.
2. HybridIntentRouter routing through OllamaProvider when enabled and clean
   heuristic fallback when disabled/offline; `project.continue` intent routing.
3. Project continuity briefing (`build_continuation_brief`) reading live git
   repo state + DB tasks + executions + approved memory without mutations,
   and degrading honestly when `local_path` is missing/unmounted.
4. Unified `POST /api/v1/voice/stream` persisting turns into PostgreSQL
   `conversations`/`messages` (readable via `/api/v1/assistant/conversations/{id}`)
   and gracefully falling back to stateless mode when DB is unavailable.
5. Operational memory candidate ingestion: always `candidate` + `system_derived`,
   deduplicated by signature, escalating `failure` -> `known_issue` on repeat,
   and refusing secrets.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage
from app.ai.ollama_provider import OllamaProvider, is_loopback_ollama_host
from app.ai.registry import ModelRegistry, TaskClass
from app.ai.router import ModelRouter
from app.core.config import Settings
from app.db.session import get_db
from app.interfaces.intent import IntentRequest
from app.main import app
from app.models.conversation import Conversation, ConversationMessage
from app.models.enums import (
    MemoryCategory,
    MemoryScope,
    MemoryStatus,
    MemoryVerification,
    TaskStatus,
)
from app.models.memory import MemoryEntry
from app.models.task import Task
from app.schemas.memory import MemoryCreate
from app.schemas.project import ProjectCreate
from app.services.intent import DeveloperIntentRouter, HybridIntentRouter
from app.services.memory import create_memory
from app.services.operational_memory import record_operational_memory_candidate
from app.services.project_continuity import build_continuation_brief, inspect_repo_state
from app.services.projects import create_project


def _settings(**overrides) -> Settings:
    defaults = {
        "DEVOS_ENV": "test",
        "OPENAI_API_KEY": "",
        "ANTHROPIC_API_KEY": "",
        "OPENJARVIS_ENABLED": False,
        "OPENJARVIS_API_KEY": "",
        "HERMES_ENABLED": False,
        "HERMES_API_KEY": "",
        "OLLAMA_ENABLED": False,
        "OLLAMA_HOST": "http://127.0.0.1:11434",
        "OLLAMA_DEFAULT_MODEL": "",
        "AI_BUDGET_ENFORCEMENT": False,
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


def test_loopback_host_detection() -> None:
    assert is_loopback_ollama_host("http://127.0.0.1:11434") is True
    assert is_loopback_ollama_host("http://localhost:11434") is True
    assert is_loopback_ollama_host("http://[::1]:11434") is True
    assert is_loopback_ollama_host("http://host.docker.internal:11434") is True
    assert is_loopback_ollama_host("http://192.168.1.50:11434") is False
    assert is_loopback_ollama_host("https://ollama.example.com") is False


@pytest.mark.asyncio
async def test_ollama_provider_and_model_router_selection() -> None:
    # Disabled by default -> no network calls, not configured.
    disabled = OllamaProvider(_settings(OLLAMA_ENABLED=False))
    assert disabled.is_configured() is False

    captured: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/chat/completions":
            captured["body"] = json.loads(req.content.decode("utf-8"))
            return httpx.Response(
                200,
                json={
                    "model": "llama3.2:3b",
                    "choices": [{"message": {"content": "Local pong"}}],
                    "usage": {"prompt_tokens": 11, "completion_tokens": 3},
                },
            )
        return httpx.Response(404)

    cfg = _settings(OLLAMA_ENABLED=True, OLLAMA_DEFAULT_MODEL="llama3.2:3b")
    provider = OllamaProvider(
        cfg,
        transport=httpx.MockTransport(handler),
        available_models=["llama3.2:3b", "nomic-embed-text:latest"],
    )
    assert provider.is_configured() is True
    assert provider.is_local is True
    # Embedding models excluded from chat discovery
    assert provider.discover_models_sync() == ["llama3.2:3b"]

    reg = ModelRegistry()
    router = ModelRouter(settings=cfg, registry=reg)
    router.register_provider("ollama", provider)

    st = router.status()
    assert st.any_configured is True
    ollama_st = next(p for p in st.providers if p.provider == "ollama")
    assert ollama_st.configured is True
    assert ollama_st.default_model == "llama3.2:3b"

    resp = await router.complete(
        [LLMMessage(role="user", content="ping")],
        task_class=TaskClass.INTENT,
        response_format={"type": "json_object"},
        max_output_tokens=128,
        temperature=0.0,
    )
    assert resp.provider == "ollama"
    assert resp.content == "Local pong"
    assert resp.usage.tokens_in == 11
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert captured["body"]["max_tokens"] == 128
    # Local loopback pricing is verified $0.00
    spec = reg.get("ollama", "llama3.2:3b")
    assert spec is not None
    assert spec.input_price_per_1k == 0.0
    assert spec.output_price_per_1k == 0.0

    # Remote Ollama host must remain unpriced (None), never $0.00
    remote_cfg = _settings(
        OLLAMA_ENABLED=True,
        OLLAMA_HOST="http://10.0.0.42:11434",
        OLLAMA_DEFAULT_MODEL="llama3.2:3b",
    )
    remote_provider = OllamaProvider(remote_cfg, available_models=["llama3.2:3b"])
    remote_reg = ModelRegistry()
    remote_provider.sync_registry(remote_reg)
    remote_spec = remote_reg.get("ollama", "llama3.2:3b")
    assert remote_spec is not None
    assert remote_spec.input_price_per_1k is None


@pytest.mark.asyncio
async def test_intent_router_uses_ollama_and_handles_project_continue() -> None:
    heuristic = DeveloperIntentRouter()
    h_route = await heuristic.route(IntentRequest(text="Continue where we left off"))
    assert h_route.action == "project.continue"
    assert h_route.requires_approval is False
    assert h_route.routing_source == "heuristic"

    # LLM-assisted routing via OllamaProvider
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "llama3.2:3b",
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "domain": "developer",
                                    "action": "project.continue",
                                    "confidence": 0.91,
                                    "requires_approval": False,
                                    "target_service": "assistant",
                                    "payload": {},
                                    "rationale": "User wants to resume previous work",
                                    "entities": {},
                                    "needs_clarification": False,
                                    "clarification_question": None,
                                    "risk_level": "low",
                                    "required_tools": [],
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 40},
            },
        )

    cfg = _settings(OLLAMA_ENABLED=True, OLLAMA_DEFAULT_MODEL="llama3.2:3b")
    router = ModelRouter(settings=cfg, registry=ModelRegistry())
    router.register_provider(
        "ollama",
        OllamaProvider(cfg, transport=httpx.MockTransport(handler), available_models=["llama3.2:3b"]),
    )
    hybrid = HybridIntentRouter(model_router=router, llm_enabled=True)
    llm_route = await hybrid.route(IntentRequest(text="Pick up our work from yesterday"))
    assert llm_route.action == "project.continue"
    assert llm_route.routing_source == "llm"
    assert llm_route.requires_approval is False


@pytest.mark.asyncio
async def test_project_continuity_brief_reads_real_git_and_db(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    repo = tmp_path / "sample-repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo, check=True, capture_output=True)
    # Create an uncommitted modification
    (repo / "notes.txt").write_text("wip\n", encoding="utf-8")

    project = await create_project(
        db_session,
        ProjectCreate(name="DemoRepo", local_path=str(repo)),
    )
    db_session.add_all(
        [
            Task(project_id=project.id, title="Fix auth middleware", status=TaskStatus.BLOCKED.value),
            Task(project_id=project.id, title="Add metrics", status=TaskStatus.PENDING.value),
            Task(project_id=project.id, title="Init repo", status=TaskStatus.COMPLETED.value),
        ]
    )
    await create_memory(
        db_session,
        MemoryCreate(
            project_id=project.id,
            scope=MemoryScope.PROJECT,
            category=MemoryCategory.KNOWN_ISSUE,
            title="Redis timeout on cold start",
            content="Increase timeout to 5s",
            status=MemoryStatus.APPROVED,
        ),
    )
    await db_session.commit()

    brief = await build_continuation_brief(db_session, project_id=project.id)
    assert brief["found"] is True
    assert brief["repo"]["available"] is True
    assert brief["repo"]["dirty"] is True
    assert any("notes.txt" in f for f in brief["repo"]["changed_sample"])
    assert any("initial commit" in c for c in brief["repo"]["recent_commits"])
    assert len(brief["tasks"]["blocked_or_failed"]) == 1
    assert len(brief["tasks"]["open"]) == 1
    assert len(brief["tasks"]["recently_completed"]) == 1
    assert "Fix auth middleware" in brief["next_step"]
    assert "Redis timeout on cold start" in brief["summary_text"]

    # Unmounted / missing path reports honestly
    missing = await inspect_repo_state(str(tmp_path / "does-not-exist"))
    assert missing["available"] is False


@pytest.mark.asyncio
async def test_voice_stream_persists_shared_conversation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    res = await client.post(
        "/api/v1/voice/stream",
        json={"text": "Hello JARVIS from voice", "speak": False, "persist": True},
    )
    assert res.status_code == 200
    body = res.text
    done_payload = None
    for frame in body.split("\n\n"):
        if frame.startswith("event: done"):
            data_line = frame.split("data:", 1)[1].strip()
            done_payload = json.loads(data_line)
    assert done_payload is not None
    assert done_payload["ok"] is True
    assert done_payload["persisted"] is True
    conv_id = done_payload["conversation_id"]
    assert conv_id

    # Verify the exact same conversation is visible through /api/v1/assistant
    conv_res = await client.get(f"/api/v1/assistant/conversations/{conv_id}")
    assert conv_res.status_code == 200
    conv_data = conv_res.json()
    roles = [m["role"] for m in conv_data["messages"]]
    assert roles == ["user", "assistant"]
    assert conv_data["messages"][0]["content"] == "Hello JARVIS from voice"

    # Second turn reuses the same conversation_id
    res2 = await client.post(
        "/api/v1/voice/stream",
        json={
            "text": "Continue where we left off",
            "conversation_id": conv_id,
            "speak": False,
            "persist": True,
        },
    )
    assert res2.status_code == 200
    conv_res2 = await client.get(f"/api/v1/assistant/conversations/{conv_id}")
    msgs2 = conv_res2.json()["messages"]
    assert len(msgs2) == 4
    assert "No active project" in msgs2[3]["content"]


@pytest.mark.asyncio
async def test_voice_stream_degrades_gracefully_when_db_offline(client: AsyncClient) -> None:
    class _OfflineSession:
        async def execute(self, *_args, **_kwargs):
            raise RuntimeError("database offline")

        async def get(self, *_args, **_kwargs):
            raise RuntimeError("database offline")

    async def offline_db():
        yield _OfflineSession()

    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = offline_db
    try:
        res = await client.post(
            "/api/v1/voice/stream",
            json={"text": "hello", "speak": False, "persist": True},
        )
        assert res.status_code == 200
        assert '"persisted": false' in res.text
    finally:
        if prev is not None:
            app.dependency_overrides[get_db] = prev


@pytest.mark.asyncio
async def test_operational_memory_candidate_dedupe_escalation_and_secret_rejection(
    db_session: AsyncSession,
) -> None:
    first = await record_operational_memory_candidate(
        db_session,
        category=MemoryCategory.FAILURE,
        title="Hermes timeout on tool call",
        content="Gateway returned 504 after 180s",
        source_ref="hermes_run:developer:error",
    )
    assert first is not None
    assert first.status == MemoryStatus.CANDIDATE.value
    assert first.verification_status == MemoryVerification.SYSTEM_DERIVED.value
    assert first.category == MemoryCategory.FAILURE.value
    assert first.extra_data["occurrence_count"] == 1

    second = await record_operational_memory_candidate(
        db_session,
        category=MemoryCategory.FAILURE,
        title="Hermes timeout on tool call",
        content="Gateway returned 504 after 180s",
        source_ref="hermes_run:developer:error",
    )
    assert second is not None
    assert second.id == first.id
    assert second.extra_data["occurrence_count"] == 2
    assert second.category == MemoryCategory.KNOWN_ISSUE.value
    assert second.status == MemoryStatus.CANDIDATE.value

    # Secrets must be silently refused
    secret_entry = await record_operational_memory_candidate(
        db_session,
        category=MemoryCategory.FAILURE,
        title="Auth failure",
        content="Failed with api_key=sk-1234567890abcdefghij12345",
        source_ref="hermes_run:developer:error",
    )
    assert secret_entry is None

    rows = list((await db_session.execute(select(MemoryEntry))).scalars().all())
    assert len(rows) == 1
