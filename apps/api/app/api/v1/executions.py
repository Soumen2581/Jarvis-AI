"""Execution orchestration API + SSE stream."""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, get_authorized_execution, require_operator
from app.db.session import AsyncSessionLocal, get_db
from app.schemas.execution import (
    AgentEventRead,
    ExecutionCreate,
    ExecutionDetail,
    ExecutionRead,
)
from app.services import events as event_service
from app.services import executions as execution_service
from app.services.orchestrator import (
    AINotConfiguredError,
    Orchestrator,
    OrchestratorError,
    get_orchestrator,
)

router = APIRouter(prefix="/executions", tags=["executions"])


@router.get("", response_model=list[ExecutionRead])
async def list_executions(
    project_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[ExecutionRead]:
    del principal
    items = await execution_service.list_executions(db, project_id=project_id)
    # Env/operator tokens see all; DB viewers are blocked by require_operator.
    # Narrower owner filtering applies when listing via project-scoped routes.
    return [ExecutionRead.model_validate(item) for item in items]


@router.post("", response_model=ExecutionRead, status_code=status.HTTP_201_CREATED)
async def create_execution(
    payload: ExecutionCreate,
    db: AsyncSession = Depends(get_db),
    orchestrator: Orchestrator = Depends(get_orchestrator),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionRead:
    # Authorize project access before planning
    from app.core.auth import assert_project_access
    from app.models.project import Project

    project = await db.get(Project, payload.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    # Phase 9 M2: typed Autonomous Dev create is an explicit execution.plan handoff
    # (not NLP). Audit via IntentRouter for shared policy visibility; do not block.
    try:
        from app.interfaces.intent import IntentRequest
        from app.services.event_bus import publish_system_event
        from app.services.intent import get_intent_router

        route = await get_intent_router().route(
            IntentRequest(
                text=payload.request_text,
                project_id=payload.project_id,
                channel="execution_api",
                metadata={"explicit_execution_create": True},
            )
        )
        await publish_system_event(
            db,
            subsystem="jarvis.core",
            event_type="intent.routed",
            message=f"Execution API create audited as {route.domain.value}:{route.action}",
            project_id=payload.project_id,
            payload={
                "source": "explicit_execution_api",
                "forced_action": "execution.plan",
                "route": route.model_dump(mode="json"),
            },
        )
    except Exception:  # noqa: BLE001
        pass
    try:
        session = await orchestrator.create_and_plan(db, payload)
        if principal.user_id is not None:
            session.created_by_id = principal.user_id
            await db.flush()
    except AINotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OrchestratorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Planning failed: {exc}") from exc
    return ExecutionRead.model_validate(session)


@router.get("/{execution_id}", response_model=ExecutionDetail)
async def get_execution(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    _session=Depends(get_authorized_execution),
) -> ExecutionDetail:
    del _session
    detail = await execution_service.get_execution_detail(db, execution_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    return detail


@router.post("/{execution_id}/approve", response_model=ExecutionDetail)
async def approve_execution(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    orchestrator: Orchestrator = Depends(get_orchestrator),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionDetail:
    from app.core.config import get_settings

    if not get_settings().autonomous_execution_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Autonomous execution is disabled (AUTONOMOUS_EXECUTION_ENABLED=false).",
        )
    session = await execution_service.get_execution(db, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    from app.core.auth import assert_project_access
    from app.models.project import Project

    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    try:
        await orchestrator.approve_and_start(db, session)
    except OrchestratorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    detail = await execution_service.get_execution_detail(db, execution_id)
    assert detail is not None
    return detail


@router.post("/{execution_id}/reject", response_model=ExecutionRead)
async def reject_execution(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    orchestrator: Orchestrator = Depends(get_orchestrator),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionRead:
    session = await execution_service.get_execution(db, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    from app.core.auth import assert_project_access
    from app.models.project import Project

    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    try:
        session = await orchestrator.reject(db, session)
    except OrchestratorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ExecutionRead.model_validate(session)


@router.post("/{execution_id}/cancel", response_model=ExecutionRead)
async def cancel_execution(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    orchestrator: Orchestrator = Depends(get_orchestrator),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionRead:
    session = await execution_service.get_execution(db, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    from app.core.auth import assert_project_access
    from app.models.project import Project

    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    try:
        session = await orchestrator.cancel(db, session)
    except OrchestratorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ExecutionRead.model_validate(session)


@router.post("/{execution_id}/review", response_model=ExecutionDetail)
async def start_change_review(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionDetail:
    from app.core.auth import assert_project_access
    from app.models.project import Project
    from app.services import review as review_service

    session = await execution_service.get_execution(db, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    try:
        await review_service.start_review(db, execution_session_id=execution_id)
    except review_service.ReviewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    detail = await execution_service.get_execution_detail(db, execution_id)
    assert detail is not None
    return detail


@router.post("/{execution_id}/approve-changes", response_model=ExecutionDetail)
async def approve_changes(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionDetail:
    from app.core.auth import assert_project_access
    from app.models.project import Project
    from app.services import review as review_service

    session = await execution_service.get_execution(db, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    try:
        await review_service.human_approve_changes(db, execution_id)
    except review_service.ReviewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    detail = await execution_service.get_execution_detail(db, execution_id)
    assert detail is not None
    return detail


@router.post("/{execution_id}/reject-changes", response_model=ExecutionDetail)
async def reject_changes(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionDetail:
    from app.core.auth import assert_project_access
    from app.models.project import Project
    from app.services import review as review_service

    session = await execution_service.get_execution(db, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    try:
        await review_service.human_reject_changes(db, execution_id)
    except review_service.ReviewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    detail = await execution_service.get_execution_detail(db, execution_id)
    assert detail is not None
    return detail


@router.post("/{execution_id}/rollback", response_model=ExecutionDetail)
async def rollback_execution(
    execution_id: UUID,
    cleanup: bool = Query(default=False),
    allow_discard_uncommitted: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    orchestrator: Orchestrator = Depends(get_orchestrator),
    principal: AuthPrincipal = Depends(require_operator),
) -> ExecutionDetail:
    session = await execution_service.get_execution(db, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    from app.core.auth import assert_project_access
    from app.models.project import Project

    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    try:
        await orchestrator.rollback_worktree(
            db,
            session,
            cleanup=cleanup,
            allow_discard_uncommitted=allow_discard_uncommitted,
        )
    except OrchestratorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    detail = await execution_service.get_execution_detail(db, execution_id)
    assert detail is not None
    return detail


@router.get("/{execution_id}/events", response_model=list[AgentEventRead])
async def get_events(
    execution_id: UUID,
    after: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _session=Depends(get_authorized_execution),
) -> list[AgentEventRead]:
    del _session
    items = await event_service.list_events(db, execution_id, after_sequence=after)
    return [AgentEventRead.model_validate(item) for item in items]


@router.get("/{execution_id}/stream")
async def stream_events(
    execution_id: UUID,
    after: int = Query(default=0, ge=0),
    _authorized=Depends(get_authorized_execution),
) -> StreamingResponse:
    """SSE stream of persisted events. Clients resume with ?after=<sequence>.

    Authentication: Bearer header, or `access_token` query (EventSource cannot set headers).
    """
    del _authorized

    async def event_generator():
        cursor = after
        async with AsyncSessionLocal() as db:
            session = await execution_service.get_execution(db, execution_id)
            if session is None:
                yield f"event: error\ndata: {json.dumps({'detail': 'Execution not found'})}\n\n"
                return

        idle_rounds = 0
        while True:
            async with AsyncSessionLocal() as db:
                events = await event_service.list_events(
                    db, execution_id, after_sequence=cursor, limit=100
                )
                session = await execution_service.get_execution(db, execution_id)
            if events:
                idle_rounds = 0
                for event in events:
                    cursor = event.sequence
                    payload = {
                        "id": str(event.id),
                        "sequence": event.sequence,
                        "event_type": event.event_type,
                        "message": event.message,
                        "task_id": str(event.task_id) if event.task_id else None,
                        "agent_run_id": str(event.agent_run_id) if event.agent_run_id else None,
                        "payload": event.payload,
                        "created_at": event.created_at.isoformat(),
                    }
                    yield f"id: {event.sequence}\nevent: {event.event_type}\ndata: {json.dumps(payload)}\n\n"
            else:
                idle_rounds += 1
                yield ": keepalive\n\n"
                if session and session.status in {
                    "completed",
                    "failed",
                    "cancelled",
                    "rejected",
                    "rolled_back",
                    "changes_approved",
                    "awaiting_change_review",
                }:
                    if idle_rounds >= 3:
                        yield f"event: stream.end\ndata: {json.dumps({'status': session.status})}\n\n"
                        break
            await asyncio.sleep(1.0)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
