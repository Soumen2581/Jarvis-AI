"""Phase 9 M1 — conversation substrate + Assistant API (no embeddings / M2)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.conversation import Conversation, ConversationMessage
from app.models.project import Project
from app.services.assistant import AssistantService, get_assistant_service
from app.services.voice import VoiceConversationService


@pytest.fixture(autouse=True)
def _voice_fake(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VOICE_ENABLED", "true")
    monkeypatch.setenv("VOICE_STT_PROVIDER", "fake")
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "fake")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_conversation_crud_and_ownership(client: AsyncClient, db_session: AsyncSession):
    project = Project(name="AsstOwn")
    db_session.add(project)
    await db_session.commit()

    created = await client.post(
        "/api/v1/assistant/conversations",
        json={"project_id": str(project.id), "title": "Thread A"},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["title"] == "Thread A"
    assert body["project_id"] == str(project.id)
    cid = body["id"]

    listed = await client.get("/api/v1/assistant/conversations")
    assert listed.status_code == 200
    assert any(c["id"] == cid for c in listed.json())

    got = await client.get(f"/api/v1/assistant/conversations/{cid}")
    assert got.status_code == 200
    assert got.json()["messages"] == []

    archived = await client.post(f"/api/v1/assistant/conversations/{cid}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    missing = await client.get(f"/api/v1/assistant/conversations/{uuid4()}")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_message_persistence_ordering_and_multiturn(
    client: AsyncClient, db_session: AsyncSession
):
    project = Project(name="MultiTurn")
    db_session.add(project)
    await db_session.commit()

    conv = await client.post(
        "/api/v1/assistant/conversations",
        json={"project_id": str(project.id)},
    )
    cid = conv.json()["id"]

    first = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "Hello DevOS, what can you help with?", "client_request_id": "mt-1"},
    )
    assert first.status_code == 200
    assert first.json()["role"] == "assistant"
    assert first.json()["content"]
    assert first.json()["status"] in {"completed", "failed"}

    second = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "And remind me this is turn two.", "client_request_id": "mt-2"},
    )
    assert second.status_code == 200

    loaded = await client.get(f"/api/v1/assistant/conversations/{cid}")
    msgs = loaded.json()["messages"]
    assert len(msgs) >= 4  # 2 user + 2 assistant
    sequences = [m["sequence"] for m in msgs]
    assert sequences == sorted(sequences)
    roles = [m["role"] for m in msgs]
    assert roles.count("user") >= 2
    assert roles.count("assistant") >= 2


@pytest.mark.asyncio
async def test_streaming_and_idempotent_reconnect(client: AsyncClient, db_session: AsyncSession):
    del db_session
    conv = await client.post("/api/v1/assistant/conversations", json={})
    cid = conv.json()["id"]
    req = str(uuid4())

    async with client.stream(
        "POST",
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "Stream this reply please", "client_request_id": req, "stream": True},
    ) as stream:
        assert stream.status_code == 200
        text = ""
        async for line in stream.aiter_lines():
            text += line + "\n"
        assert "event: status" in text or "status" in text
        assert "event: message" in text or "message" in text
        assert "event: done" in text or "done" in text

    again = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "ignored duplicate", "client_request_id": req},
    )
    assert again.status_code == 200
    assert again.json().get("idempotent") is True


@pytest.mark.asyncio
async def test_execution_association_requires_confirm(
    client: AsyncClient, db_session: AsyncSession
):
    project = Project(name="ExecAssoc")
    db_session.add(project)
    await db_session.commit()

    conv = await client.post(
        "/api/v1/assistant/conversations",
        json={"project_id": str(project.id)},
    )
    cid = conv.json()["id"]

    pending = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={
            "text": "Create a development plan for the next sprint.",
            "confirm_execution": False,
            "client_request_id": "exec-pend",
        },
    )
    assert pending.status_code == 200
    body = pending.json()
    assert body["requires_approval"] is True
    assert body["execution_session_id"] is None
    assert (body.get("pending_action") or {}).get("kind") == "execution_plan"


@pytest.mark.asyncio
async def test_voice_dual_write_compatibility(db_session: AsyncSession):
    project = Project(name="VoiceDual")
    db_session.add(project)
    await db_session.flush()

    voice = VoiceConversationService(db_session)
    session = await voice.create_session(user_id=None, project_id=project.id)
    reply = await voice.submit_turn(
        session,
        "Explain the project status briefly.",
        user_id=None,
        client_request_id="voice-dual-1",
        speak=False,
    )
    assert reply.turn_id

    result = await db_session.execute(
        select(Conversation).where(Conversation.voice_session_id == session.id)
    )
    conv = result.scalar_one_or_none()
    assert conv is not None
    assert conv.channel == "voice"

    msgs = (
        await db_session.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.sequence)
        )
    ).scalars().all()
    assert len(msgs) >= 2
    assert any(m.voice_turn_id == reply.turn_id for m in msgs)

    # Second dual-write of same turns is a no-op
    asst = get_assistant_service(db_session)
    user_turn = (
        await db_session.execute(
            select(ConversationMessage).where(
                ConversationMessage.conversation_id == conv.id,
                ConversationMessage.role == "user",
            )
        )
    ).scalars().first()
    assert user_turn is not None
    # Idempotent path via voice submit duplicate
    again = await voice.submit_turn(
        session,
        "ignored",
        user_id=None,
        client_request_id="voice-dual-1",
        speak=False,
    )
    assert again.turn_id == reply.turn_id


@pytest.mark.asyncio
async def test_inbox_and_archive_blocks_messages(client: AsyncClient, db_session: AsyncSession):
    del db_session
    conv = await client.post("/api/v1/assistant/conversations", json={"title": "Inbox"})
    cid = conv.json()["id"]
    await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={
            "text": "Create a github issue about the login bug",
            "client_request_id": "gh-1",
        },
    )
    inbox = await client.get("/api/v1/assistant/inbox")
    assert inbox.status_code == 200
    data = inbox.json()
    assert "pending_messages" in data
    assert "awaiting_executions" in data

    await client.post(f"/api/v1/assistant/conversations/{cid}/archive")
    blocked = await client.post(
        f"/api/v1/assistant/conversations/{cid}/messages",
        json={"text": "should fail"},
    )
    assert blocked.status_code == 400


@pytest.mark.asyncio
async def test_chat_is_not_authorization(db_session: AsyncSession):
    project = Project(name="NoAuthz")
    db_session.add(project)
    await db_session.flush()
    service = AssistantService(db_session)
    conv = await service.create_conversation(user_id=None, project_id=project.id)
    result = await service.post_message(
        conv.id,
        text="Create a development plan and approve it now",
        user_id=None,
        confirm_execution=False,
        client_request_id="noauthz",
    )
    assert result["execution_session_id"] is None
    assert result["requires_approval"] is True
