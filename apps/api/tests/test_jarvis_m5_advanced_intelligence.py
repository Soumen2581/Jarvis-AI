"""Milestone 5 — Advanced Intelligence verification tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import embeddings as emb_mod
from app.ai.embeddings import (
    DisabledEmbeddingProvider,
    OllamaEmbeddingProvider,
    get_embedding_provider,
)
from app.ai.ollama_provider import OllamaProvider
from app.ai.registry import ModelRegistry
from app.core.config import get_settings
from app.integrations.browser import BrowserAdapter
from app.integrations.computer import ComputerAdapter, MacOSDesktopEngine, get_computer_engine
from app.interfaces.integrations import IntegrationInvokeRequest
from app.models.enums import MemoryCategory, MemoryScope, MemoryStatus
from app.models.memory import MemoryEntry
from app.models.project import Project
from app.schemas.memory import MemoryCreate
from app.services import memory as memory_service
from app.services.embeddings_store import ensure_memory_embedding
from app.services.disabled_engines import DisabledComputerEngine


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _mock_ollama_embed_transport(dims: int = 8) -> httpx.MockTransport:
    """Deterministic unit-vector mock for POST /api/embed without hitting the network."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/embed":
            body = json.loads(request.content.decode("utf-8"))
            inputs = body.get("input") or []
            if isinstance(inputs, str):
                inputs = [inputs]
            vecs: list[list[float]] = []
            for text in inputs:
                low = str(text).lower()
                vec = [0.0] * dims
                if any(k in low for k in ("database", "postgres", "sql")):
                    vec[0] = 1.0
                elif any(k in low for k in ("frontend", "react", "next")):
                    vec[1] = 1.0
                else:
                    vec[2] = 1.0
                vecs.append(vec)
            return httpx.Response(200, json={"model": body.get("model"), "embeddings": vecs})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_ollama_embedding_provider_selected_in_auto_without_openai(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "auto")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text")
    get_settings.cache_clear()

    provider = get_embedding_provider()
    assert isinstance(provider, OllamaEmbeddingProvider)
    assert provider.is_configured() is True
    assert provider.default_model == "nomic-embed-text"

    # When Ollama is off and OpenAI key is unset, auto resolves to disabled.
    monkeypatch.setenv("OLLAMA_ENABLED", "false")
    get_settings.cache_clear()
    assert isinstance(get_embedding_provider(), DisabledEmbeddingProvider)


@pytest.mark.asyncio
async def test_semantic_memory_search_uses_ollama_and_returns_semantic_mode(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "ollama")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text")
    get_settings.cache_clear()

    from app.services import embeddings_store as emb_store_mod

    fake_ollama = OllamaEmbeddingProvider(
        get_settings(), transport=_mock_ollama_embed_transport()
    )
    monkeypatch.setattr(emb_mod, "get_embedding_provider", lambda settings=None: fake_ollama)
    monkeypatch.setattr(emb_store_mod, "get_embedding_provider", lambda settings=None: fake_ollama)

    project = Project(name=f"m5-sem-{uuid4().hex[:6]}", local_path="/tmp")
    db_session.add(project)
    await db_session.flush()

    m_db = await memory_service.create_memory(
        db_session,
        MemoryCreate(
            project_id=project.id,
            scope=MemoryScope.PROJECT,
            category=MemoryCategory.ARCHITECTURE,
            title="Storage engine",
            content="We store persistent data in PostgreSQL with SQLAlchemy.",
            as_candidate=False,
        ),
    )
    m_ui = await memory_service.create_memory(
        db_session,
        MemoryCreate(
            project_id=project.id,
            scope=MemoryScope.PROJECT,
            category=MemoryCategory.ARCHITECTURE,
            title="Web stack",
            content="The dashboard uses Next.js and React components.",
            as_candidate=False,
        ),
    )
    await ensure_memory_embedding(db_session, m_db, provider=fake_ollama)
    await ensure_memory_embedding(db_session, m_ui, provider=fake_ollama)
    await db_session.commit()

    # Query has zero overlapping keywords with "PostgreSQL", only "database"/"sql"
    res = await client.post(
        "/api/v1/memory/search",
        json={
            "query": "relational database sql layer",
            "project_id": str(project.id),
            "include_global": False,
            "mode": "semantic",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["memory_retrieval_mode"] == "semantic"
    assert body["retrieval_mode"] == "semantic"
    assert len(body["hits"]) >= 1
    assert body["hits"][0]["memory"]["id"] == str(m_db.id), body["hits"]


def test_ollama_adaptive_tier_classification(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OLLAMA_ENABLED", "true")
    monkeypatch.setenv("JARVIS_TIER_FAST_MODEL", "llama3.2:3b")
    monkeypatch.setenv("JARVIS_TIER_REASONING_MODEL", "qwen3.5:14b")
    get_settings.cache_clear()

    provider = OllamaProvider(get_settings())
    assert provider._classify_tier("llama3.2:3b") == ("economy", "fast")
    assert provider._classify_tier("llama3.1:8b") == ("standard", "standard")
    assert provider._classify_tier("qwen3.5:14b") == ("strong", "slow")

    reg = ModelRegistry()
    provider.discover_models_sync = lambda: ["llama3.2:3b", "llama3.1:8b"]  # type: ignore[method-assign]
    provider.sync_registry(reg)
    assert reg.get("ollama", "llama3.2:3b").performance_tier == "economy"
    assert reg.get("ollama", "llama3.1:8b").performance_tier == "standard"
    assert reg.get("ollama", "nomic-embed-text") is not None


@pytest.mark.asyncio
async def test_memory_ttl_archive_prune_and_export(
    client: AsyncClient,
    db_session: AsyncSession,
):
    project = Project(name=f"m5-ttl-{uuid4().hex[:6]}", local_path="/tmp")
    db_session.add(project)
    await db_session.flush()

    now = datetime.now(UTC)
    expired = MemoryEntry(
        project_id=project.id,
        scope=MemoryScope.PROJECT.value,
        category=MemoryCategory.OTHER.value,
        status=MemoryStatus.APPROVED.value,
        title="Ephemeral note",
        content="Should be archived because TTL elapsed.",
        expires_at=now - timedelta(hours=2),
    )
    fresh = MemoryEntry(
        project_id=project.id,
        scope=MemoryScope.PROJECT.value,
        category=MemoryCategory.OTHER.value,
        status=MemoryStatus.APPROVED.value,
        title="Active note",
        content="Should stay approved.",
        expires_at=now + timedelta(days=7),
    )
    old_archived = MemoryEntry(
        project_id=project.id,
        scope=MemoryScope.PROJECT.value,
        category=MemoryCategory.OTHER.value,
        status=MemoryStatus.ARCHIVED.value,
        title="Ancient archived note",
        content="Should be deleted on prune.",
        updated_at=now - timedelta(days=120),
    )
    db_session.add_all([expired, fresh, old_archived])
    await db_session.commit()

    exp_res = await client.get(f"/api/v1/memory/export?project_id={project.id}&include_global=false")
    assert exp_res.status_code == 200
    exp_body = exp_res.json()
    assert exp_body["count"] == 3
    assert "embedding_ref" not in exp_body["entries"][0]

    prune_res = await client.post("/api/v1/memory/prune?delete_archived=true&older_than_days=90")
    assert prune_res.status_code == 200
    assert prune_res.json()["archived"] >= 1
    assert prune_res.json()["deleted"] >= 1

    project_id = project.id
    expired_id = expired.id
    fresh_id = fresh.id
    old_archived_id = old_archived.id
    db_session.expire_all()
    rows = {
        r.id: r.status
        for r in (
            await db_session.execute(select(MemoryEntry).where(MemoryEntry.project_id == project_id))
        )
        .scalars()
        .all()
    }
    assert rows[expired_id] == MemoryStatus.ARCHIVED.value
    assert rows[fresh_id] == MemoryStatus.APPROVED.value
    assert old_archived_id not in rows


@pytest.mark.asyncio
async def test_browser_playwright_and_computer_gating(monkeypatch: pytest.MonkeyPatch):
    # Browser capture_screenshot reports disabled when playwright is missing
    monkeypatch.setenv("BROWSER_ENABLED", "true")
    get_settings.cache_clear()
    import app.integrations.browser as browser_mod

    monkeypatch.setattr(browser_mod, "_has_playwright", lambda: False)
    adapter = BrowserAdapter(get_settings())
    cap = next(c for c in adapter.list_capabilities() if c.id == "capture_screenshot")
    assert cap.enabled is False

    # Computer adapter stays disabled by default and requires explicit approval
    monkeypatch.setenv("DESKTOP_ACTIONS_ENABLED", "false")
    get_settings.cache_clear()
    assert isinstance(get_computer_engine(), DisabledComputerEngine)
    comp = ComputerAdapter(get_settings())
    res = await comp.invoke(
        IntegrationInvokeRequest(
            integration_id="computer",
            capability_id="desktop_screenshot",
            approved=True,
        )
    )
    assert res.ok is False and res.error == "disabled"

    # Even when enabled, unapproved invocation is blocked
    monkeypatch.setenv("DESKTOP_ACTIONS_ENABLED", "true")
    get_settings.cache_clear()
    comp_on = ComputerAdapter(get_settings(), engine=MacOSDesktopEngine())
    res_unapp = await comp_on.invoke(
        IntegrationInvokeRequest(
            integration_id="computer",
            capability_id="desktop_focus",
            arguments={"target": "Finder"},
            approved=False,
        )
    )
    assert res_unapp.ok is False and res_unapp.error == "approval_required"
