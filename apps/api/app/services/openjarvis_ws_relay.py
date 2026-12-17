"""Supervised WebSocket relay from OpenJarvis WS /v1/agents/events to JarvisEventHub (C3 / P2-4)."""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

from app.core.logging import get_logger
from app.schemas.jarvis_platform import AssistantOrbState
from app.services.realtime_hub import JarvisEventHub, get_event_hub

logger = get_logger("devos.openjarvis_ws_relay")

_EVENT_MAP: dict[str, tuple[str, AssistantOrbState | None]] = {
    "inference_start": ("agent.inference_started", AssistantOrbState.REASONING),
    "inference_end": ("agent.inference_completed", None),
    "tool_call_start": ("agent.tool_started", AssistantOrbState.EXECUTING_TOOL),
    "tool_call_end": ("agent.tool_completed", AssistantOrbState.REASONING),
    "agent_turn_start": ("agent.started", AssistantOrbState.REASONING),
    "agent_turn_end": ("agent.completed", AssistantOrbState.IDLE),
    "trace_step": ("agent.trace_step", None),
    "trace_complete": ("agent.trace_completed", AssistantOrbState.IDLE),
    "tool_timeout": ("agent.error", AssistantOrbState.ERROR),
    "capability_denied": ("agent.security_block", AssistantOrbState.ERROR),
    "security_block": ("agent.security_block", AssistantOrbState.ERROR),
}


def build_ws_subprotocols(api_key: str) -> list[str]:
    """Build OpenJarvis AuthMiddleware WebSocket subprotocol list."""
    key = api_key.strip()
    if not key:
        return ["openjarvis.auth.v1"]
    encoded = base64.urlsafe_b64encode(key.encode("utf-8")).decode("ascii").rstrip("=")
    return ["openjarvis.auth.v1", f"openjarvis.key.b64url.{encoded}"]


def build_ws_url(base_url: str) -> str:
    trimmed = base_url.strip().rstrip("/")
    if trimmed.startswith("https://"):
        return f"wss://{trimmed[8:]}/v1/agents/events"
    if trimmed.startswith("http://"):
        return f"ws://{trimmed[7:]}/v1/agents/events"
    return f"ws://{trimmed}/v1/agents/events"


def map_openjarvis_event(
    raw: dict[str, Any],
) -> tuple[str, dict[str, Any], AssistantOrbState | None]:
    """Translate an OpenJarvis EventBus JSON frame into (sse_event, payload, orb_state)."""
    event_type = str(raw.get("type") or raw.get("event") or "unknown").strip().lower()
    sse_name, orb_state = _EVENT_MAP.get(event_type, (f"openjarvis.{event_type}", None))
    data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    payload: dict[str, Any] = {
        "source": "openjarvis",
        "upstream_event": event_type,
        **data,
    }
    for key in ("agent_id", "trace_id", "tool", "tool_name", "error", "status"):
        if key in raw and key not in payload:
            payload[key] = raw[key]
    return sse_name, payload, orb_state


def dispatch_openjarvis_frame(raw_text: str, hub: JarvisEventHub | None = None) -> bool:
    """Parse and publish a single OpenJarvis WS JSON frame to JarvisEventHub."""
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        return False
    if not isinstance(parsed, dict):
        return False
    target = hub or get_event_hub()
    sse_name, payload, orb_state = map_openjarvis_event(parsed)
    target.publish(sse_name, payload)
    if orb_state is not None:
        detail = str(payload.get("tool") or payload.get("tool_name") or payload.get("agent_id") or "")
        target.set_orb_state(orb_state, detail=detail or None)
    return True


class OpenJarvisWSRelay:
    """Background supervisor relaying OpenJarvis WS events with exponential backoff."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        hub: JarvisEventHub | None = None,
        max_backoff_seconds: float = 30.0,
    ) -> None:
        self.ws_url = build_ws_url(base_url)
        self.subprotocols = build_ws_subprotocols(api_key)
        self.hub = hub or get_event_hub()
        self.max_backoff_seconds = max_backoff_seconds
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run(), name="openjarvis-ws-relay")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _run(self) -> None:
        try:
            import websockets
        except ImportError:
            logger.warning("openjarvis_ws_relay_skipped_missing_websockets")
            return

        attempt = 0
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(
                    self.ws_url,
                    subprotocols=self.subprotocols,  # type: ignore[arg-type]
                    ping_interval=20,
                    ping_timeout=10,
                ) as ws:
                    attempt = 0
                    logger.info("openjarvis_ws_relay_connected", url=self.ws_url)
                    async for frame in ws:
                        if self._stop_event.is_set():
                            break
                        if isinstance(frame, (bytes, bytearray)):
                            frame = frame.decode("utf-8", errors="replace")
                        dispatch_openjarvis_frame(frame, self.hub)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                delay = min(self.max_backoff_seconds, float(2 ** min(attempt, 5)))
                attempt += 1
                logger.debug(
                    "openjarvis_ws_relay_disconnected",
                    error=exc.__class__.__name__,
                    retry_in_seconds=delay,
                )
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                except TimeoutError:
                    continue
