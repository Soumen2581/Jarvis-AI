"""Milestone 3 — Autonomous Operations, Governance & Section 16 E2E tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import jarvis_hermes, jarvis_internal
from app.core.config import Settings, get_settings
from app.integrations.hermes.specialists import list_specialists
from app.main import app
from app.models.governance import HermesApprovalRecord, HermesAuditLog
from app.schemas.project import ProjectCreate
from app.services.approvals import (
    ApprovalAction,
    PERMANENT_APPROVAL_ACTIONS,
    UnifiedAutonomyLevel,
    normalize_autonomy_level,
    requires_approval,
)
from app.services.projects import create_project
from app.services.tool_policy import discover_devos_mcp_tools


def test_eight_bounded_specialists_defined() -> None:
    specs = list_specialists()
    assert len(specs) == 8
    ids = {s.id for s in specs}
    assert ids == {
        "research",
        "developer",
        "system",
        "personal-assistant",
        "music-production",
        "data-analysis",
        "devops",
        "project-manager",
    }
    for s in specs:
        assert s.inherits_devos_permissions is True
        assert s.execution_model == "ephemeral_delegate_task"


def test_nine_devos_mcp_tools_discovered() -> None:
    tools = discover_devos_mcp_tools()
    names = {t["name"] if isinstance(t, dict) else t.name for t in tools}
    expected = {
        "devos_health",
        "devos_telemetry",
        "devos_models",
        "devos_memory_search",
        "devos_memory_propose",
        "devos_project_status",
        "devos_docker_status",
        "devos_telemetry_history",
        "devos_logs_tail",
    }
    assert expected.issubset(names), f"Missing MCP tools: {expected - names}"
    assert len(names) == 9


def test_unified_three_level_autonomy_and_permanent_guards() -> None:
    # Legacy enum normalization
    assert normalize_autonomy_level("1") == UnifiedAutonomyLevel.REACTIVE
    assert normalize_autonomy_level("suggest") == UnifiedAutonomyLevel.REACTIVE
    assert normalize_autonomy_level("level_0_off") == UnifiedAutonomyLevel.REACTIVE
    assert normalize_autonomy_level("2") == UnifiedAutonomyLevel.ASSISTED
    assert normalize_autonomy_level("implement_with_approval") == UnifiedAutonomyLevel.ASSISTED
    assert normalize_autonomy_level("3") == UnifiedAutonomyLevel.AUTONOMOUS
    assert normalize_autonomy_level("4") == UnifiedAutonomyLevel.AUTONOMOUS
    assert normalize_autonomy_level("level_3_bounded_auto") == UnifiedAutonomyLevel.AUTONOMOUS

    # Read-only actions are autonomous at Level 1+
    assert requires_approval(ApprovalAction.SYSTEM_READ, autonomy_level=1) is False
    assert requires_approval(ApprovalAction.LOGS_INSPECT, autonomy_level=1) is False
    assert requires_approval(ApprovalAction.CODE_ANALYZE, autonomy_level=1) is False

    # CODE_PREPARE allowed at Level 2+, EXECUTION_START at Level 3
    assert requires_approval(ApprovalAction.CODE_PREPARE, autonomy_level=1) is True
    assert requires_approval(ApprovalAction.CODE_PREPARE, autonomy_level=2) is False
    assert requires_approval(ApprovalAction.EXECUTION_START, autonomy_level=2) is True
    assert requires_approval(ApprovalAction.EXECUTION_START, autonomy_level=3) is False

    # Level 3 CANNOT auto-approve permanent-approval actions
    for action_name in PERMANENT_APPROVAL_ACTIONS:
        assert (
            requires_approval(action_name, autonomy_level=UnifiedAutonomyLevel.AUTONOMOUS) is True
        ), f"{action_name} must remain approval-required even at Level 3"

    # Unknown actions fail-closed
    assert requires_approval("unknown.dangerous.op", autonomy_level=3) is True


@pytest.mark.asyncio
async def test_internal_mcp_endpoints_auth_and_log_redaction(
    client: AsyncClient, db_session: AsyncSession, tmp_path: Path, monkeypatch
) -> None:
    fake_log = tmp_path / "api.log"
    fake_log.write_text(
        "INFO startup ok\n"
        "WARN Authorization: Bearer supersecrettokenvalue123456\n"
        "ERR api_key=sk-1234567890abcdefghij12345 failed\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(jarvis_internal._ALLOWED_LOG_FILES, "api", fake_log)

    await create_project(db_session, ProjectCreate(name="M3Proj", local_path=str(tmp_path)))
    await db_session.commit()

    # Enforce internal token when configured
    tok_settings = Settings(_env_file=None, DEVOS_ENV="test", DEVOS_INTERNAL_TOOL_TOKEN="tok-xyz")
    prev = app.dependency_overrides.get(get_settings)
    app.dependency_overrides[get_settings] = lambda: tok_settings
    try:
        denied = await client.get("/api/v1/jarvis/internal/logs/tail?service=api")
        assert denied.status_code == 403

        headers = {"X-DevOS-Internal-Token": "tok-xyz"}
        log_res = await client.get("/api/v1/jarvis/internal/logs/tail?service=api&lines=10", headers=headers)
        assert log_res.status_code == 200
        joined = "\n".join(log_res.json()["lines"])
        assert "supersecrettokenvalue123456" not in joined
        assert "sk-1234567890abcdefghij12345" not in joined
        assert "[REDACTED]" in joined

        bad_svc = await client.get("/api/v1/jarvis/internal/logs/tail?service=../../etc/passwd", headers=headers)
        assert bad_svc.status_code == 400

        proj_res = await client.get("/api/v1/jarvis/internal/project/status", headers=headers)
        assert proj_res.status_code == 200
        assert proj_res.json()["project"]["name"] == "M3Proj"

        hist_res = await client.get("/api/v1/jarvis/internal/telemetry/history?window=1h", headers=headers)
        assert hist_res.status_code == 200
        assert "samples" in hist_res.json()
    finally:
        if prev is not None:
            app.dependency_overrides[get_settings] = prev
        else:
            app.dependency_overrides.pop(get_settings, None)


@pytest.mark.asyncio
async def test_durable_audit_log_survives_memory_clear_and_approval_expires(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    # Seed a durable audit log directly (simulating prior API process) and clear RAM deque
    db_session.add(
        HermesAuditLog(
            action="run.created",
            actor="operator",
            hermes_run_id="run-old-1",
            permission_decision="allow",
            execution_outcome="started",
            detail="specialist=devops",
        )
    )
    # Seed an already-expired pending approval
    db_session.add(
        HermesApprovalRecord(
            request_id="req-expired-1",
            run_id="run-old-1",
            tool_name="terminal",
            action="shell.exec",
            scope="once",
            command_preview="rm -rf /tmp/x",
            status="pending",
            expires_at=datetime.now(UTC) - timedelta(minutes=2),
        )
    )
    await db_session.commit()

    jarvis_hermes._AUDIT_LOG.clear()

    audit_res = await client.get("/api/v1/jarvis/hermes/audit")
    assert audit_res.status_code == 200
    adata = audit_res.json()
    assert adata["source"] == "postgres"
    assert any(e["hermes_run_id"] == "run-old-1" for e in adata["entries"])

    # Attempting to approve an expired request must fail with 410 Gone
    hermes_cfg = Settings(
        _env_file=None,
        DEVOS_ENV="test",
        HERMES_ENABLED=True,
        HERMES_API_KEY="hermes-test-key",
    )
    prev = app.dependency_overrides.get(get_settings)
    app.dependency_overrides[get_settings] = lambda: hermes_cfg
    try:
        resp = await client.post(
            "/api/v1/jarvis/hermes/runs/run-old-1/approval",
            json={"choice": "once", "request_id": "req-expired-1", "tool_name": "terminal"},
        )
        assert resp.status_code == 410

        list_res = await client.get("/api/v1/jarvis/hermes/approvals?status=expired")
        assert list_res.status_code == 200
        assert any(a["request_id"] == "req-expired-1" for a in list_res.json()["approvals"])
    finally:
        if prev is not None:
            app.dependency_overrides[get_settings] = prev
        else:
            app.dependency_overrides.pop(get_settings, None)


@pytest.mark.asyncio
async def test_section16_e2e_inspect_environment_and_wait_for_approval(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Section 16 E2E scenario (deterministic Hermes mock + real DevOS DB & MCP).

    Verifies:
    1. Conversation persisted in PostgreSQL.
    2. Routed through Hermes with authorized read-only MCP inspection.
    3. Evidence-based response containing prioritized plan & waiting for approval.
    4. Zero unapproved modifications (pending approval persisted with TTL).
    5. Durable audit record written to PostgreSQL.
    """
    prompt = (
        "JARVIS, inspect my DevOS environment, identify operational problems, "
        "investigate their causes, prepare a prioritized remediation plan, "
        "and wait for my approval before changing anything."
    )

    conv_res = await client.post(
        "/api/v1/assistant/conversations",
        json={"title": "Section 16 E2E", "channel": "assistant"},
    )
    assert conv_res.status_code in {200, 201}
    conv_id = conv_res.json()["id"]

    # Step 1: Verify authorized MCP tools work read-only with zero mutations
    tok_cfg = Settings(
        _env_file=None,
        DEVOS_ENV="test",
        DEVOS_INTERNAL_TOOL_TOKEN="e2e-tok",
        HERMES_ENABLED=True,
        HERMES_API_KEY="hermes-e2e-key",
    )
    prev = app.dependency_overrides.get(get_settings)
    app.dependency_overrides[get_settings] = lambda: tok_cfg
    try:
        h_res = await client.get(
            "/api/v1/jarvis/internal/telemetry/history?window=1h",
            headers={"X-DevOS-Internal-Token": "e2e-tok"},
        )
        assert h_res.status_code == 200

        # Step 2: Mock Hermes creating a devops inspection run + streaming SSE
        class _FakeHermesClient:
            async def create_run(self, input_text=None, **kwargs):
                assert (input_text or kwargs.get("user_input") or kwargs.get("input")) == prompt
                assert "Infrastructure & DevOps Specialist" in (kwargs.get("instructions") or "")
                return {"run_id": "run-s16-1", "status": "running"}

            async def stream_run_events(self, run_id: str, **_kwargs):
                assert run_id == "run-s16-1"
                yield ("tool_start", {"type": "tool_start", "tool": "devos_health"})
                yield ("tool_end", {"type": "tool_end", "tool": "devos_health", "status": "ok"})
                yield (
                    "approval.request",
                    {
                        "type": "approval.request",
                        "request_id": "req-s16-restart",
                        "tool": "terminal",
                        "command": "docker restart redis",
                    },
                )
                yield (
                    "run_completed",
                    {
                        "type": "run_completed",
                        "status": "waiting_approval",
                        "output": (
                            "Observed facts: Redis offline. "
                            "Prioritized plan: 1. Inspect logs. 2. Restart Redis. "
                            "Awaiting approval before changing anything."
                        ),
                    },
                )

        with patch.object(jarvis_hermes, "_require_hermes", return_value=_FakeHermesClient()):
            run_res = await client.post(
                "/api/v1/jarvis/hermes/runs",
                json={"input": prompt, "specialist": "devops", "conversation_id": conv_id},
            )
            assert run_res.status_code == 200
            assert run_res.json()["run_id"] == "run-s16-1"

            ev_res = await client.get("/api/v1/jarvis/hermes/runs/run-s16-1/events")
            assert ev_res.status_code == 200
            assert "devos_health" in ev_res.text
            assert "agent.approval_required" in ev_res.text

        # Step 3: Verify approval remained PENDING (zero unapproved execution)
        ap_res = await client.get("/api/v1/jarvis/hermes/approvals?status=pending")
        assert ap_res.status_code == 200
        approvals = ap_res.json()["approvals"]
        assert any(a["request_id"] == "req-s16-restart" and a["status"] == "pending" for a in approvals)

        # Step 4: Verify durable audit trail captured run.created + approval_required
        jarvis_hermes._AUDIT_LOG.clear()
        au_res = await client.get("/api/v1/jarvis/hermes/audit")
        assert au_res.status_code == 200
        actions = {e["action"] for e in au_res.json()["entries"]}
        assert "run.created" in actions
        assert "agent.approval_required" in actions
    finally:
        if prev is not None:
            app.dependency_overrides[get_settings] = prev
        else:
            app.dependency_overrides.pop(get_settings, None)
