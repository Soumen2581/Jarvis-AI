"""Memory tool adapters — project/global scoped, no fabrication."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.tools import ToolResult
from app.models.enums import MemoryCategory, MemoryScope, MemoryStatus
from app.schemas.memory import MemoryCreate
from app.services import memory as memory_service
from app.services.memory import MemorySecretError


async def memory_read(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    project_raw = arguments.get("project_id")
    query = str(arguments.get("query") or arguments.get("q") or "").strip()
    include_global = bool(arguments.get("include_global", True))
    limit = int(arguments.get("limit") or 10)
    project_id = UUID(str(project_raw)) if project_raw else None

    if dry_run:
        return ToolResult(
            tool_id="memory_read",
            ok=True,
            executed=False,
            output={
                "dry_run": True,
                "project_id": str(project_id) if project_id else None,
                "query": query,
            },
            message="memory_read validated (dry_run). No retrieval executed.",
        )

    if query:
        scored = await memory_service.search_memory(
            db,
            query=query,
            project_id=project_id,
            include_global=include_global,
            statuses=[MemoryStatus.APPROVED],
            limit=limit,
            hybrid=True,
        )
        rows = [
            {
                "id": str(e.id),
                "title": e.title,
                "category": e.category,
                "scope": e.scope,
                "content": e.content[:2000],
                "source": e.source,
                "confidence": e.confidence,
                "score": score,
                "retrieval_mode": (components or {}).get("retrieval_mode"),
            }
            for e, score, components in scored
        ]
    else:
        entries = await memory_service.list_memory(
            db,
            project_id=project_id,
            include_global=include_global,
            statuses=[MemoryStatus.APPROVED],
            limit=limit,
        )
        rows = [
            {
                "id": str(e.id),
                "title": e.title,
                "category": e.category,
                "scope": e.scope,
                "content": e.content[:2000],
                "source": e.source,
                "confidence": e.confidence,
            }
            for e in entries
        ]

    return ToolResult(
        tool_id="memory_read",
        ok=True,
        executed=True,
        output={"memories": rows, "count": len(rows)},
        message=f"Retrieved {len(rows)} approved memor(ies)",
    )


async def memory_write(
    db: AsyncSession,
    *,
    arguments: dict[str, Any],
    dry_run: bool = False,
) -> ToolResult:
    title = str(arguments.get("title") or "").strip()
    content = str(arguments.get("content") or "").strip()
    if not title or not content:
        return ToolResult(
            tool_id="memory_write",
            ok=False,
            executed=False,
            error="missing_fields",
            message="memory_write requires title and content. No write executed.",
        )

    scope_raw = str(arguments.get("scope") or MemoryScope.PROJECT.value)
    try:
        scope = MemoryScope(scope_raw)
    except ValueError:
        return ToolResult(
            tool_id="memory_write",
            ok=False,
            executed=False,
            error="invalid_scope",
            message=f"Invalid scope {scope_raw}. No write executed.",
        )

    category_raw = str(arguments.get("category") or MemoryCategory.OTHER.value)
    try:
        category = MemoryCategory(category_raw)
    except ValueError:
        category = MemoryCategory.OTHER

    project_raw = arguments.get("project_id")
    project_id = UUID(str(project_raw)) if project_raw else None
    approve_global = bool(arguments.get("approve_global", False))
    as_candidate = bool(arguments.get("as_candidate", True))

    if dry_run:
        return ToolResult(
            tool_id="memory_write",
            ok=True,
            executed=False,
            output={
                "dry_run": True,
                "scope": scope.value,
                "as_candidate": as_candidate,
                "title": title,
            },
            message="memory_write validated (dry_run). No memory persisted.",
        )

    try:
        payload = MemoryCreate(
            project_id=project_id,
            scope=scope,
            category=category,
            title=title,
            content=content,
            source=str(arguments.get("source") or "tool"),
            source_ref=arguments.get("source_ref"),
            confidence=float(arguments.get("confidence") or 0.6),
            approve_global=approve_global,
            as_candidate=as_candidate,
            status=MemoryStatus.CANDIDATE if as_candidate else MemoryStatus.APPROVED,
        )
        entry = await memory_service.create_memory(db, payload)
    except (MemorySecretError, ValueError) as exc:
        return ToolResult(
            tool_id="memory_write",
            ok=False,
            executed=False,
            error=str(exc),
            message=f"memory_write refused: {exc}. No write executed.",
        )

    return ToolResult(
        tool_id="memory_write",
        ok=True,
        executed=True,
        output={
            "id": str(entry.id),
            "status": entry.status,
            "scope": entry.scope,
            "category": entry.category,
        },
        message=f"Memory stored as {entry.status}: {entry.title}",
    )
