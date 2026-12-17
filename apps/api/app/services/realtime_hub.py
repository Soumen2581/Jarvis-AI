"""Single multiplexed real-time SSE hub for DevOS JARVIS.

Extends DevOS's existing SSE pattern (rather than adding a competing protocol)
to stream assistant orb state, voice events, agent progress, tool executions,
and runtime notifications with monotonic event IDs, replay on Last-Event-ID,
and periodic heartbeats.
"""

from __future__ import annotations

import asyncio
import json
from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.schemas.jarvis_platform import AssistantOrbState

_OPERATOR_ONLY_EVENTS = frozenset(
    {
        "voice.transcription_completed",
        "voice.transcription_started",
        "voice.error",
    }
)


@dataclass(frozen=True)
class HubEvent:
    id: int
    event: str
    data: dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    visibility: str = "all"  # "all" | "operator"
    owner_user_id: str | None = None

    def to_sse(self) -> str:
        payload = json.dumps({"id": self.id, "timestamp": self.timestamp, **self.data})
        return f"id: {self.id}\nevent: {self.event}\ndata: {payload}\n\n"

    def visible_to(self, *, role: str, user_id: str | None) -> bool:
        if self.visibility == "operator" and role != "operator":
            return False
        return not (
            self.owner_user_id is not None
            and user_id is not None
            and self.owner_user_id != user_id
        )


class JarvisEventHub:
    """In-process bounded pub/sub hub tracking live orb state and voice heartbeat."""

    def __init__(self, *, history_size: int = 100) -> None:
        self._seq = 0
        self._history: deque[HubEvent] = deque(maxlen=history_size)
        self._subscribers: set[asyncio.Queue[HubEvent]] = set()
        self.orb_state: AssistantOrbState = AssistantOrbState.IDLE
        self.orb_detail: str | None = None
        self.last_voice_heartbeat: datetime | None = None
        self.active_conversation_id: str | None = None
        self._cancel_events: dict[str, asyncio.Event] = {}

    def publish(
        self,
        event: str,
        data: dict[str, Any] | None = None,
        *,
        visibility: str | None = None,
        owner_user_id: str | None = None,
    ) -> HubEvent:
        self._seq += 1
        eff_visibility = visibility or (
            "operator" if event in _OPERATOR_ONLY_EVENTS else "all"
        )
        item = HubEvent(
            id=self._seq,
            event=event,
            data=dict(data or {}),
            visibility=eff_visibility,
            owner_user_id=owner_user_id,
        )
        self._history.append(item)
        for queue in list(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:
                pass
        return item

    def set_orb_state(
        self,
        state: AssistantOrbState,
        *,
        detail: str | None = None,
        audio_level: float | None = None,
    ) -> HubEvent:
        self.orb_state = state
        self.orb_detail = detail if state not in {AssistantOrbState.IDLE, AssistantOrbState.OFFLINE} else None
        payload: dict[str, Any] = {"state": state.value}
        if self.orb_detail is not None:
            payload["detail"] = self.orb_detail
        if audio_level is not None:
            payload["audio_level"] = audio_level
        return self.publish("assistant.state", payload)

    def record_voice_heartbeat(self) -> None:
        self.last_voice_heartbeat = datetime.now(UTC)

    def voice_daemon_online(self, *, ttl_seconds: float = 30.0) -> bool:
        if self.last_voice_heartbeat is None:
            return False
        age = (datetime.now(UTC) - self.last_voice_heartbeat).total_seconds()
        return age <= ttl_seconds

    def register_cancel_token(self, session_key: str) -> asyncio.Event:
        ev = asyncio.Event()
        self._cancel_events[session_key] = ev
        return ev

    def trigger_cancel(self, session_key: str | None = None) -> int:
        """Signal cancellation for one session or all active sessions."""
        count = 0
        if session_key is not None:
            ev = self._cancel_events.get(session_key)
            if ev is not None and not ev.is_set():
                ev.set()
                count += 1
            return count
        for ev in list(self._cancel_events.values()):
            if not ev.is_set():
                ev.set()
                count += 1
        return count

    def clear_cancel_token(self, session_key: str) -> None:
        self._cancel_events.pop(session_key, None)

    def replay_since(self, last_event_id: int | None) -> list[HubEvent]:
        if last_event_id is None:
            return []
        return [ev for ev in self._history if ev.id > last_event_id]

    async def subscribe(
        self,
        *,
        last_event_id: int | None = None,
        heartbeat_seconds: float = 15.0,
        principal_role: str = "operator",
        principal_user_id: str | None = None,
    ) -> AsyncIterator[str]:
        queue: asyncio.Queue[HubEvent] = asyncio.Queue(maxsize=64)
        self._subscribers.add(queue)
        try:
            # Always emit an initial snapshot of the current orb state (including detail when active)
            snap_data: dict[str, Any] = {"state": self.orb_state.value, "snapshot": True}
            if self.orb_detail is not None:
                snap_data["detail"] = self.orb_detail
            snapshot = HubEvent(
                id=self._seq,
                event="assistant.state",
                data=snap_data,
            )
            yield snapshot.to_sse()
            for missed in self.replay_since(last_event_id):
                if missed.visible_to(role=principal_role, user_id=principal_user_id):
                    yield missed.to_sse()
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                    if item.visible_to(role=principal_role, user_id=principal_user_id):
                        yield item.to_sse()
                except TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            self._subscribers.discard(queue)

    def reset(self) -> None:
        self._seq = 0
        self._history.clear()
        self._subscribers.clear()
        self.orb_state = AssistantOrbState.IDLE
        self.orb_detail = None
        self.last_voice_heartbeat = None
        self.active_conversation_id = None
        self._cancel_events.clear()


_hub = JarvisEventHub()


def get_event_hub() -> JarvisEventHub:
    return _hub
