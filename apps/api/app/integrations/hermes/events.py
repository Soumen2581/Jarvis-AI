"""Translate Hermes Agent v1.0.6 `/v1/runs/{id}/events` frames into DevOS SSE events."""

from __future__ import annotations

from typing import Any

from app.schemas.jarvis_platform import AssistantOrbState
from app.services.realtime_hub import JarvisEventHub, get_event_hub

_HERMES_EVENT_MAP: dict[str, tuple[str, AssistantOrbState | None]] = {
    "run.queued": ("agent.queued", AssistantOrbState.PROCESSING),
    "run.started": ("agent.started", AssistantOrbState.REASONING),
    "run.running": ("agent.started", AssistantOrbState.REASONING),
    "message.delta": ("agent.message_delta", AssistantOrbState.REASONING),
    "tool.started": ("agent.tool_started", AssistantOrbState.EXECUTING_TOOL),
    "tool.completed": ("agent.tool_completed", AssistantOrbState.REASONING),
    "subagent.start": ("agent.subagent_started", AssistantOrbState.REASONING),
    "subagent.complete": ("agent.subagent_completed", AssistantOrbState.REASONING),
    "approval.request": ("agent.approval_required", AssistantOrbState.INTERRUPTED),
    "approval.responded": ("agent.approval_responded", AssistantOrbState.REASONING),
    "run.steered": ("agent.steered", AssistantOrbState.REASONING),
    "run.stopping": ("agent.stopping", AssistantOrbState.INTERRUPTED),
    "run.interrupted": ("agent.cancelled", AssistantOrbState.INTERRUPTED),
    "run.cancelled": ("agent.cancelled", AssistantOrbState.INTERRUPTED),
    "run.completed": ("agent.completed", AssistantOrbState.IDLE),
    "run.failed": ("agent.error", AssistantOrbState.ERROR),
    "run.error": ("agent.error", AssistantOrbState.ERROR),
}


def map_hermes_event(
    raw_event: dict[str, Any],
    *,
    event_name_hint: str | None = None,
) -> tuple[str, dict[str, Any], AssistantOrbState | None]:
    """Map a parsed Hermes SSE run event to `(devos_sse_event, payload, orb_state)`."""
    event_type = str(
        raw_event.get("event")
        or raw_event.get("type")
        or event_name_hint
        or "unknown"
    ).strip()
    sse_name, orb_state = _HERMES_EVENT_MAP.get(
        event_type,
        (f"hermes.{event_type}", None),
    )
    payload: dict[str, Any] = {
        "runtime": "hermes",
        "hermes_event": event_type,
        **raw_event,
    }
    return sse_name, payload, orb_state


def publish_hermes_event(
    raw_event: dict[str, Any],
    *,
    event_name_hint: str | None = None,
    hub: JarvisEventHub | None = None,
) -> tuple[str, dict[str, Any]]:
    """Publish a mapped Hermes run event (and orb state transition) to DevOS JarvisEventHub."""
    target = hub or get_event_hub()
    sse_name, payload, orb_state = map_hermes_event(raw_event, event_name_hint=event_name_hint)
    if orb_state is not None:
        detail_parts = [
            str(payload.get(k))
            for k in ("tool", "tool_name", "specialist", "skill", "subagent_id", "agent_id", "subagent", "run_id")
            if payload.get(k)
        ]
        detail = f"hermes · {' · '.join(detail_parts[:2])}" if detail_parts else f"hermes · {sse_name}"
        target.set_orb_state(orb_state, detail=detail[:160])
    # Skip flooding the global SSE event ring with per-token deltas; those stream on /runs/{id}/events.
    if sse_name != "agent.message_delta":
        target.publish(sse_name, payload)
    return sse_name, payload
