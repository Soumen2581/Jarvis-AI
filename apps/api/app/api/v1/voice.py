"""Voice channel API — STT/TTS + conversational turns into existing DevOS engines."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    AuthPrincipal,
    assert_project_access,
    get_current_principal,
    require_operator,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.interfaces.voice import VoiceSettings
from app.models.project import Project
from app.services.voice import (
    VoiceAuthError,
    VoiceConversationService,
    VoiceProviderError,
    VoiceValidationError,
    get_voice_service,
)

router = APIRouter(prefix="/voice", tags=["voice"])


class SessionCreate(BaseModel):
    project_id: UUID | None = None
    settings: VoiceSettings | None = None


class SessionSettingsUpdate(BaseModel):
    settings: VoiceSettings


class TurnSubmit(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    client_request_id: str | None = Field(default=None, max_length=120)
    confirm_execution: bool = False
    speak: bool | None = None


class TurnRead(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    role: str
    text: str
    stt_confidence: float | None
    requires_approval: bool
    pending_action: dict[str, Any]
    intent_route: dict[str, Any]
    execution_session_id: UUID | None
    tts_unavailable_reason: str | None
    created_at: datetime


class SessionRead(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    project_id: UUID | None
    status: str
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    turns: list[TurnRead] = []


def _svc(db: AsyncSession) -> VoiceConversationService:
    return get_voice_service(db)


async def _load_session(
    session_id: UUID,
    db: AsyncSession,
    principal: AuthPrincipal,
) -> Any:
    service = _svc(db)
    session = await service.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Voice session not found")
    if (
        principal.user_id is not None
        and session.user_id is not None
        and session.user_id != principal.user_id
        and principal.auth_source not in {"disabled", "env"}
    ):
        raise HTTPException(status_code=403, detail="Voice session access denied")
    if session.project_id is not None:
        project = await db.get(Project, session.project_id)
        if project is not None:
            await assert_project_access(db, project, principal)
    return session


@router.get("/status")
async def voice_status(
    principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    del principal
    return await VoiceConversationService(None).status()


@router.post("/sessions", response_model=SessionRead, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> SessionRead:
    if payload.project_id is not None:
        project = await db.get(Project, payload.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        await assert_project_access(db, project, principal)
    try:
        session = await _svc(db).create_session(
            user_id=principal.user_id,
            project_id=payload.project_id,
            settings=payload.settings,
        )
    except VoiceValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    loaded = await _svc(db).get_session(session.id)
    return SessionRead.model_validate(loaded)


@router.get("/sessions", response_model=list[SessionRead])
async def list_sessions(
    project_id: UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[SessionRead]:
    rows = await _svc(db).list_sessions(
        user_id=principal.user_id,
        project_id=project_id,
        limit=limit,
    )
    return [
        SessionRead(
            id=r.id,
            project_id=r.project_id,
            status=r.status,
            settings=r.settings or {},
            created_at=r.created_at,
            updated_at=r.updated_at,
            closed_at=r.closed_at,
            turns=[],
        )
        for r in rows
    ]


@router.get("/sessions/{session_id}", response_model=SessionRead)
async def get_session(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> SessionRead:
    session = await _load_session(session_id, db, principal)
    return SessionRead.model_validate(session)


@router.patch("/sessions/{session_id}/settings", response_model=SessionRead)
async def update_settings(
    session_id: UUID,
    payload: SessionSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> SessionRead:
    session = await _load_session(session_id, db, principal)
    await _svc(db).update_settings(session, payload.settings)
    loaded = await _svc(db).get_session(session_id)
    return SessionRead.model_validate(loaded)


@router.post("/sessions/{session_id}/transcribe")
async def transcribe(
    session_id: UUID,
    audio: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    session = await _load_session(session_id, db, principal)
    settings = get_settings()
    raw = await audio.read()
    if len(raw) > settings.voice_max_audio_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Audio exceeds {settings.voice_max_audio_bytes} byte limit",
        )
    content_type = audio.content_type or "audio/webm"
    try:
        transcript = await _svc(db).transcribe(session, raw, content_type=content_type)
    except VoiceValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except VoiceProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return transcript.model_dump(mode="json")


@router.post("/sessions/{session_id}/turns")
async def submit_turn(
    session_id: UUID,
    payload: TurnSubmit,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    session = await _load_session(session_id, db, principal)
    try:
        reply = await _svc(db).submit_turn(
            session,
            payload.text,
            user_id=principal.user_id,
            client_request_id=payload.client_request_id,
            confirm_execution=payload.confirm_execution,
            speak=payload.speak,
        )
    except VoiceValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except VoiceAuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except VoiceProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return reply.model_dump(mode="json")


@router.post("/sessions/{session_id}/speak")
async def speak(
    session_id: UUID,
    payload: dict[str, Any],
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    session = await _load_session(session_id, db, principal)
    text = str(payload.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")
    audio = await _svc(db).synthesize(session, text)
    return audio.model_dump(mode="json")


@router.post("/sessions/{session_id}/interrupt")
async def interrupt(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> SessionRead:
    session = await _load_session(session_id, db, principal)
    updated = await _svc(db).interrupt(session)
    loaded = await _svc(db).get_session(updated.id)
    return SessionRead.model_validate(loaded)


@router.post("/sessions/{session_id}/cancel")
async def cancel(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> SessionRead:
    session = await _load_session(session_id, db, principal)
    updated = await _svc(db).cancel(session)
    loaded = await _svc(db).get_session(updated.id)
    return SessionRead.model_validate(loaded)
