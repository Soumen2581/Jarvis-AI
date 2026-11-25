"""JARVIS extensibility foundation tests."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.ai.router import ModelRouter
from app.services.approvals import ApprovalAction, requires_approval
from app.services.intent import DeveloperIntentRouter
from app.interfaces.intent import IntentRequest
from app.tools.registry import get_tool, list_tools
from app.services.tool_executor import RegistryToolExecutor
from app.interfaces.tools import ToolInvocation


@pytest.mark.asyncio
async def test_tools_catalog_endpoint(client: AsyncClient) -> None:
    response = await client.get("/api/v1/tools")
    assert response.status_code == 200
    tools = response.json()
    assert len(tools) >= 10
    assert any(t["id"] == "shell" and t["enabled"] is False for t in tools)


@pytest.mark.asyncio
async def test_tool_invoke_does_not_fabricate(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/tools/invoke",
        json={"tool_id": "shell", "dry_run": False, "arguments": {"cmd": "rm -rf /"}},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["executed"] is False
    assert body["ok"] is False


@pytest.mark.asyncio
async def test_intent_routes_developer_by_default(client: AsyncClient) -> None:
    project = (await client.post("/api/v1/projects", json={"name": "Jarvis Proj"})).json()
    response = await client.post(
        "/api/v1/jarvis/intent",
        json={"text": "Add authentication to the API", "project_id": project["id"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["domain"] == "developer"
    assert body["target_service"] == "orchestrator"
    assert body["requires_approval"] is True


@pytest.mark.asyncio
async def test_global_memory_requires_approval_flag(client: AsyncClient) -> None:
    denied = await client.post(
        "/api/v1/memory",
        json={
            "scope": "global",
            "title": "Prefer TypeScript",
            "content": "User prefers TypeScript for new services",
            "approve_global": False,
        },
    )
    assert denied.status_code == 422

    ok = await client.post(
        "/api/v1/memory",
        json={
            "scope": "global",
            "title": "Prefer TypeScript",
            "content": "User prefers TypeScript for new services",
            "approve_global": True,
            "category": "convention",
        },
    )
    assert ok.status_code == 201
    assert ok.json()["scope"] == "global"
    assert ok.json()["project_id"] is None


@pytest.mark.asyncio
async def test_approvals_catalog(client: AsyncClient) -> None:
    response = await client.get("/api/v1/jarvis/approvals")
    assert response.status_code == 200
    actions = {p["action"] for p in response.json()}
    assert "execution.start" in actions
    assert "computer.control" in actions


def test_shell_tool_is_disabled_in_registry() -> None:
    shell = get_tool("shell")
    assert shell is not None
    assert shell.enabled is False
    assert shell.requires_approval is True


def test_approval_defaults_fail_closed() -> None:
    assert requires_approval(ApprovalAction.FORCE_PUSH) is True
    assert requires_approval("not.a.real.action") is True


@pytest.mark.asyncio
async def test_intent_router_memory_phrase() -> None:
    route = await DeveloperIntentRouter().route(
        IntentRequest(text="Please remember that I like concise commit messages")
    )
    assert route.domain.value == "memory"


@pytest.mark.asyncio
async def test_tool_executor_permission_check() -> None:
    result = await RegistryToolExecutor().invoke(
        ToolInvocation(
            tool_id="fs_write",
            agent_id="security",  # read-only agent
            dry_run=False,
            arguments={"path": "x.py"},
        )
    )
    assert result.executed is False
    assert result.ok is False


def test_model_router_tier_selection_without_keys() -> None:
    router = ModelRouter()
    # With no keys, select_for_tier should raise
    with pytest.raises(RuntimeError, match="No AI provider"):
        router.select_for_tier("standard")


def test_tool_catalog_non_empty() -> None:
    assert len(list_tools()) > 0
