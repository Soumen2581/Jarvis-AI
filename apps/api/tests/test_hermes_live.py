"""Opt-in live integration tests against running DevOS API + Hermes Agent.

Kept strictly separate from mocked unit tests. Run with:
    RUN_LIVE_HERMES=1 .venv/bin/pytest -q tests/test_hermes_live.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_HERMES") != "1",
    reason="Set RUN_LIVE_HERMES=1 to run live integration tests against DevOS + Hermes.",
)

DEVOS_URL = os.getenv("LIVE_DEVOS_URL", "http://127.0.0.1:8100").rstrip("/")
HERMES_URL = os.getenv("LIVE_HERMES_URL", "http://127.0.0.1:8642").rstrip("/")

PHASE2_PROMPT = (
    "Hello JARVIS. Identify yourself, explain which runtime and model are currently "
    "handling this conversation, and confirm whether you can execute approved tools."
)


def _read_env_key(name: str) -> str:
    env_val = os.getenv(name, "").strip()
    if env_val:
        return env_val
    env_file = Path(__file__).resolve().parents[3] / ".env"
    if not env_file.exists():
        return ""
    for line in env_file.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith(f"{name}="):
            return s.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


@pytest.mark.asyncio
async def test_live_devos_hermes_health_and_skills() -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        health = await client.get(f"{DEVOS_URL}/api/v1/jarvis/health")
        assert health.status_code == 200
        hdata = health.json()
        assert hdata["active_runtime"] == "hermes"
        services = {s["name"]: s["status"] for s in hdata["services"]}
        assert services["devos_api"] == "ok"
        assert services["hermes"] == "ok"

        skills = await client.get(f"{DEVOS_URL}/api/v1/jarvis/hermes/skills")
        assert skills.status_code == 200
        sdata = skills.json()
        assert sdata["source"] == "hermes"
        names = {s["name"] for s in sdata["skills"]}
        assert {
            "personal-assistant",
            "developer",
            "research",
            "system-admin",
            "music-production",
            "devos-management",
        }.issubset(names)


@pytest.mark.asyncio
async def test_live_hermes_auth_enforced() -> None:
    key = _read_env_key("HERMES_API_KEY")
    assert key, "HERMES_API_KEY must be configured in env or .env"
    async with httpx.AsyncClient(timeout=10.0) as client:
        unauth = await client.get(f"{HERMES_URL}/v1/models")
        assert unauth.status_code == 401
        auth = await client.get(f"{HERMES_URL}/v1/models", headers={"Authorization": f"Bearer {key}"})
        assert auth.status_code == 200
        assert any(m["id"] == "jarvis-hermes" for m in auth.json().get("data", []))


@pytest.mark.asyncio
async def test_live_hermes_run_submission_and_terminal_sse() -> None:
    """Verify DevOS -> Hermes -> SSE reaches a terminal event (completed or error when no model)."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{DEVOS_URL}/api/v1/jarvis/hermes/runs",
            json={"input": PHASE2_PROMPT, "conversation_id": "live-test-phase2"},
        )
        assert resp.status_code == 200
        run_id = resp.json().get("run_id") or resp.json().get("id")
        assert run_id

        seen_events: list[tuple[str, dict]] = []
        current_event = "message"
        async with client.stream("GET", f"{DEVOS_URL}/api/v1/jarvis/hermes/runs/{run_id}/events") as stream:
            assert stream.status_code == 200
            async for line in stream.aiter_lines():
                if line.startswith("event:"):
                    current_event = line[6:].strip()
                elif line.startswith("data:"):
                    raw = line[5:].strip()
                    if not raw:
                        continue
                    parsed = json.loads(raw)
                    seen_events.append((current_event, parsed))
                    if current_event in {"agent.completed", "agent.error", "agent.cancelled"}:
                        break

        assert seen_events, "Expected at least one SSE event from Hermes run"
        last_event, last_payload = seen_events[-1]
        assert last_event in {"agent.completed", "agent.error"}
        assert last_payload.get("runtime") == "hermes"

        # Verify orb is never left stuck in processing after a terminal run event
        async with client.stream("GET", f"{DEVOS_URL}/api/v1/jarvis/stream") as snap_stream:
            async for line in snap_stream.aiter_lines():
                if line.startswith("data:"):
                    snap = json.loads(line[5:].strip())
                    assert snap.get("snapshot") is True
                    assert snap.get("state") != "processing"
                    break
