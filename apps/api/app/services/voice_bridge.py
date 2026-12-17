"""Desktop voice adapter bridge service.

Routes voice events from isair/jarvis (or any compatible voice frontend) into
DevOS's single real-time hub and unified assistant conversation pipeline.
Never creates a parallel conversation engine or executes MCP tools directly.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.schemas.jarvis_platform import AssistantOrbState, VoiceEvent, VoiceEventType
from app.services.realtime_hub import JarvisEventHub, get_event_hub

TranscriptDispatcher = Callable[[VoiceEvent], Awaitable[dict[str, Any]]]

# Bounded recent client_request_id set for voice event deduplication (P1-5 / C5).
_seen_request_ids: deque[str] = deque(maxlen=512)


def reset_voice_dedup_cache() -> None:
    _seen_request_ids.clear()

_EVENT_TO_ORB: dict[VoiceEventType, AssistantOrbState] = {
    VoiceEventType.VOICE_LISTENING: AssistantOrbState.LISTENING,
    VoiceEventType.VOICE_WAKE_DETECTED: AssistantOrbState.LISTENING,
    VoiceEventType.VOICE_TRANSCRIPTION_STARTED: AssistantOrbState.PROCESSING,
    VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED: AssistantOrbState.PROCESSING,
    VoiceEventType.ASSISTANT_THINKING: AssistantOrbState.REASONING,
    VoiceEventType.ASSISTANT_SPEAKING: AssistantOrbState.SPEAKING,
    VoiceEventType.ASSISTANT_INTERRUPTED: AssistantOrbState.INTERRUPTED,
    VoiceEventType.VOICE_ERROR: AssistantOrbState.ERROR,
}


class VoiceEventAck(BaseModel):
    accepted: bool
    event: VoiceEventType
    orb_state: AssistantOrbState
    cancelled_count: int = 0
    conversation_id: UUID | None = None
    reply_text: str | None = None
    reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


async def handle_voice_event(
    event: VoiceEvent,
    *,
    settings: Settings | None = None,
    hub: JarvisEventHub | None = None,
    dispatch_transcript: TranscriptDispatcher | None = None,
    owner_user_id: str | None = None,
) -> VoiceEventAck:
    """Process one normalized voice event from the desktop voice adapter."""
    cfg = settings or get_settings()
    ev_hub = hub or get_event_hub()
    ev_hub.record_voice_heartbeat()

    if event.event == VoiceEventType.VOICE_WAKE_DETECTED and not cfg.wake_word_enabled:
        return VoiceEventAck(
            accepted=False,
            event=event.event,
            orb_state=ev_hub.orb_state,
            reason="wake_word_disabled",
        )

    if event.client_request_id:
        if event.client_request_id in _seen_request_ids:
            return VoiceEventAck(
                accepted=True,
                event=event.event,
                orb_state=ev_hub.orb_state,
                conversation_id=event.conversation_id,
                reason="duplicate_ignored",
            )
        _seen_request_ids.append(event.client_request_id)

    ev_hub.publish(
        event.event.value,
        event.model_dump(mode="json", exclude_none=True),
        owner_user_id=owner_user_id,
    )

    target_state = _EVENT_TO_ORB.get(event.event, AssistantOrbState.IDLE)
    ev_hub.set_orb_state(
        target_state,
        detail=event.error or event.wake_word,
        audio_level=event.audio_level,
    )

    if event.event == VoiceEventType.ASSISTANT_INTERRUPTED:
        cancelled = ev_hub.trigger_cancel(event.session_id)
        return VoiceEventAck(
            accepted=True,
            event=event.event,
            orb_state=AssistantOrbState.INTERRUPTED,
            cancelled_count=cancelled,
        )

    if event.event == VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED:
        transcript = (event.transcript or "").strip()
        if not transcript:
            ev_hub.set_orb_state(AssistantOrbState.IDLE)
            return VoiceEventAck(
                accepted=False,
                event=event.event,
                orb_state=AssistantOrbState.IDLE,
                reason="empty_transcript_ignored",
            )
        if not event.dispatch or dispatch_transcript is None:
            ev_hub.set_orb_state(AssistantOrbState.IDLE)
            return VoiceEventAck(
                accepted=True,
                event=event.event,
                orb_state=AssistantOrbState.IDLE,
                conversation_id=event.conversation_id,
                reason="telemetry_only" if not event.dispatch else "recorded_without_dispatch",
            )
        ev_hub.set_orb_state(AssistantOrbState.REASONING, detail="Processing voice turn")
        try:
            result = await dispatch_transcript(event)
        except Exception as exc:
            ev_hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
            raise
        reply = result.get("reply_text")
        conv_id = result.get("conversation_id") or event.conversation_id
        ev_hub.set_orb_state(AssistantOrbState.IDLE)
        return VoiceEventAck(
            accepted=True,
            event=event.event,
            orb_state=AssistantOrbState.IDLE,
            conversation_id=conv_id,
            reply_text=str(reply) if reply is not None else None,
            metadata={k: v for k, v in result.items() if k not in {"reply_text", "conversation_id"}},
        )

    return VoiceEventAck(
        accepted=True,
        event=event.event,
        orb_state=target_state,
        conversation_id=event.conversation_id,
    )
