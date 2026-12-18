"""Memory service — persistent, permission-aware personal/project intelligence.

Complements Project Intelligence (codebase indexing). Does not replace it.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.memory import (
    MEMORY_DATA_BEGIN,
    MEMORY_DATA_END,
    MEMORY_DATA_RULE,
    MemoryContextBundle,
    MemoryHit,
)
from app.models.enums import MemoryCategory, MemoryScope, MemoryStatus, MemoryVerification
from app.models.memory import MemoryEntry
from app.schemas.memory import (
    MemoryConflictRead,
    MemoryCreate,
    MemoryDuplicateGroup,
    MemoryRead,
    MemoryUpdate,
)

# Patterns that must never be persisted as memory content.
_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token|authorization)\s*[:=]\s*\S+"),
    re.compile(r"(?i)sk-[a-zA-Z0-9]{20,}"),
    re.compile(r"(?i)bearer\s+[a-zA-Z0-9._\-]{20,}"),
    re.compile(r"(?i)-----BEGIN (RSA |OPENSSH )?PRIVATE KEY-----"),
]


class MemoryError(Exception):
    pass


class MemorySecretError(MemoryError):
    pass


def _contains_secrets(text: str) -> bool:
    return any(p.search(text) for p in _SECRET_PATTERNS)


def _fingerprint(title: str, content: str, category: str) -> str:
    raw = f"{category}|{title.strip().lower()}|{content.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _tokenize(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-zA-Z0-9_]+", text.lower()) if len(t) >= 2}


def _score(query: str, entry: MemoryEntry) -> float:
    q = _tokenize(query)
    if not q:
        return 0.0
    blob = _tokenize(f"{entry.title} {entry.content} {entry.category} {entry.source}")
    if not blob:
        return 0.0
    overlap = len(q & blob) / max(len(q), 1)
    # Prefer higher confidence / user-confirmed
    boost = float(entry.confidence or 0.5)
    if entry.verification_status == MemoryVerification.USER_CONFIRMED.value:
        boost += 0.15
    if entry.category in {
        MemoryCategory.PROJECT_DECISION.value,
        MemoryCategory.DEVELOPMENT_PREFERENCE.value,
        MemoryCategory.PERSONAL_PREFERENCE.value,
    }:
        boost += 0.05
    return round(min(1.0, overlap * 0.85 + boost * 0.15), 4)


def wrap_memory_context(hits: list[MemoryHit]) -> str:
    if not hits:
        return ""
    lines = [MEMORY_DATA_RULE, MEMORY_DATA_BEGIN]
    for hit in hits:
        lines.append(
            f"- [{hit.category}/{hit.scope}] {hit.title} "
            f"(id={hit.id}, source={hit.source}, confidence={hit.confidence:.2f})\n"
            f"  {hit.content[:1200]}"
        )
    lines.append(MEMORY_DATA_END)
    return "\n".join(lines)


def to_read(entry: MemoryEntry) -> MemoryRead:
    return MemoryRead.model_validate(entry)


async def get_memory(db: AsyncSession, memory_id: UUID) -> MemoryEntry | None:
    return await db.get(MemoryEntry, memory_id)


async def list_memory(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    scope: MemoryScope | None = None,
    include_global: bool = False,
    category: MemoryCategory | None = None,
    status: MemoryStatus | None = None,
    statuses: list[MemoryStatus] | None = None,
    include_expired: bool = False,
    limit: int = 200,
) -> list[MemoryEntry]:
    stmt = select(MemoryEntry).order_by(MemoryEntry.updated_at.desc(), MemoryEntry.created_at.desc())
    if scope is not None:
        stmt = stmt.where(MemoryEntry.scope == scope.value)
    elif project_id is not None and include_global:
        stmt = stmt.where(
            or_(
                MemoryEntry.project_id == project_id,
                MemoryEntry.scope == MemoryScope.GLOBAL.value,
            )
        )
    elif project_id is not None:
        stmt = stmt.where(MemoryEntry.project_id == project_id)

    if category is not None:
        stmt = stmt.where(MemoryEntry.category == category.value)

    if statuses:
        stmt = stmt.where(MemoryEntry.status.in_([s.value for s in statuses]))
    elif status is not None:
        stmt = stmt.where(MemoryEntry.status == status.value)

    if not include_expired:
        now = datetime.now(UTC)
        stmt = stmt.where(
            or_(MemoryEntry.expires_at.is_(None), MemoryEntry.expires_at > now)
        )

    stmt = stmt.limit(max(1, min(limit, 500)))
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def create_memory(
    db: AsyncSession,
    payload: MemoryCreate,
    *,
    created_by_id: UUID | None = None,
) -> MemoryEntry:
    if _contains_secrets(payload.title) or _contains_secrets(payload.content):
        raise MemorySecretError(
            "Memory content appears to contain credentials or secrets and was refused"
        )

    status = payload.status.value
    verification = payload.verification_status.value
    if status == MemoryStatus.APPROVED.value and payload.source == "user":
        verification = MemoryVerification.USER_CONFIRMED.value

    entry = MemoryEntry(
        project_id=payload.project_id if payload.scope == MemoryScope.PROJECT else None,
        created_by_id=created_by_id,
        scope=payload.scope.value,
        category=payload.category.value,
        status=status,
        title=payload.title.strip(),
        content=payload.content.strip(),
        source=payload.source,
        source_ref=payload.source_ref,
        confidence=payload.confidence,
        verification_status=verification,
        expires_at=payload.expires_at,
        review_at=payload.review_at,
        extra_data={
            **(payload.extra_data or {}),
            "fingerprint": _fingerprint(payload.title, payload.content, payload.category.value),
        },
    )
    db.add(entry)
    await db.flush()
    await db.refresh(entry)
    # Best-effort embedding (keyword fallback remains if provider missing)
    if entry.status == MemoryStatus.APPROVED.value:
        try:
            from app.services.embeddings_store import ensure_memory_embedding

            await ensure_memory_embedding(db, entry)
            await db.refresh(entry)
        except Exception:  # noqa: BLE001
            pass
    return entry


async def update_memory(
    db: AsyncSession,
    entry: MemoryEntry,
    payload: MemoryUpdate,
) -> MemoryEntry:
    if payload.title is not None and _contains_secrets(payload.title):
        raise MemorySecretError("Updated title appears to contain secrets")
    if payload.content is not None and _contains_secrets(payload.content):
        raise MemorySecretError("Updated content appears to contain secrets")

    if payload.category is not None:
        entry.category = payload.category.value
    if payload.title is not None:
        entry.title = payload.title.strip()
    if payload.content is not None:
        entry.content = payload.content.strip()
    if payload.confidence is not None:
        entry.confidence = payload.confidence
    if payload.verification_status is not None:
        entry.verification_status = payload.verification_status.value
    if payload.expires_at is not None:
        entry.expires_at = payload.expires_at
    if payload.review_at is not None:
        entry.review_at = payload.review_at
    if payload.extra_data is not None:
        entry.extra_data = {**(entry.extra_data or {}), **payload.extra_data}
    entry.extra_data = {
        **(entry.extra_data or {}),
        "fingerprint": _fingerprint(entry.title, entry.content, entry.category),
    }
    entry.updated_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(entry)
    if entry.status == MemoryStatus.APPROVED.value and (
        payload.title is not None or payload.content is not None
    ):
        try:
            from app.services.embeddings_store import ensure_memory_embedding

            await ensure_memory_embedding(db, entry)
            await db.refresh(entry)
        except Exception:  # noqa: BLE001
            pass
    return entry


async def approve_memory(db: AsyncSession, entry: MemoryEntry) -> MemoryEntry:
    if entry.status not in {
        MemoryStatus.CANDIDATE.value,
        MemoryStatus.REJECTED.value,
        MemoryStatus.ARCHIVED.value,
    }:
        # Allow re-confirming approved
        pass
    entry.status = MemoryStatus.APPROVED.value
    entry.verification_status = MemoryVerification.USER_CONFIRMED.value
    entry.updated_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(entry)
    try:
        from app.services.embeddings_store import ensure_memory_embedding

        await ensure_memory_embedding(db, entry)
        await db.refresh(entry)
    except Exception:  # noqa: BLE001
        pass
    return entry


async def reject_memory(db: AsyncSession, entry: MemoryEntry) -> MemoryEntry:
    entry.status = MemoryStatus.REJECTED.value
    entry.updated_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(entry)
    return entry


async def archive_memory(db: AsyncSession, entry: MemoryEntry) -> MemoryEntry:
    entry.status = MemoryStatus.ARCHIVED.value
    entry.updated_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(entry)
    return entry


async def restore_memory(db: AsyncSession, entry: MemoryEntry) -> MemoryEntry:
    if entry.status == MemoryStatus.SUPERSEDED.value:
        raise MemoryError("Superseded memories cannot be restored; create a new entry")
    entry.status = MemoryStatus.APPROVED.value
    entry.updated_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(entry)
    return entry


async def supersede_memory(
    db: AsyncSession,
    old: MemoryEntry,
    new_payload: MemoryCreate,
    *,
    created_by_id: UUID | None = None,
) -> MemoryEntry:
    """Create a replacement memory and mark the old one superseded (history preserved)."""
    if new_payload.scope == MemoryScope.GLOBAL and not new_payload.approve_global:
        raise MemoryError("Global supersession requires approve_global=true")
    new_entry = await create_memory(db, new_payload, created_by_id=created_by_id)
    old.status = MemoryStatus.SUPERSEDED.value
    old.superseded_by_id = new_entry.id
    old.updated_at = datetime.now(UTC)
    await db.flush()
    return new_entry


async def delete_memory(db: AsyncSession, entry: MemoryEntry) -> None:
    await db.delete(entry)
    await db.flush()


async def search_memory(
    db: AsyncSession,
    *,
    query: str,
    project_id: UUID | None = None,
    include_global: bool = True,
    categories: list[MemoryCategory] | None = None,
    statuses: list[MemoryStatus] | None = None,
    limit: int = 20,
    hybrid: bool = True,
    mode: str = "hybrid",
) -> list[tuple[MemoryEntry, float, dict]]:
    """Hybrid semantic + keyword retrieval with confidence / verification boosts.

    Returns (entry, final_score, components). Falls back to keyword-only when
    embeddings are unavailable. Never fabricates hits.
    """
    from app.ai.embeddings import cosine_similarity, get_embedding_provider
    from app.core.config import get_settings
    from app.services.embeddings_store import load_embeddings_for_memories

    status_filter = statuses or [MemoryStatus.APPROVED]
    if project_id is not None:
        entries = await list_memory(
            db,
            project_id=project_id,
            include_global=include_global,
            statuses=status_filter,
            limit=500,
        )
    elif include_global:
        entries = await list_memory(
            db,
            scope=MemoryScope.GLOBAL,
            statuses=status_filter,
            limit=500,
        )
    else:
        entries = []

    # Exclude superseded / rejected / archived even if caller passes loose statuses
    blocked = {
        MemoryStatus.SUPERSEDED.value,
        MemoryStatus.REJECTED.value,
        MemoryStatus.ARCHIVED.value,
    }
    entries = [e for e in entries if e.status not in blocked]

    if categories:
        allowed = {c.value for c in categories}
        entries = [e for e in entries if e.category in allowed]

    settings = get_settings()
    norm_mode = (mode or ("hybrid" if hybrid else "keyword")).strip().lower()
    use_embeddings = hybrid and norm_mode in {"hybrid", "semantic"}
    if norm_mode == "semantic":
        sem_w, key_w = 1.0, 0.0
    elif norm_mode == "keyword":
        sem_w, key_w = 0.0, 1.0
    else:
        sem_w = float(settings.embedding_hybrid_semantic_weight)
        key_w = float(settings.embedding_hybrid_keyword_weight)
        total_w = sem_w + key_w
        if total_w <= 0:
            sem_w, key_w = 0.55, 0.45
            total_w = 1.0
        sem_w, key_w = sem_w / total_w, key_w / total_w

    keyword_scores: dict = {}
    for entry in entries:
        keyword_scores[entry.id] = (
            _score(query, entry) if query.strip() else float(entry.confidence or 0.5)
        )

    semantic_scores: dict = {e.id: 0.0 for e in entries}
    retrieval_mode = "keyword"
    provider_name = None
    keyword_fallback = False

    if use_embeddings and query.strip():
        provider = get_embedding_provider()
        provider_name = provider.name
        if provider.is_configured():
            try:
                from app.services.budget import metered_embedding

                async def _embed(texts: list[str]) -> list[list[float]]:
                    return await provider.embed(texts)

                q_vecs = await metered_embedding(
                    db,
                    texts=[query],
                    provider_name=provider.name,
                    model=provider.default_model,
                    embed_fn=_embed,
                    project_id=project_id,
                    client_request_id=None,
                )
                q_vec = q_vecs[0] if q_vecs else []
                emb_map = await load_embeddings_for_memories(db, [e.id for e in entries])
                if q_vec and emb_map:
                    for entry in entries:
                        emb = emb_map.get(entry.id)
                        if emb and emb.vector:
                            # Cosine in [-1,1] → [0,1]
                            sim = cosine_similarity(q_vec, emb.vector)
                            semantic_scores[entry.id] = (sim + 1.0) / 2.0
                    retrieval_mode = "semantic" if key_w <= 0.0 else "hybrid"
                else:
                    keyword_fallback = True
                    retrieval_mode = "keyword_fallback"
            except Exception:  # noqa: BLE001
                keyword_fallback = True
                retrieval_mode = "keyword_fallback"
        else:
            keyword_fallback = True
            retrieval_mode = "keyword_fallback"

    scored: list[tuple[MemoryEntry, float, dict]] = []
    for entry in entries:
        kw = float(keyword_scores.get(entry.id, 0.0))
        sem = float(semantic_scores.get(entry.id, 0.0))
        if retrieval_mode in {"hybrid", "semantic"}:
            final = round(sem * sem_w + kw * key_w, 4)
        else:
            final = round(kw, 4)
        # Recency mild boost (deterministic): newer updated_at slightly higher
        if entry.updated_at:
            # Keep tiny and stable — do not dominate relevance
            final = min(1.0, final + 0.01)
        if final > 0.05 or not query.strip():
            scored.append(
                (
                    entry,
                    final if query.strip() else float(entry.confidence or 0.5),
                    {
                        "keyword_score": kw,
                        "semantic_score": sem,
                        "retrieval_mode": retrieval_mode,
                        "embedding_provider": provider_name,
                        "keyword_fallback": keyword_fallback,
                        "embedding_ref": entry.embedding_ref,
                    },
                )
            )
    scored.sort(key=lambda x: (-x[1], str(x[0].id)))
    return scored[: max(1, min(limit, 100))]


async def retrieve_for_context(
    db: AsyncSession,
    *,
    query: str,
    project_id: UUID | None,
    include_global: bool = True,
    limit: int = 12,
) -> MemoryContextBundle:
    """Retrieve approved memories relevant to a task — never fabricates on failure."""
    try:
        scored = await search_memory(
            db,
            query=query,
            project_id=project_id,
            include_global=include_global,
            statuses=[MemoryStatus.APPROVED],
            limit=limit,
            hybrid=True,
        )
    except Exception:  # noqa: BLE001 — retrieval failure must not invent context
        return MemoryContextBundle(
            query=query,
            project_id=project_id,
            hits=[],
            wrapped_context="",
            retrieval_mode="failed",
            note="Memory retrieval failed; proceeding without remembered context.",
            keyword_fallback=True,
        )

    hits: list[MemoryHit] = []
    mode = "keyword"
    keyword_fallback = False
    provider_name = None
    for entry, score, components in scored:
        mode = str(components.get("retrieval_mode") or mode)
        keyword_fallback = bool(components.get("keyword_fallback"))
        provider_name = components.get("embedding_provider")
        hits.append(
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
                confidence=float(entry.confidence or 0.0),
                verification_status=entry.verification_status,
                score=score,
                provenance={
                    "source": entry.source,
                    "source_ref": entry.source_ref,
                    "created_at": entry.created_at.isoformat() if entry.created_at else None,
                    "verification_status": entry.verification_status,
                    "fingerprint": (entry.extra_data or {}).get("fingerprint"),
                    "keyword_score": components.get("keyword_score"),
                    "semantic_score": components.get("semantic_score"),
                    "retrieval_mode": components.get("retrieval_mode"),
                    "embedding_ref": entry.embedding_ref,
                },
            )
        )
    return MemoryContextBundle(
        query=query,
        project_id=project_id,
        hits=hits,
        wrapped_context=wrap_memory_context(hits),
        retrieval_mode=mode,
        embedding_provider=provider_name,
        keyword_fallback=keyword_fallback,
    )


async def find_duplicates(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    include_global: bool = False,
) -> list[MemoryDuplicateGroup]:
    entries = await list_memory(
        db,
        project_id=project_id,
        include_global=include_global,
        statuses=[MemoryStatus.APPROVED, MemoryStatus.CANDIDATE],
        limit=500,
    )
    groups: dict[str, list[MemoryEntry]] = {}
    for entry in entries:
        fp = (entry.extra_data or {}).get("fingerprint") or _fingerprint(
            entry.title, entry.content, entry.category
        )
        groups.setdefault(fp, []).append(entry)
    return [
        MemoryDuplicateGroup(
            fingerprint=fp,
            entries=[to_read(e) for e in items],
        )
        for fp, items in groups.items()
        if len(items) > 1
    ]


async def find_conflicts(
    db: AsyncSession,
    *,
    project_id: UUID | None = None,
    include_global: bool = False,
) -> list[MemoryConflictRead]:
    """Heuristic conflicts: same category+title prefix, different content, both approved."""
    entries = await list_memory(
        db,
        project_id=project_id,
        include_global=include_global,
        statuses=[MemoryStatus.APPROVED],
        limit=500,
    )
    conflicts: list[MemoryConflictRead] = []
    by_key: dict[str, list[MemoryEntry]] = {}
    for entry in entries:
        key = f"{entry.scope}:{entry.category}:{entry.title.strip().lower()[:80]}"
        by_key.setdefault(key, []).append(entry)
    for items in by_key.values():
        if len(items) < 2:
            continue
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if a.content.strip() == b.content.strip():
                    continue
                # Mark verification if not already
                if a.verification_status != MemoryVerification.CONFLICTING.value:
                    a.verification_status = MemoryVerification.CONFLICTING.value
                if b.verification_status != MemoryVerification.CONFLICTING.value:
                    b.verification_status = MemoryVerification.CONFLICTING.value
                conflicts.append(
                    MemoryConflictRead(
                        left=to_read(a),
                        right=to_read(b),
                        reason="Same title/category with differing content",
                    )
                )
    if conflicts:
        await db.flush()
    return conflicts


async def ingest_candidate(
    db: AsyncSession,
    *,
    project_id: UUID | None,
    scope: MemoryScope,
    category: MemoryCategory,
    title: str,
    content: str,
    source: str,
    source_ref: str | None = None,
    confidence: float = 0.55,
    approve_global: bool = False,
    created_by_id: UUID | None = None,
    extra_data: dict | None = None,
) -> MemoryEntry:
    """Create a candidate memory — never auto-promotes to approved."""
    payload = MemoryCreate(
        project_id=project_id,
        scope=scope,
        category=category,
        title=title,
        content=content,
        status=MemoryStatus.CANDIDATE,
        source=source,
        source_ref=source_ref,
        confidence=confidence,
        verification_status=MemoryVerification.SYSTEM_DERIVED,
        approve_global=approve_global if scope == MemoryScope.GLOBAL else False,
        as_candidate=True,
        extra_data=extra_data or {},
    )
    return await create_memory(db, payload, created_by_id=created_by_id)


async def propose_from_execution(
    db: AsyncSession,
    *,
    project_id: UUID,
    execution_session_id: UUID,
    request_text: str,
    plan_summary: str | None,
    mode: str,
) -> list[MemoryEntry]:
    """Produce candidate memories from meaningful execution outcomes (not every event)."""
    created: list[MemoryEntry] = []
    summary = (plan_summary or "").strip()
    if summary and len(summary) > 20:
        entry = await ingest_candidate(
            db,
            project_id=project_id,
            scope=MemoryScope.PROJECT,
            category=MemoryCategory.PROJECT_HISTORY,
            title=f"Execution outcome ({mode})",
            content=f"Request: {request_text[:500]}\nOutcome summary: {summary[:2000]}",
            source="execution",
            source_ref=str(execution_session_id),
            confidence=0.55,
            extra_data={"execution_session_id": str(execution_session_id), "mode": mode},
        )
        created.append(entry)
    # Decision-shaped request heuristics
    lowered = request_text.lower()
    if any(k in lowered for k in ("prefer", "always", "never use", "decision:", "we decided")):
        entry = await ingest_candidate(
            db,
            project_id=project_id,
            scope=MemoryScope.PROJECT,
            category=MemoryCategory.PROJECT_DECISION,
            title="Candidate decision from request",
            content=request_text[:2000],
            source="execution",
            source_ref=str(execution_session_id),
            confidence=0.45,
            extra_data={"execution_session_id": str(execution_session_id)},
        )
        created.append(entry)
    return created


async def archive_expired_memories(
    db: AsyncSession,
    *,
    now: datetime | None = None,
) -> int:
    """Archive non-archived memory entries whose expires_at TTL has elapsed (Milestone 5)."""
    from sqlalchemy import update

    cutoff = now or datetime.now(UTC)
    stmt = (
        update(MemoryEntry)
        .where(
            MemoryEntry.expires_at.is_not(None),
            MemoryEntry.expires_at <= cutoff,
            MemoryEntry.status.not_in([MemoryStatus.ARCHIVED.value, MemoryStatus.REJECTED.value]),
        )
        .values(status=MemoryStatus.ARCHIVED.value, updated_at=cutoff)
    )
    res = await db.execute(stmt)
    return int(res.rowcount or 0)


async def prune_archived_memories(
    db: AsyncSession,
    *,
    older_than_days: int = 90,
    now: datetime | None = None,
) -> int:
    """Permanently delete archived memory entries older than `older_than_days` (Milestone 5)."""
    from datetime import timedelta

    from sqlalchemy import delete

    days = max(1, int(older_than_days))
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    stmt = delete(MemoryEntry).where(
        MemoryEntry.status == MemoryStatus.ARCHIVED.value,
        MemoryEntry.updated_at <= cutoff,
    )
    res = await db.execute(stmt)
    return int(res.rowcount or 0)
