"""Voice bridge, browser orb-state sync, and streaming Hermes voice endpoints.

- `/heartbeat` and `/events` remain gated behind `VOICE_DAEMON_ENABLED=false` (desktop adapter).
- `/state`, `/transcribe`, `/speak`, `/stream`, and `/interrupt` serve the authenticated
  browser `VoiceConsole` using the single existing STT/TTS factory (`app/voice/factory.py`),
  the single Hermes runtime (`HermesClient`), and the single `JarvisEventHub` — without
  creating a duplicate audio or orchestration stack or requiring PostgreSQL to be online.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, require_operator
from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_jarvis_rate_limit
from app.db.session import get_db
from app.integrations.hermes import (
    HermesClient,
    HermesError,
    session_key_for_conversation,
)
from app.integrations.hermes.client import check_hermes_completion_error
from app.schemas.jarvis_platform import AssistantOrbState, VoiceEvent
from app.services.agent_runtime import resolve_active_runtime_name
from app.services.assistant import AssistantService
from app.services.realtime_hub import get_event_hub
from app.services.voice_bridge import VoiceEventAck, handle_voice_event
from app.voice.factory import get_stt_provider, get_tts_provider

router = APIRouter(prefix="/voice", tags=["voice-bridge"])


class InterruptRequest(BaseModel):
    session_id: str | None = None
    run_id: str | None = None


class InterruptResponse(BaseModel):
    cancelled_count: int
    orb_state: AssistantOrbState
    hermes_stopped: bool = False


class BrowserVoiceStateRequest(BaseModel):
    event: Literal[
        "voice.listening",
        "voice.transcription_started",
        "assistant.speaking",
        "assistant.interrupted",
        "voice.error",
        "idle",
    ]
    session_id: str | None = Field(default=None, max_length=128)
    audio_level: float | None = Field(default=None, ge=0.0, le=1.0)
    detail: str | None = Field(default=None, max_length=160)


class VoiceSpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4096)
    voice: str | None = Field(default=None, max_length=64)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


class VoiceStreamRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    session_id: str | None = Field(default=None, max_length=128)
    conversation_id: str | None = Field(default=None, max_length=128)
    speak: bool = True
    tts_voice: str | None = Field(default=None, max_length=64)
    tts_speed: float = Field(default=1.0, ge=0.5, le=2.0)


def _require_voice_enabled(settings: Settings) -> None:
    if not settings.voice_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice is disabled by configuration (VOICE_ENABLED=false).",
        )


def _extract_stream_delta(chunk: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    model = str(chunk.get("model")) if chunk.get("model") else None
    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices:
        return None, model, None
    first = choices[0] if isinstance(choices[0], dict) else {}
    finish = first.get("finish_reason")
    delta = first.get("delta") or first.get("message") or {}
    if not isinstance(delta, dict):
        return None, model, str(finish) if finish else None
    token = delta.get("content")
    return (str(token) if token else None), model, (str(finish) if finish else None)


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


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


@router.post("/state")
async def update_browser_voice_state(
    payload: BrowserVoiceStateRequest,
    _principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Sync actual browser microphone/playback events to the global J.A.R.V.I.S. Orb."""
    _require_voice_enabled(settings)
    hub = get_event_hub()
    mapping = {
        "voice.listening": AssistantOrbState.LISTENING,
        "voice.transcription_started": AssistantOrbState.PROCESSING,
        "assistant.speaking": AssistantOrbState.SPEAKING,
        "assistant.interrupted": AssistantOrbState.INTERRUPTED,
        "voice.error": AssistantOrbState.ERROR,
        "idle": AssistantOrbState.IDLE,
    }
    target = mapping[payload.event]
    if payload.event != "idle":
        hub.publish(
            payload.event,
            {
                "source": "browser_voice",
                "session_id": payload.session_id,
                **({"audio_level": payload.audio_level} if payload.audio_level is not None else {}),
                **({"detail": payload.detail} if payload.detail else {}),
            },
        )
    hub.set_orb_state(target, detail=payload.detail, audio_level=payload.audio_level)
    return {"accepted": True, "orb_state": target.value}


@router.post("/transcribe")
async def transcribe_direct(
    audio: UploadFile = File(...),
    language: str | None = None,
    quiet: bool = False,
    _principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
    _rate: None = Depends(enforce_jarvis_rate_limit),
) -> dict[str, Any]:
    """Transcribe browser push-to-talk audio via the configured STT provider (no DB required).

    When ``quiet=True`` (used by local wake-word standby probes), skip mutating the
    global orb state and return an empty transcript instead of HTTP 503 on silence/blank audio.
    """
    _require_voice_enabled(settings)
    raw = await audio.read()
    if not raw:
        if quiet:
            return {"text": "", "confidence": 0.0, "language": language, "provider": "none", "preview": True}
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty audio payload.")
    if len(raw) > settings.voice_max_audio_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Audio exceeds {settings.voice_max_audio_bytes} byte limit.",
        )
    stt = get_stt_provider(settings)
    hub = get_event_hub()
    if not quiet:
        hub.publish("voice.transcription_started", {"source": "browser_voice", "provider": stt.name})
        hub.set_orb_state(AssistantOrbState.PROCESSING, detail=f"voice · transcribing ({stt.name})")
    try:
        transcript = await stt.transcribe(
            raw,
            content_type=audio.content_type or "audio/webm",
            language=language,
        )
    except Exception as exc:
        if quiet and "empty transcript" in str(exc).lower():
            return {"text": "", "confidence": 0.0, "language": language, "provider": stt.name, "preview": True}
        if not quiet:
            hub.publish("voice.error", {"source": "browser_voice", "error": str(exc)[:200]})
            hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    if not quiet:
        hub.publish(
            "voice.transcription_completed",
            {"source": "browser_voice", "provider": transcript.provider, "confidence": transcript.confidence},
        )
        hub.set_orb_state(AssistantOrbState.IDLE)
    return transcript.model_dump(mode="json")


@router.post("/speak")
async def speak_direct(
    payload: VoiceSpeakRequest,
    _principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
    _rate: None = Depends(enforce_jarvis_rate_limit),
) -> dict[str, Any]:
    """Synthesize speech audio via the configured TTS provider (no DB required)."""
    _require_voice_enabled(settings)
    tts = get_tts_provider(settings)
    audio = await tts.synthesize(payload.text, voice=payload.voice, speed=payload.speed)
    return audio.model_dump(mode="json")


@router.post("/stream")
async def stream_voice_turn(
    payload: VoiceStreamRequest,
    request: Request,
    _principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
    _rate: None = Depends(enforce_jarvis_rate_limit),
) -> StreamingResponse:
    """Stream a voice utterance through Hermes and optionally synthesize TTS playback."""
    _require_voice_enabled(settings)
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Utterance cannot be empty.")

    session_id = payload.session_id or f"voice-ui-{uuid4().hex[:12]}"
    session_key = session_key_for_conversation(payload.conversation_id or session_id)
    active_runtime = resolve_active_runtime_name(settings)

    async def _gen() -> AsyncIterator[str]:
        hub = get_event_hub()
        cancel_token = hub.register_cancel_token(session_id)
        terminal = False
        collected: list[str] = []
        model = settings.hermes_default_model or "jarvis-hermes"
        resolved_model = model
        try:
            hub.set_orb_state(AssistantOrbState.PROCESSING, detail="voice · routing")
            yield _sse("status", {"phase": "routing", "runtime": active_runtime, "session_id": session_id})

            if active_runtime != "hermes" or not settings.hermes_configured:
                msg = (
                    "Hermes runtime is not active or configured. "
                    "Enable HERMES_ENABLED=true and HERMES_API_KEY to stream voice turns."
                )
                terminal = True
                hub.set_orb_state(AssistantOrbState.ERROR, detail=msg[:160])
                yield _sse("error", {"detail": msg, "runtime": active_runtime})
                yield _sse("done", {"ok": False, "runtime": active_runtime})
                return

            client = HermesClient.from_settings(settings)
            hub.publish("assistant.thinking", {"source": "browser_voice", "session_id": session_id, "runtime": "hermes"})
            hub.set_orb_state(AssistantOrbState.REASONING, detail=f"hermes · voice · {model}")
            yield _sse("status", {"phase": "reasoning", "runtime": "hermes", "model": model})

            messages = AssistantService._build_hermes_messages(
                text=text,
                history="",
                memory_note="",
                hint="channel=voice · respond concisely and clearly for spoken playback",
            )
            async for chunk in client.chat_completions_stream(
                messages=messages,
                model=model,
                session_key=session_key,
            ):
                if cancel_token.is_set() or await request.is_disconnected():
                    terminal = True
                    hub.set_orb_state(AssistantOrbState.INTERRUPTED, detail="voice · interrupted")
                    yield _sse("interrupted", {"session_id": session_id, "runtime": "hermes"})
                    yield _sse("done", {"ok": False, "interrupted": True, "runtime": "hermes"})
                    return
                err = check_hermes_completion_error(chunk)
                if err:
                    raise HermesError(err, status_code=502)
                token, chunk_model, _ = _extract_stream_delta(chunk)
                if chunk_model:
                    resolved_model = chunk_model
                if token:
                    collected.append(token)
                    yield _sse("delta", {"delta": token, "runtime": "hermes", "model": resolved_model})

            full_text = "".join(collected).strip() or "I could not generate a reply."
            if payload.speak and not cancel_token.is_set():
                yield _sse("status", {"phase": "synthesizing", "runtime": "hermes"})
                tts = get_tts_provider(settings)
                speech = await tts.synthesize(full_text, voice=payload.tts_voice, speed=payload.tts_speed)
                if cancel_token.is_set():
                    terminal = True
                    hub.set_orb_state(AssistantOrbState.INTERRUPTED, detail="voice · interrupted")
                    yield _sse("interrupted", {"session_id": session_id, "runtime": "hermes"})
                    yield _sse("done", {"ok": False, "interrupted": True, "runtime": "hermes"})
                    return
                yield _sse("audio", speech.model_dump(mode="json"))

            terminal = True
            hub.set_orb_state(AssistantOrbState.IDLE)
            yield _sse(
                "done",
                {"ok": True, "runtime": "hermes", "model": resolved_model, "session_id": session_id, "text": full_text},
            )
        except Exception as exc:  # noqa: BLE001
            terminal = True
            hub.publish("voice.error", {"source": "browser_voice", "session_id": session_id, "error": str(exc)[:200]})
            hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
            yield _sse("error", {"detail": str(exc), "runtime": active_runtime})
            yield _sse("done", {"ok": False, "runtime": active_runtime})
        finally:
            hub.clear_cancel_token(session_id)
            if not terminal and hub.orb_state in {
                AssistantOrbState.PROCESSING,
                AssistantOrbState.REASONING,
            }:
                hub.set_orb_state(AssistantOrbState.IDLE)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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
    settings: Settings = Depends(get_settings),
) -> InterruptResponse:
    """Stop/interrupt active generation from UI or voice adapter (and optional Hermes run)."""
    hub = get_event_hub()
    session_id = payload.session_id if payload else None
    run_id = payload.run_id if payload else None
    cancelled = hub.trigger_cancel(session_id)
    hermes_stopped = False
    if run_id and settings.hermes_enabled and settings.hermes_configured:
        try:
            await HermesClient.from_settings(settings).stop_run(run_id)
            hermes_stopped = True
        except HermesError:
            hermes_stopped = False
    hub.publish(
        "assistant.interrupted",
        {"session_id": session_id, "run_id": run_id, "cancelled_count": cancelled, "hermes_stopped": hermes_stopped},
    )
    hub.set_orb_state(AssistantOrbState.INTERRUPTED)
    return InterruptResponse(
        cancelled_count=cancelled,
        orb_state=AssistantOrbState.INTERRUPTED,
        hermes_stopped=hermes_stopped,
    )
