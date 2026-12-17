"""Persist / load memory embeddings via embedding_ref."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingProvider, get_embedding_provider
from app.models.embedding import MemoryEmbedding
from app.models.memory import MemoryEntry


def _content_hash(title: str, content: str) -> str:
    raw = f"{title.strip()}\n{content.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def ref_for(embedding_id: UUID) -> str:
    return f"mememb:{embedding_id}"


def parse_ref(ref: str | None) -> UUID | None:
    if not ref or not ref.startswith("mememb:"):
        return None
    try:
        return UUID(ref.split(":", 1)[1])
    except ValueError:
        return None


async def ensure_memory_embedding(
    db: AsyncSession,
    entry: MemoryEntry,
    *,
    provider: EmbeddingProvider | None = None,
) -> MemoryEmbedding | None:
    """Create or refresh embedding for a memory. Returns None if provider unavailable."""
    provider = provider or get_embedding_provider()
    if not provider.is_configured():
        return None

    text = f"{entry.title}\n{entry.content}"
    chash = _content_hash(entry.title, entry.content)

    existing: MemoryEmbedding | None = None
    result = await db.execute(
        select(MemoryEmbedding).where(MemoryEmbedding.memory_id == entry.id)
    )
    existing = result.scalar_one_or_none()
    if (
        existing is not None
        and existing.content_hash == chash
        and existing.model == provider.default_model
        and existing.vector
    ):
        if entry.embedding_ref != ref_for(existing.id):
            entry.embedding_ref = ref_for(existing.id)
            await db.flush()
        return existing

    try:
        from app.services.budget import metered_embedding

        async def _embed(texts: list[str]) -> list[list[float]]:
            return await provider.embed(texts)

        vectors = await metered_embedding(
            db,
            texts=[text],
            provider_name=provider.name,
            model=provider.default_model,
            embed_fn=_embed,
            project_id=entry.project_id,
            client_request_id=f"embed-mem:{entry.id}:{chash[:12]}",
        )
    except Exception:  # noqa: BLE001
        return None
    if not vectors or not vectors[0]:
        return None
    vec = vectors[0]

    if existing is None:
        existing = MemoryEmbedding(
            memory_id=entry.id,
            model=provider.default_model,
            provider=provider.name,
            dims=len(vec),
            vector=vec,
            content_hash=chash,
        )
        db.add(existing)
        await db.flush()
    else:
        existing.model = provider.default_model
        existing.provider = provider.name
        existing.dims = len(vec)
        existing.vector = vec
        existing.content_hash = chash
        existing.updated_at = datetime.now(UTC)
        await db.flush()

    entry.embedding_ref = ref_for(existing.id)
    entry.updated_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(entry)
    return existing


async def load_embeddings_for_memories(
    db: AsyncSession,
    memory_ids: list[UUID],
) -> dict[UUID, MemoryEmbedding]:
    if not memory_ids:
        return {}
    result = await db.execute(
        select(MemoryEmbedding).where(MemoryEmbedding.memory_id.in_(memory_ids))
    )
    rows = list(result.scalars().all())
    return {r.memory_id: r for r in rows}
