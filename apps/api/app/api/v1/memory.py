"""Memory Center API — lifecycle, search, provenance, authz."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, assert_project_access, get_current_principal, require_operator
from app.db.session import get_db
from app.models.enums import MemoryCategory, MemoryScope, MemoryStatus
from app.models.project import Project
from app.schemas.memory import (
    MemoryConflictRead,
    MemoryCreate,
    MemoryDuplicateGroup,
    MemoryIngestRequest,
    MemoryRead,
    MemorySearchHit,
    MemorySearchRequest,
    MemorySearchResponse,
    MemoryUpdate,
)
from app.services import memory as memory_service
from app.services.event_bus import publish_system_event
from app.services.memory import MemoryError, MemorySecretError, wrap_memory_context
from app.interfaces.memory import MemoryHit

router = APIRouter(prefix="/memory", tags=["memory"])


async def _authorize_project(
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


async def _get_authorized_entry(
    db: AsyncSession,
    memory_id: UUID,
    principal: AuthPrincipal,
):
    entry = await memory_service.get_memory(db, memory_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    await _authorize_project(db, entry.project_id, principal)
    if (
        entry.scope == MemoryScope.GLOBAL.value
        and not principal.is_operator
        and principal.auth_source != "disabled"
    ):
        raise HTTPException(status_code=403, detail="Global memory access denied")
    return entry


@router.get("", response_model=list[MemoryRead])
async def list_memory(
    project_id: UUID | None = Query(default=None),
    scope: MemoryScope | None = Query(default=None),
    include_global: bool = Query(default=False),
    category: MemoryCategory | None = Query(default=None),
    status_filter: MemoryStatus | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> list[MemoryRead]:
    await _authorize_project(db, project_id, principal)
    items = await memory_service.list_memory(
        db,
        project_id=project_id,
        scope=scope,
        include_global=include_global,
        category=category,
        status=status_filter,
    )
    # Viewers: filter to owned projects only when listing broadly
    if not principal.is_operator and principal.auth_source != "disabled":
        filtered = []
        for item in items:
            if item.scope == MemoryScope.GLOBAL.value:
                continue
            if item.project_id is None:
                continue
            project = await db.get(Project, item.project_id)
            if project and project.owner_id == principal.user_id:
                filtered.append(item)
        items = filtered
    return [MemoryRead.model_validate(item) for item in items]


@router.post("", response_model=MemoryRead, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    await _authorize_project(db, payload.project_id, principal)
    try:
        entry = await memory_service.create_memory(
            db, payload, created_by_id=principal.user_id
        )
    except MemorySecretError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.scope == MemoryScope.GLOBAL:
        await publish_system_event(
            db,
            subsystem="memory",
            event_type="memory.global_written",
            message=f"Global memory saved: {payload.title}",
            payload={
                "memory_id": str(entry.id),
                "title": payload.title,
                "status": entry.status,
            },
        )
    return MemoryRead.model_validate(entry)


@router.post("/ingest", response_model=MemoryRead, status_code=status.HTTP_201_CREATED)
async def ingest_candidate(
    payload: MemoryIngestRequest,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    await _authorize_project(db, payload.project_id, principal)
    try:
        entry = await memory_service.ingest_candidate(
            db,
            project_id=payload.project_id,
            scope=payload.scope,
            category=payload.category,
            title=payload.title,
            content=payload.content,
            source=payload.source,
            source_ref=payload.source_ref,
            confidence=payload.confidence,
            approve_global=payload.approve_global,
            created_by_id=principal.user_id,
            extra_data=payload.extra_data,
        )
    except (MemorySecretError, MemoryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await publish_system_event(
        db,
        subsystem="memory",
        event_type="memory.candidate_created",
        message=f"Candidate memory: {payload.title}",
        project_id=payload.project_id,
        payload={"memory_id": str(entry.id), "source": payload.source},
    )
    return MemoryRead.model_validate(entry)


@router.post("/search", response_model=MemorySearchResponse)
async def search_memory(
    payload: MemorySearchRequest,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> MemorySearchResponse:
    await _authorize_project(db, payload.project_id, principal)
    scored = await memory_service.search_memory(
        db,
        query=payload.query,
        project_id=payload.project_id,
        include_global=payload.include_global,
        categories=payload.categories,
        statuses=payload.statuses or [MemoryStatus.APPROVED],
        limit=payload.limit,
        hybrid=payload.mode != "keyword",
        mode=payload.mode,
    )
    hits: list[MemorySearchHit] = []
    memory_hits: list[MemoryHit] = []
    mode = "keyword"
    for entry, score, components in scored:
        mode = str(components.get("retrieval_mode") or mode)
        read = MemoryRead.model_validate(entry)
        hits.append(
            MemorySearchHit(
                memory=read,
                score=score,
                provenance={
                    "source": entry.source,
                    "source_ref": entry.source_ref,
                    "verification_status": entry.verification_status,
                    "keyword_score": components.get("keyword_score"),
                    "semantic_score": components.get("semantic_score"),
                    "retrieval_mode": components.get("retrieval_mode"),
                    "embedding_ref": entry.embedding_ref,
                    "keyword_fallback": components.get("keyword_fallback"),
                },
            )
        )
        memory_hits.append(
            MemoryHit(
                id=entry.id,
                project_id=entry.project_id,
                scope=entry.scope,
                category=entry.category,
                status=entry.status,
                title=entry.title,
                content=entry.content,
                source=entry.source,
                source_ref=entry.source_ref,
                confidence=float(entry.confidence or 0),
                verification_status=entry.verification_status,
                score=score,
                provenance={
                    "keyword_score": components.get("keyword_score"),
                    "semantic_score": components.get("semantic_score"),
                    "retrieval_mode": components.get("retrieval_mode"),
                },
            )
        )
    return MemorySearchResponse(
        query=payload.query,
        hits=hits,
        retrieval_mode=mode,
        memory_retrieval_mode=mode,
        wrapped_context=wrap_memory_context(memory_hits),
    )


@router.get("/export")
async def export_memories(
    project_id: UUID | None = Query(default=None),
    include_global: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    """Export authorized memory entries as portable JSON (excludes internal embedding refs)."""
    from datetime import UTC, datetime

    await _authorize_project(db, project_id, principal)
    entries = await memory_service.list_memory(
        db,
        project_id=project_id,
        include_global=include_global,
        statuses=list(MemoryStatus),
        include_expired=True,
        limit=1000,
    )
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "count": len(entries),
        "entries": [
            {
                "id": str(e.id),
                "project_id": str(e.project_id) if e.project_id else None,
                "scope": e.scope,
                "category": e.category,
                "status": e.status,
                "title": e.title,
                "content": e.content,
                "source": e.source,
                "source_ref": e.source_ref,
                "confidence": e.confidence,
                "verification_status": e.verification_status,
                "expires_at": e.expires_at.isoformat() if e.expires_at else None,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "updated_at": e.updated_at.isoformat() if e.updated_at else None,
            }
            for e in entries
        ],
    }


@router.post("/prune")
async def prune_memories(
    delete_archived: bool = Query(default=False),
    older_than_days: int | None = Query(default=None, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
    _principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    """Archive expired memories (TTL elapsed) and optionally delete old archived entries."""
    from app.core.config import get_settings

    archived = await memory_service.archive_expired_memories(db)
    deleted = 0
    if delete_archived:
        days = older_than_days or get_settings().memory_archived_retention_days
        deleted = await memory_service.prune_archived_memories(db, older_than_days=days)
    await db.commit()
    return {"archived": archived, "deleted": deleted}


@router.get("/duplicates", response_model=list[MemoryDuplicateGroup])
async def list_duplicates(
    project_id: UUID | None = Query(default=None),
    include_global: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[MemoryDuplicateGroup]:
    await _authorize_project(db, project_id, principal)
    return await memory_service.find_duplicates(
        db, project_id=project_id, include_global=include_global
    )


@router.get("/conflicts", response_model=list[MemoryConflictRead])
async def list_conflicts(
    project_id: UUID | None = Query(default=None),
    include_global: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[MemoryConflictRead]:
    await _authorize_project(db, project_id, principal)
    return await memory_service.find_conflicts(
        db, project_id=project_id, include_global=include_global
    )


@router.get("/{memory_id}", response_model=MemoryRead)
async def get_memory(
    memory_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> MemoryRead:
    entry = await _get_authorized_entry(db, memory_id, principal)
    return MemoryRead.model_validate(entry)


@router.patch("/{memory_id}", response_model=MemoryRead)
async def update_memory(
    memory_id: UUID,
    payload: MemoryUpdate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    entry = await _get_authorized_entry(db, memory_id, principal)
    try:
        entry = await memory_service.update_memory(db, entry, payload)
    except MemorySecretError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return MemoryRead.model_validate(entry)


@router.post("/{memory_id}/approve", response_model=MemoryRead)
async def approve_memory(
    memory_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    entry = await _get_authorized_entry(db, memory_id, principal)
    if entry.scope == MemoryScope.GLOBAL.value:
        # Global promotion still requires the existing approve_global semantics at create;
        # approving a global candidate is an operator action (already gated).
        pass
    entry = await memory_service.approve_memory(db, entry)
    await publish_system_event(
        db,
        subsystem="memory",
        event_type="memory.approved",
        message=f"Memory approved: {entry.title}",
        project_id=entry.project_id,
        payload={"memory_id": str(entry.id)},
    )
    return MemoryRead.model_validate(entry)


@router.post("/{memory_id}/reject", response_model=MemoryRead)
async def reject_memory(
    memory_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    entry = await _get_authorized_entry(db, memory_id, principal)
    entry = await memory_service.reject_memory(db, entry)
    return MemoryRead.model_validate(entry)


@router.post("/{memory_id}/archive", response_model=MemoryRead)
async def archive_memory(
    memory_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    entry = await _get_authorized_entry(db, memory_id, principal)
    entry = await memory_service.archive_memory(db, entry)
    return MemoryRead.model_validate(entry)


@router.post("/{memory_id}/restore", response_model=MemoryRead)
async def restore_memory(
    memory_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    entry = await _get_authorized_entry(db, memory_id, principal)
    try:
        entry = await memory_service.restore_memory(db, entry)
    except MemoryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return MemoryRead.model_validate(entry)


@router.post("/{memory_id}/supersede", response_model=MemoryRead)
async def supersede_memory(
    memory_id: UUID,
    payload: MemoryCreate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> MemoryRead:
    entry = await _get_authorized_entry(db, memory_id, principal)
    await _authorize_project(db, payload.project_id, principal)
    try:
        new_entry = await memory_service.supersede_memory(
            db, entry, payload, created_by_id=principal.user_id
        )
    except (MemoryError, MemorySecretError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return MemoryRead.model_validate(new_entry)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> None:
    entry = await _get_authorized_entry(db, memory_id, principal)
    await memory_service.delete_memory(db, entry)
