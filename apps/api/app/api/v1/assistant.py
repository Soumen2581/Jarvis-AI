"""Unified Assistant API — Phase 9 M1 conversation substrate."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, computed_field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, assert_project_access, require_operator
from app.db.session import get_db
from app.models.project import Project
from app.schemas.jarvis_platform import AssistantOrbState
from app.services.assistant import (
    AssistantForbidden,
    AssistantNotFound,
    AssistantValidationError,
    get_assistant_service,
)
from app.services.realtime_hub import get_event_hub

router = APIRouter(prefix="/assistant", tags=["assistant"])


class ConversationCreate(BaseModel):
    project_id: UUID | None = None
    title: str | None = None
    channel: str = "assistant"


class MessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    client_request_id: str | None = Field(default=None, max_length=120)
    confirm_execution: bool = False
    stream: bool = False


class MessageRead(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    sequence: int
    role: str
    content: str
    status: str
    requires_approval: bool
    pending_action: dict[str, Any]
    intent_route: dict[str, Any]
    memory_titles: list[Any]
    voice_turn_id: UUID | None
    execution_session_id: UUID | None
    recommendation_id: UUID | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    extra_data: dict[str, Any] = {}

    @computed_field  # type: ignore[prop-decorator]
    @property
    def context_sources(self) -> list[Any]:
        return list((self.extra_data or {}).get("context_sources") or [])

    @computed_field  # type: ignore[prop-decorator]
    @property
    def memory_retrieval_mode(self) -> str | None:
        val = (self.extra_data or {}).get("memory_retrieval_mode")
        return str(val) if val is not None else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def keyword_fallback(self) -> bool:
        return bool((self.extra_data or {}).get("keyword_fallback"))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def runtime(self) -> str | None:
        val = (self.extra_data or {}).get("runtime")
        return str(val) if val is not None else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def model(self) -> str | None:
        val = (self.extra_data or {}).get("model")
        return str(val) if val is not None else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def session_key(self) -> str | None:
        val = (self.extra_data or {}).get("session_key")
        return str(val) if val is not None else None


class ConversationRead(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    project_id: UUID | None
    title: str
    status: str
    channel: str
    voice_session_id: UUID | None
    created_at: datetime
    updated_at: datetime
    messages: list[MessageRead] = []


async def _project_gate(
    db: AsyncSession,
    project_id: UUID | None,
    principal: AuthPrincipal,
) -> None:
    if project_id is None:
        return
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)


@router.post("/conversations", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ConversationRead:
    await _project_gate(db, payload.project_id, principal)
    service = get_assistant_service(db)
    try:
        conv = await service.create_conversation(
            user_id=principal.user_id,
            project_id=payload.project_id,
            title=payload.title,
            channel=payload.channel,
        )
    except AssistantValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    loaded = await service.get_conversation(
        conv.id, user_id=principal.user_id, auth_source=principal.auth_source
    )
    return ConversationRead.model_validate(loaded)


@router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(
    project_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[ConversationRead]:
    await _project_gate(db, project_id, principal)
    service = get_assistant_service(db)
    rows = await service.list_conversations(
        user_id=principal.user_id,
        project_id=project_id,
        limit=limit,
        auth_source=principal.auth_source,
    )
    return [
        ConversationRead(
            id=r.id,
            project_id=r.project_id,
            title=r.title,
            status=r.status,
            channel=r.channel,
            voice_session_id=r.voice_session_id,
            created_at=r.created_at,
            updated_at=r.updated_at,
            messages=[],
        )
        for r in rows
    ]


@router.get("/conversations/{conversation_id}", response_model=ConversationRead)
async def get_conversation(
    conversation_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ConversationRead:
    service = get_assistant_service(db)
    try:
        conv = await service.get_conversation(
            conversation_id,
            user_id=principal.user_id,
            auth_source=principal.auth_source,
        )
    except AssistantNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AssistantForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    await _project_gate(db, conv.project_id, principal)
    return ConversationRead.model_validate(conv)


@router.post("/conversations/{conversation_id}/archive", response_model=ConversationRead)
async def archive_conversation(
    conversation_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ConversationRead:
    service = get_assistant_service(db)
    try:
        conv = await service.archive_conversation(
            conversation_id,
            user_id=principal.user_id,
            auth_source=principal.auth_source,
        )
    except AssistantNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AssistantForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return ConversationRead.model_validate(conv)


@router.post("/conversations/{conversation_id}/messages")
async def post_message(
    conversation_id: UUID,
    payload: MessageCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    service = get_assistant_service(db)
    try:
        conv = await service.get_conversation(
            conversation_id,
            user_id=principal.user_id,
            auth_source=principal.auth_source,
        )
    except AssistantNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AssistantForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    await _project_gate(db, conv.project_id, principal)

    if payload.stream:
        async def event_gen():
            hub = get_event_hub()
            try:
                async for item in service.stream_message(
                    conversation_id,
                    text=payload.text,
                    user_id=principal.user_id,
                    auth_source=principal.auth_source,
                    client_request_id=payload.client_request_id,
                    confirm_execution=payload.confirm_execution,
                ):
                    if await request.is_disconnected():
                        if hub.orb_state in {
                            AssistantOrbState.PROCESSING,
                            AssistantOrbState.REASONING,
                        }:
                            hub.set_orb_state(AssistantOrbState.INTERRUPTED, detail="client disconnected")
                        break
                    yield f"event: {item['event']}\ndata: {json.dumps(item['data'])}\n\n"
            except asyncio.CancelledError:
                hub.set_orb_state(AssistantOrbState.INTERRUPTED, detail="stream cancelled")
                raise
            except AssistantValidationError as exc:
                hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
                yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"
            except Exception as exc:  # noqa: BLE001
                hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
                yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"

        return StreamingResponse(
            event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    try:
        return await service.post_message(
            conversation_id,
            text=payload.text,
            user_id=principal.user_id,
            auth_source=principal.auth_source,
            client_request_id=payload.client_request_id,
            confirm_execution=payload.confirm_execution,
        )
    except AssistantValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AssistantForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/inbox")
async def assistant_inbox(
    project_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    await _project_gate(db, project_id, principal)
    service = get_assistant_service(db)
    return await service.inbox(user_id=principal.user_id, project_id=project_id)
