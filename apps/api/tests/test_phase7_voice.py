"""Phase 7 voice — fake STT/TTS adapters (MOCK). Not live provider validation."""

from __future__ import annotations

import base64
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.interfaces.voice import VoiceSettings
from app.models.project import Project
from app.services.voice import VoiceConversationService
from app.voice.fake import FakeSTTProvider, FakeTTSProvider
from app.voice.factory import get_stt_provider, get_tts_provider


@pytest.fixture(autouse=True)
def _force_fake_voice(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VOICE_ENABLED", "true")
    monkeypatch.setenv("VOICE_STT_PROVIDER", "fake")
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "fake")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_fake_stt_tts_adapters():
    """MOCK providers — deterministic, not live OpenAI."""
    stt = FakeSTTProvider()
    tts = FakeTTSProvider()
    assert stt.is_configured() and tts.is_configured()
    tr = await stt.transcribe(b"FAKE_STT:Run the tests for my project.")
    assert tr.text.startswith("Run the tests")
    assert tr.provider == "fake_stt"
    audio = await tts.synthesize("Hello", voice="alloy", speed=1.2)
    assert audio.ok and audio.audio_base64
    assert audio.unavailable_reason is None
    empty = await tts.synthesize("   ")
    assert not empty.ok
    assert empty.unavailable_reason


@pytest.mark.asyncio
async def test_factory_selects_fake_in_test():
    assert get_stt_provider().name == "fake_stt"
    assert get_tts_provider().name == "fake_tts"


@pytest.mark.asyncio
async def test_audio_validation(db_session: AsyncSession):
    service = VoiceConversationService(db_session)
    session = await service.create_session(user_id=None)
    with pytest.raises(Exception):
        await service.transcribe(session, b"")
    huge = b"x" * (get_settings().voice_max_audio_bytes + 1)
    with pytest.raises(Exception):
        await service.transcribe(session, huge)


@pytest.mark.asyncio
async def test_session_lifecycle_interrupt_cancel(db_session: AsyncSession):
    service = VoiceConversationService(db_session)
    session = await service.create_session(user_id=None, settings=VoiceSettings(auto_speak=False))
    assert session.status == "active"
    await service.interrupt(session)
    assert session.status == "active"  # barge-in returns to active
    await service.cancel(session)
    assert session.status == "cancelled"
    with pytest.raises(Exception):
        await service.submit_turn(session, "hello", user_id=None)


@pytest.mark.asyncio
async def test_transcription_preview_and_turn(db_session: AsyncSession):
    service = VoiceConversationService(db_session)
    project = Project(name="Capstone")
    db_session.add(project)
    await db_session.flush()
    session = await service.create_session(user_id=None, project_id=project.id)

    tr = await service.transcribe(
        session, b"FAKE_STT:Explain what changed in the last execution."
    )
    assert "execution" in tr.text.lower()

    reply = await service.submit_turn(
        session,
        tr.text,
        user_id=None,
        client_request_id="req-1",
        speak=True,
    )
    assert reply.text
    assert reply.turn_id
    # Fake TTS should produce audio
    assert reply.speech is not None
    assert reply.speech.ok

    # Duplicate client_request_id returns prior assistant turn
    again = await service.submit_turn(
        session,
        "different text ignored",
        user_id=None,
        client_request_id="req-1",
        speak=False,
    )
    assert again.turn_id == reply.turn_id


@pytest.mark.asyncio
async def test_voice_does_not_auto_approve_execution(db_session: AsyncSession):
    service = VoiceConversationService(db_session)
    project = Project(name="VoiceExec")
    db_session.add(project)
    await db_session.flush()
    session = await service.create_session(user_id=None, project_id=project.id)

    reply = await service.submit_turn(
        session,
        "Create a development plan for the next sprint.",
        user_id=None,
        confirm_execution=False,
        speak=False,
    )
    assert reply.requires_approval or (
        reply.pending_action and reply.pending_action.requires_confirmation
    )
    assert reply.pending_action is not None
    assert reply.pending_action.execution_session_id is None


@pytest.mark.asyncio
async def test_github_write_proposal_not_executed(db_session: AsyncSession):
    service = VoiceConversationService(db_session)
    session = await service.create_session(user_id=None)
    reply = await service.submit_turn(
        session,
        "Create a github issue about the login bug",
        user_id=None,
        speak=False,
    )
    assert reply.pending_action is not None
    assert "not execute" in reply.text.lower() or "not authorization" in reply.text.lower()


@pytest.mark.asyncio
async def test_conversation_continuity(db_session: AsyncSession):
    service = VoiceConversationService(db_session)
    session = await service.create_session(user_id=None)
    await service.submit_turn(session, "Remember that we prefer postgres", user_id=None, speak=False)
    second = await service.submit_turn(
        session, "What did I just say about databases?", user_id=None, speak=False
    )
    loaded = await service.get_session(session.id)
    assert loaded is not None
    assert len(loaded.turns) >= 4
    assert second.text


@pytest.mark.asyncio
async def test_tts_failure_does_not_claim_success(db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch):
    service = VoiceConversationService(db_session)
    session = await service.create_session(user_id=None)

    async def boom(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr("app.services.voice.get_tts_provider", lambda settings=None: FakeTTSProvider())
    # Patch synthesize on service path via Fake that fails
    from app.voice import fake as fake_mod

    async def fail_synth(self, text, *, voice=None, speed=1.0):
        raise RuntimeError("provider down")

    monkeypatch.setattr(FakeTTSProvider, "synthesize", fail_synth)
    audio = await service.synthesize(session, "hello")
    assert not audio.ok
    assert audio.unavailable_reason


@pytest.mark.asyncio
async def test_voice_api_status_and_flow(client: AsyncClient, db_session: AsyncSession):
    del db_session
    status = await client.get("/api/v1/voice/status")
    assert status.status_code == 200
    body = status.json()
    assert body["always_on_listening"] is False
    assert body["voice_identity_auth"] is False

    created = await client.post("/api/v1/voice/sessions", json={"settings": {"auto_speak": True}})
    assert created.status_code == 201
    sid = created.json()["id"]

    tr = await client.post(
        f"/api/v1/voice/sessions/{sid}/transcribe",
        files={"audio": ("u.webm", b"FAKE_STT:Find the relevant issue in GitHub", "audio/webm")},
    )
    assert tr.status_code == 200
    assert "GitHub" in tr.json()["text"] or "github" in tr.json()["text"].lower()

    turn = await client.post(
        f"/api/v1/voice/sessions/{sid}/turns",
        json={"text": tr.json()["text"], "client_request_id": str(uuid4()), "speak": True},
    )
    assert turn.status_code == 200
    data = turn.json()
    assert data["text"]
    # Speech may be present from fake TTS
    if data.get("speech") and data["speech"].get("audio_base64"):
        raw = base64.b64decode(data["speech"]["audio_base64"])
        assert raw.startswith(b"RIFF")

    interrupted = await client.post(f"/api/v1/voice/sessions/{sid}/interrupt")
    assert interrupted.status_code == 200

    cancelled = await client.post(f"/api/v1/voice/sessions/{sid}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_speak_endpoint_fallback(client: AsyncClient):
    created = await client.post("/api/v1/voice/sessions", json={})
    sid = created.json()["id"]
    spoken = await client.post(
        f"/api/v1/voice/sessions/{sid}/speak",
        json={"text": "DevOS voice channel"},
    )
    assert spoken.status_code == 200
    payload = spoken.json()
    assert payload.get("audio_base64") or payload.get("unavailable_reason")
