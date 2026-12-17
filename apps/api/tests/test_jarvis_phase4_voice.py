"""Phase 4 tests: voice event bridge, interruption, feature flags, state mapping."""

from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

_BRIDGE_DIR = Path(__file__).resolve().parents[3] / "services" / "voice_bridge"
if str(_BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_DIR))

from bridge import ISAIR_STATE_TO_EVENT

from app.core.config import Settings, get_settings
from app.main import app
from app.schemas.jarvis_platform import AssistantOrbState, VoiceEvent, VoiceEventType
from app.services.realtime_hub import JarvisEventHub, get_event_hub
from app.services.voice_bridge import handle_voice_event


def test_isair_state_mapping():
    assert ISAIR_STATE_TO_EVENT["wake_word"] == "voice.listening"
    assert ISAIR_STATE_TO_EVENT["collecting"] == "voice.transcription_started"
    assert ISAIR_STATE_TO_EVENT["hot_window"] == "voice.listening"
    assert ISAIR_STATE_TO_EVENT["speaking"] == "assistant.speaking"
    assert ISAIR_STATE_TO_EVENT["interrupted"] == "assistant.interrupted"


@pytest.mark.asyncio
async def test_voice_bridge_state_transitions_and_wake_gate():
    hub = JarvisEventHub()
    settings = Settings(VOICE_DAEMON_ENABLED=True, WAKE_WORD_ENABLED=False)

    # Wake word blocked when flag is false
    wake_ack = await handle_voice_event(
        VoiceEvent(event=VoiceEventType.VOICE_WAKE_DETECTED, wake_word="jarvis"),
        settings=settings,
        hub=hub,
    )
    assert wake_ack.accepted is False
    assert wake_ack.reason == "wake_word_disabled"
    assert hub.voice_daemon_online() is True

    # Wake word accepted when flag is true
    settings_wake = Settings(VOICE_DAEMON_ENABLED=True, WAKE_WORD_ENABLED=True)
    wake_ok = await handle_voice_event(
        VoiceEvent(event=VoiceEventType.VOICE_WAKE_DETECTED, wake_word="jarvis"),
        settings=settings_wake,
        hub=hub,
    )
    assert wake_ok.accepted is True
    assert wake_ok.orb_state == AssistantOrbState.LISTENING

    # Empty transcript ignored (never dispatched)
    dispatched = []

    async def fake_dispatch(ev: VoiceEvent):
        dispatched.append(ev.transcript)
        return {"reply_text": "All systems nominal.", "conversation_id": ev.conversation_id}

    empty_ack = await handle_voice_event(
        VoiceEvent(event=VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED, transcript="   "),
        settings=settings_wake,
        hub=hub,
        dispatch_transcript=fake_dispatch,
    )
    assert empty_ack.accepted is False
    assert empty_ack.reason == "empty_transcript_ignored"
    assert dispatched == []

    # Valid transcript forwarded
    cid = uuid4()
    ok_ack = await handle_voice_event(
        VoiceEvent(
            event=VoiceEventType.VOICE_TRANSCRIPTION_COMPLETED,
            session_id="s1",
            conversation_id=cid,
            transcript="check status",
            confidence=0.96,
        ),
        settings=settings_wake,
        hub=hub,
        dispatch_transcript=fake_dispatch,
    )
    assert ok_ack.accepted is True
    assert ok_ack.reply_text == "All systems nominal."
    assert ok_ack.conversation_id == cid
    assert dispatched == ["check status"]

    # Interruption triggers cancel token
    tok = hub.register_cancel_token("s1")
    int_ack = await handle_voice_event(
        VoiceEvent(event=VoiceEventType.ASSISTANT_INTERRUPTED, session_id="s1"),
        settings=settings_wake,
        hub=hub,
    )
    assert int_ack.accepted is True
    assert int_ack.cancelled_count == 1
    assert tok.is_set() is True
    assert int_ack.orb_state == AssistantOrbState.INTERRUPTED


@pytest.mark.asyncio
async def test_voice_endpoints_flag_gated_and_ui_interrupt():
    get_event_hub().reset()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Disabled by default -> 503
        r_hb = await ac.post("/api/v1/voice/heartbeat")
        assert r_hb.status_code == 503

        r_ev = await ac.post("/api/v1/voice/events", json={"event": "voice.listening"})
        assert r_ev.status_code == 503

        # UI interrupt works even when voice daemon is disabled
        tok = get_event_hub().register_cancel_token("ui-1")
        r_int = await ac.post("/api/v1/voice/interrupt", json={"session_id": "ui-1"})
        assert r_int.status_code == 200
        assert r_int.json()["cancelled_count"] == 1
        assert tok.is_set() is True

    # Enable flag via override -> heartbeat & events succeed
    app.dependency_overrides[get_settings] = lambda: Settings(VOICE_DAEMON_ENABLED=True)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            r_hb2 = await ac.post("/api/v1/voice/heartbeat")
            assert r_hb2.status_code == 200
            assert r_hb2.json()["voice_daemon_online"] is True

            r_ev2 = await ac.post(
                "/api/v1/voice/events",
                json={"event": "assistant.speaking", "session_id": "d1"},
            )
            assert r_ev2.status_code == 200
            assert r_ev2.json()["orb_state"] == "speaking"
    finally:
        app.dependency_overrides.clear()
        get_event_hub().reset()
