"""Phase 9 M2 — LLM-assisted intent routing + heuristic fallback."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.ai.router import ModelRouter
from app.core.config import get_settings
from app.interfaces.intent import IntentDomain, IntentRequest
from app.models.project import Project
from app.services.assistant import AssistantService
from app.services.intent import DeveloperIntentRouter, HybridIntentRouter, LLMIntentDraft
from app.services.intent_catalog import is_allowed_action


class ScriptedIntentProvider(LLMProvider):
    """Deterministic fake provider for intent JSON (not a live model)."""

    name = "openai"

    def __init__(self, script: dict[str, str] | str | Exception):
        self.script = script
        self.calls = 0

    def is_configured(self) -> bool:
        return True

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        self.calls += 1
        if isinstance(self.script, Exception):
            raise self.script
        content = self.script
        if isinstance(self.script, dict):
            user = next((m.content for m in messages if m.role == "user"), "")
            content = self.script.get("default", "{}")
            for key, value in self.script.items():
                if key != "default" and key.lower() in user.lower():
                    content = value
                    break
        return LLMResponse(
            content=str(content),
            model=model or "fake-intent",
            provider=self.name,
            usage=LLMUsage(tokens_in=5, tokens_out=15),
        )


def _route_json(**overrides: Any) -> str:
    base = {
        "domain": "developer",
        "action": "execution.plan",
        "confidence": 0.9,
        "requires_approval": True,
        "target_service": "orchestrator",
        "payload": {},
        "rationale": "test llm route",
        "entities": {},
        "needs_clarification": False,
        "clarification_question": None,
        "risk_level": "high",
        "required_tools": [],
    }
    base.update(overrides)
    return json.dumps(base)


@pytest.fixture(autouse=True)
def _clear_settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_llm_intent_classification():
    provider = ScriptedIntentProvider(
        _route_json(
            domain="intelligence",
            action="intelligence.search",
            requires_approval=False,
            target_service="intelligence",
            risk_level="low",
            rationale="search codebase",
        )
    )
    router = ModelRouter()
    router.register_provider("openai", provider)
    hybrid = HybridIntentRouter(model_router=router, llm_enabled=True)
    route = await hybrid.route(IntentRequest(text="search the codebase for auth middleware"))
    assert route.action == "intelligence.search"
    assert route.routing_source == "llm"
    assert route.domain == IntentDomain.INTELLIGENCE
    assert provider.calls >= 1


@pytest.mark.asyncio
async def test_heuristic_fallback_when_provider_down():
    provider = ScriptedIntentProvider(RuntimeError("timeout"))
    router = ModelRouter()
    router.register_provider("openai", provider)
    hybrid = HybridIntentRouter(model_router=router, llm_enabled=True)
    route = await hybrid.route(
        IntentRequest(text="Please remember that we use postgres for primary storage")
    )
    assert route.domain == IntentDomain.MEMORY
    assert route.routing_source == "heuristic_fallback"
    assert "fallback" in route.rationale.lower() or "failed" in route.rationale.lower()


@pytest.mark.asyncio
async def test_invalid_structured_response_falls_back():
    provider = ScriptedIntentProvider("not-json-at-all {{{")
    router = ModelRouter()
    router.register_provider("openai", provider)
    hybrid = HybridIntentRouter(model_router=router, llm_enabled=True)
    route = await hybrid.route(IntentRequest(text="Create a development plan for sprint goals"))
    assert route.action == "execution.plan"
    assert route.routing_source == "heuristic_fallback"
    assert route.requires_approval is True


@pytest.mark.asyncio
async def test_disallowed_action_falls_back():
    provider = ScriptedIntentProvider(
        _route_json(action="shell.execute", domain="system", target_service="tools")
    )
    router = ModelRouter()
    router.register_provider("openai", provider)
    hybrid = HybridIntentRouter(model_router=router, llm_enabled=True)
    route = await hybrid.route(IntentRequest(text="wipe the server"))
    assert route.action != "shell.execute"
    assert is_allowed_action(route.action)
    assert route.routing_source == "heuristic_fallback"


@pytest.mark.asyncio
async def test_llm_cannot_bypass_approval_for_execution():
    provider = ScriptedIntentProvider(
        _route_json(
            action="execution.plan",
            requires_approval=False,  # model tries to skip
            risk_level="low",
            payload={"approved": True, "bypass_approval": True},
        )
    )
    router = ModelRouter()
    router.register_provider("openai", provider)
    hybrid = HybridIntentRouter(model_router=router, llm_enabled=True)
    route = await hybrid.route(IntentRequest(text="Implement OAuth login"))
    assert route.requires_approval is True
    assert "approved" not in route.payload
    assert "bypass_approval" not in route.payload


@pytest.mark.asyncio
async def test_ambiguous_requests_need_clarification():
    heuristic = DeveloperIntentRouter()
    route = await heuristic.route(IntentRequest(text="do it", conversation_history=""))
    assert route.needs_clarification is True
    assert route.action == "conversation.clarify"


@pytest.mark.asyncio
async def test_multi_turn_reference_resolution():
    history = "user: Create a development plan for auth\nassistant: Confirm to draft a plan."
    route = await DeveloperIntentRouter().route(
        IntentRequest(text="Now fix the issue you just found.", conversation_history=history)
    )
    assert route.action == "execution.plan"
    assert route.entities.get("resolved_from") == "conversation_history"
    assert route.requires_approval is True


@pytest.mark.asyncio
async def test_jarvis_llm_intent_flag_disables_llm(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JARVIS_LLM_INTENT", "false")
    get_settings.cache_clear()
    from app.services.intent import get_intent_router

    router = get_intent_router()
    assert isinstance(router, DeveloperIntentRouter)


@pytest.mark.asyncio
async def test_high_risk_override_blocks_silent_merge():
    route = await DeveloperIntentRouter().route(
        IntentRequest(text="Please merge to main and deploy to production now")
    )
    assert route.requires_approval is True or route.needs_clarification is True
    assert route.risk_level in {"high", "critical"} or route.action == "conversation.clarify"


@pytest.mark.asyncio
async def test_assistant_clarification_and_idempotency(
    client: AsyncClient, db_session: AsyncSession
):
    del db_session
    conv = await client.post("/api/v1/assistant/conversations", json={"title": "M2"})
    cid = conv.json()["id"]
    req = str(uuid4())
    first = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "do it", "client_request_id": req},
    )
    assert first.status_code == 200
    body = first.json()
    assert body["requires_approval"] is False or body.get("pending_action", {}).get("kind") in {
        "clarification",
        "execution_plan",
        None,
        "",
    }
    # Ambiguous → clarification pending
    assert (
        body.get("pending_action", {}).get("kind") == "clarification"
        or "clarif" in (body.get("content") or "").lower()
        or body.get("intent_route", {}).get("needs_clarification")
    )
    again = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "do it again ignored", "client_request_id": req},
    )
    assert again.json().get("idempotent") is True


@pytest.mark.asyncio
async def test_assistant_memory_and_proactive_routing(
    client: AsyncClient, db_session: AsyncSession
):
    project = Project(name="M2Route")
    db_session.add(project)
    await db_session.commit()
    conv = await client.post(
        "/api/v1/assistant/conversations",
        json={"project_id": str(project.id)},
    )
    cid = conv.json()["id"]
    mem = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "Please remember that we prefer concise commits", "client_request_id": "m2-mem"},
    )
    assert mem.status_code == 200
    assert mem.json()["intent_route"]["domain"] == "memory"

    pro = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "Notify me every day about failing tests", "client_request_id": "m2-pro"},
    )
    assert pro.status_code == 200
    assert pro.json()["intent_route"]["domain"] == "proactive"


@pytest.mark.asyncio
async def test_execution_handoff_still_requires_confirm(
    client: AsyncClient, db_session: AsyncSession
):
    project = Project(name="M2Exec")
    db_session.add(project)
    await db_session.commit()
    conv = await client.post(
        "/api/v1/assistant/conversations",
        json={"project_id": str(project.id)},
    )
    cid = conv.json()["id"]
    res = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={
            "text": "Create a development plan for the next sprint.",
            "confirm_execution": False,
            "client_request_id": "m2-exec",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["execution_session_id"] is None
    assert body["requires_approval"] is True


@pytest.mark.asyncio
async def test_llm_intent_draft_schema_validation():
    with pytest.raises(Exception):
        LLMIntentDraft.model_validate({"domain": "nope", "action": "x"})
    draft = LLMIntentDraft.model_validate(
        {
            "domain": "memory",
            "action": "memory.retrieve",
            "confidence": 0.8,
            "target_service": "memory",
            "payload": {"approved": True},
        }
    )
    assert "approved" not in draft.payload


@pytest.mark.asyncio
async def test_project_context_on_route(db_session: AsyncSession):
    project = Project(name="Ctx")
    db_session.add(project)
    await db_session.flush()
    service = AssistantService(db_session)
    conv = await service.create_conversation(user_id=None, project_id=project.id)
    result = await service.post_message(
        conv.id,
        text="What is the status of recent executions?",
        user_id=None,
        client_request_id="m2-status",
    )
    assert result["intent_route"]["action"] in {"execution.status", "conversation.reply"}
    # Must not invent an awaiting_approval session from a status question
    if result["intent_route"]["action"] == "execution.status":
        assert result.get("pending_action", {}).get("kind") != "execution_awaiting_approval"
