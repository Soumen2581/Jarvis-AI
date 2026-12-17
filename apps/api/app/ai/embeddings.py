"""Embedding providers — Phase 9 M3.

Reusable interface behind app/ai. Never logs API keys. Failures raise;
callers fall back to keyword retrieval.
"""

from __future__ import annotations

import hashlib
import math
import struct
from abc import ABC, abstractmethod
from typing import Sequence

from app.core.config import Settings, get_settings


class EmbeddingProvider(ABC):
    name: str

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def embed(self, texts: Sequence[str], *, model: str | None = None) -> list[list[float]]:
        """Return one embedding vector per input text (same order)."""
        raise NotImplementedError

    @property
    def default_model(self) -> str:
        return get_settings().embedding_model


class FakeEmbeddingProvider(EmbeddingProvider):
    """Deterministic fake embeddings for tests — not a live model."""

    name = "fake"

    def __init__(self, dims: int = 32) -> None:
        self.dims = dims

    def is_configured(self) -> bool:
        return True

    @property
    def default_model(self) -> str:
        return "fake-embedding-v1"

    async def embed(self, texts: Sequence[str], *, model: str | None = None) -> list[list[float]]:
        del model
        out: list[list[float]] = []
        for text in texts:
            digest = hashlib.sha256((text or "").encode("utf-8")).digest()
            # Expand digest into dims floats in [-1, 1]
            vals: list[float] = []
            raw = digest
            while len(vals) < self.dims:
                raw = hashlib.sha256(raw + struct.pack("I", len(vals))).digest()
                for i in range(0, len(raw), 4):
                    if len(vals) >= self.dims:
                        break
                    n = int.from_bytes(raw[i : i + 4], "big")
                    vals.append((n / 0xFFFFFFFF) * 2.0 - 1.0)
            # L2 normalize
            norm = math.sqrt(sum(v * v for v in vals)) or 1.0
            out.append([v / norm for v in vals])
        return out


class OpenAIEmbeddingProvider(EmbeddingProvider):
    name = "openai"

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = None

    def is_configured(self) -> bool:
        return self._settings.openai_configured

    @property
    def default_model(self) -> str:
        return self._settings.embedding_model

    def _ensure_client(self):
        if not self.is_configured():
            raise RuntimeError("OpenAI API key is not configured for embeddings.")
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(
                api_key=self._settings.openai_api_key,
                timeout=self._settings.ai_request_timeout_seconds,
            )
        return self._client

    async def embed(self, texts: Sequence[str], *, model: str | None = None) -> list[list[float]]:
        if not texts:
            return []
        client = self._ensure_client()
        selected = model or self.default_model
        # Batch in chunks of 64
        vectors: list[list[float]] = []
        batch_size = 64
        for i in range(0, len(texts), batch_size):
            chunk = [t if t.strip() else " " for t in texts[i : i + batch_size]]
            result = await client.embeddings.create(model=selected, input=chunk)
            # Ensure order by index
            ordered = sorted(result.data, key=lambda d: d.index)
            vectors.extend([list(d.embedding) for d in ordered])
        return vectors


class DisabledEmbeddingProvider(EmbeddingProvider):
    name = "disabled"

    def is_configured(self) -> bool:
        return False

    async def embed(self, texts: Sequence[str], *, model: str | None = None) -> list[list[float]]:
        raise RuntimeError("Embeddings are disabled")


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    settings = settings or get_settings()
    choice = (settings.embedding_provider or "auto").lower().strip()
    if choice in {"fake", "test"}:
        return FakeEmbeddingProvider()
    if choice in {"disabled", "off", "none"}:
        return DisabledEmbeddingProvider()
    if choice in {"openai"}:
        return OpenAIEmbeddingProvider(settings)
    # auto
    if settings.openai_configured:
        return OpenAIEmbeddingProvider(settings)
    return DisabledEmbeddingProvider()


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return max(-1.0, min(1.0, dot / (na * nb)))
