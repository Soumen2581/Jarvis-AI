"""Voice daemon bridge endpoints (gated behind VOICE_DAEMON_ENABLED=false)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, require_operator
from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_jarvis_rate_limit
from app.db.session import get_db
from app.schemas.jarvis_platform import AssistantOrbState, VoiceEvent
from app.services.realtime_hub import get_event_hub
from app.services.voice_bridge import VoiceEventAck, handle_voice_event

router = APIRouter(prefix="/voice", tags=["voice-bridge"])


class InterruptRequest(BaseModel):
    session_id: str | None = None


class InterruptResponse(BaseModel):
    cancelled_count: int
    orb_state: AssistantOrbState


@router.post("/heartbeat")
async def voice_daemon_heartbeat(
    _principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if not settings.voice_daemon_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice daemon bridge is disabled (VOICE_DAEMON_ENABLED=false).",
        )
    hub = get_event_hub()
    hub.record_voice_heartbeat()
    return {
        "status": "ok",
        "voice_daemon_online": True,
        "wake_word_enabled": settings.wake_word_enabled,
    }


@router.post("/events", response_model=VoiceEventAck)
async def ingest_voice_event(
    payload: VoiceEvent,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
    _rate: None = Depends(enforce_jarvis_rate_limit),
) -> VoiceEventAck:
    if not settings.voice_daemon_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice daemon bridge is disabled (VOICE_DAEMON_ENABLED=false).",
        )

    async def _dispatch_to_assistant(ev: VoiceEvent) -> dict[str, Any]:
        # Route completed transcripts through the existing DevOS AssistantService
        # so voice and text share the exact same conversation pipeline (D14 / C5).
        from app.services.assistant import AssistantService

        svc = AssistantService(db)
        conv_id = ev.conversation_id
        if conv_id is None:
            existing = await svc.list_conversations(
                user_id=principal.user_id,
                project_id=ev.project_id,
                limit=10,
                auth_source=principal.auth_source,
            )
            match = next((c for c in existing if getattr(c, "channel", None) == "voice"), None)
            if match is not None:
                conv_id = match.id
            else:
                created = await svc.create_conversation(
                    user_id=principal.user_id,
                    project_id=ev.project_id,
                    title=f"Voice ({ev.session_id or 'desktop'})",
                    channel="voice",
                )
                conv_id = created.id
        res = await svc.post_message(
            conv_id,
            text=(ev.transcript or "").strip(),
            user_id=principal.user_id,
            auth_source=principal.auth_source,
            client_request_id=ev.client_request_id,
            confirm_execution=False,
            channel="voice",
        )
        return {
            "conversation_id": conv_id,
            "reply_text": res.get("content"),
            "message_id": res.get("message_id"),
            "requires_approval": bool(res.get("requires_approval")),
            "status": res.get("status"),
        }

    return await handle_voice_event(
        payload,
        settings=settings,
        dispatch_transcript=_dispatch_to_assistant,
        owner_user_id=str(principal.user_id) if principal.user_id is not None else None,
    )


@router.post("/interrupt", response_model=InterruptResponse)
async def interrupt_active_response(
    payload: InterruptRequest | None = None,
    _principal: AuthPrincipal = Depends(require_operator),
) -> InterruptResponse:
    """Stop/interrupt active generation from UI or voice adapter."""
    hub = get_event_hub()
    session_id = payload.session_id if payload else None
    cancelled = hub.trigger_cancel(session_id)
    hub.publish("assistant.interrupted", {"session_id": session_id, "cancelled_count": cancelled})
    hub.set_orb_state(AssistantOrbState.INTERRUPTED)
    return InterruptResponse(cancelled_count=cancelled, orb_state=AssistantOrbState.INTERRUPTED)
