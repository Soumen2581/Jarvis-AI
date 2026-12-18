"""Operational memory candidate ingestion from runtime executions.

Always emits `status=candidate` entries with `verification_status=system_derived`.
Never silently promotes runtime observations into permanent approved memory, and
never stores secrets (delegates to `memory.create_memory`).

Repeated identical failures are deduplicated by `source_key` and escalate from
`failure` to `known_issue` once `occurrence_count >= 2`.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import MemoryCategory, MemoryScope, MemoryStatus, MemoryVerification
from app.models.memory import MemoryEntry
from app.schemas.memory import MemoryCreate
from app.services.memory import MemorySecretError, create_memory


def _normalize_signature(text: str) -> str:
    compact = " ".join((text or "").strip().lower().split())[:240]
    return hashlib.sha256(compact.encode("utf-8")).hexdigest()[:16]


async def record_operational_memory_candidate(
    db: AsyncSession,
    *,
    category: MemoryCategory,
    title: str,
    content: str,
    source_ref: str,
    project_id: UUID | None = None,
    source: str = "hermes_runtime",
    extra_data: dict[str, Any] | None = None,
) -> MemoryEntry | None:
    """Create or increment a deduplicated candidate operational memory entry.

    Returns the `MemoryEntry` or `None` if refused (e.g. contains secrets or empty).
    """
    clean_title = " ".join((title or "").strip().split())[:280]
    clean_content = (content or "").strip()[:2000]
    if not clean_title or not clean_content:
        return None

    signature = _normalize_signature(f"{source}|{clean_title}")
    scope = MemoryScope.PROJECT if project_id is not None else MemoryScope.GLOBAL

    # Check for an existing candidate with the same operational signature to avoid spam.
    stmt = (
        select(MemoryEntry)
        .where(
            MemoryEntry.source == source,
            MemoryEntry.status == MemoryStatus.CANDIDATE.value,
            MemoryEntry.scope == scope.value,
        )
        .order_by(MemoryEntry.updated_at.desc())
        .limit(50)
    )
    if project_id is not None:
        stmt = stmt.where(MemoryEntry.project_id == project_id)
    existing_rows = list((await db.execute(stmt)).scalars().all())
    for row in existing_rows:
        meta = row.extra_data or {}
        if meta.get("operational_signature") == signature:
            count = int(meta.get("occurrence_count") or 1) + 1
            meta["occurrence_count"] = count
            meta["last_seen_at"] = datetime.now(UTC).isoformat()
            meta["last_source_ref"] = source_ref
            row.extra_data = dict(meta)
            row.updated_at = datetime.now(UTC)
            if row.category == MemoryCategory.FAILURE.value and count >= 2:
                row.category = MemoryCategory.KNOWN_ISSUE.value
            row.confidence = min(0.85, round(float(row.confidence or 0.5) + 0.05, 2))
            await db.flush()
            return row

    payload_meta = {
        **(extra_data or {}),
        "operational_signature": signature,
        "occurrence_count": 1,
        "first_seen_at": datetime.now(UTC).isoformat(),
    }
    try:
        payload = MemoryCreate(
            project_id=project_id,
            scope=scope,
            category=category,
            title=clean_title,
            content=clean_content,
            status=MemoryStatus.CANDIDATE,
            source=source,
            source_ref=source_ref[:200],
            confidence=0.55,
            verification_status=MemoryVerification.SYSTEM_DERIVED,
            extra_data=payload_meta,
            # Strictly a candidate (as_candidate=True forces status=CANDIDATE);
            # approve_global satisfies schema guard without approving the entry.
            approve_global=(scope == MemoryScope.GLOBAL),
            as_candidate=True,
        )
        return await create_memory(db, payload, created_by_id=None)
    except (MemorySecretError, ValueError):
        return None
