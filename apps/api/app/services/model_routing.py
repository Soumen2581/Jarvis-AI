"""Shared model discovery and 3-tier resolution across OpenJarvis & Ollama.

Never hardcodes unverified model names as active. Prefers already-loaded models
on ties to avoid unnecessary model switching on 16 GB unified memory hosts.
"""

from __future__ import annotations

import re
import time
from typing import Any

from pydantic import BaseModel, Field

from app.ai.registry import (
    CAP_CHAT,
    CAP_CODE,
    CAP_JSON,
    CAP_REASONING,
    ModelRegistry,
    ModelSpec,
    TaskClass,
)
from app.core.config import Settings, get_settings
from app.integrations.openjarvis import OllamaHealthClient, OpenJarvisClient, OpenJarvisError
from app.schemas.jarvis_platform import RoutingTier


class DiscoveredModel(BaseModel):
    id: str
    source: str  # openjarvis | ollama | both
    running: bool = False
    size_bytes: int | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    owned_by: str | None = None
    is_local: bool = False
    context_window: int | None = None
    estimated_billions: float | None = None


class TierRoutingConfig(BaseModel):
    fast: str | None = None
    standard: str | None = None
    reasoning: str | None = None
    prefer_loaded_model: bool = True


class ModelCatalogResponse(BaseModel):
    openjarvis_status: str  # ok | offline | disabled
    ollama_status: str  # ok | offline
    active_model: str | None = None
    running_models: list[str] = Field(default_factory=list)
    models: list[DiscoveredModel] = Field(default_factory=list)
    tier_config: TierRoutingConfig
    resolved_tiers: dict[str, str | None] = Field(default_factory=dict)
    detail: str | None = None


_PARAM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([bm])\b", re.IGNORECASE)

# Process-local runtime override seeded from Settings on first access.
_runtime_tier_overrides: TierRoutingConfig | None = None


def get_tier_routing_config(settings: Settings | None = None) -> TierRoutingConfig:
    if _runtime_tier_overrides is not None:
        return _runtime_tier_overrides.model_copy()
    cfg = settings or get_settings()
    return TierRoutingConfig(
        fast=cfg.jarvis_tier_fast_model.strip() or None,
        standard=cfg.jarvis_tier_standard_model.strip() or None,
        reasoning=cfg.jarvis_tier_reasoning_model.strip() or None,
        prefer_loaded_model=True,
    )


def update_tier_routing_config(update: TierRoutingConfig) -> TierRoutingConfig:
    global _runtime_tier_overrides
    _runtime_tier_overrides = TierRoutingConfig(
        fast=(update.fast or "").strip() or None,
        standard=(update.standard or "").strip() or None,
        reasoning=(update.reasoning or "").strip() or None,
        prefer_loaded_model=update.prefer_loaded_model,
    )
    return _runtime_tier_overrides.model_copy()


def reset_tier_routing_config() -> None:
    global _runtime_tier_overrides
    _runtime_tier_overrides = None


def estimate_param_billions(model_id: str, parameter_size: str | None = None) -> float | None:
    """Parse approximate parameter count in billions (e.g. '0.8B', 'e2b', '8b', '350m')."""
    for candidate in (parameter_size or "", model_id):
        match = _PARAM_RE.search(candidate.replace(":", " ").replace("-", " "))
        if match:
            val = float(match.group(1))
            unit = match.group(2).lower()
            return val / 1000.0 if unit == "m" else val
        edge = re.search(r"\be(\d+(?:\.\d+)?)b\b", candidate, re.IGNORECASE)
        if edge:
            return float(edge.group(1))
    return None


def _is_embedding_model(model_id: str) -> bool:
    low = model_id.lower()
    return any(tok in low for tok in ("embed", "bge-", "e5-", "nomic-embed", "mxbai-embed"))


def resolve_tier_model(
    tier: RoutingTier,
    models: list[DiscoveredModel],
    *,
    tier_config: TierRoutingConfig | None = None,
    settings: Settings | None = None,
    active_model: str | None = None,
) -> str | None:
    """Resolve the best available model ID for a logical tier without hardcoding names."""
    cfg = settings or get_settings()
    tcfg = tier_config or get_tier_routing_config(cfg)
    chat_models = [m for m in models if not _is_embedding_model(m.id)]
    known_ids = {m.id for m in chat_models}

    override = getattr(tcfg, tier.value, None)
    if override and (not chat_models or override in known_ids):
        return override

    if not chat_models:
        fallback = cfg.openjarvis_default_model.strip()
        return fallback or None

    def _size_key(m: DiscoveredModel) -> tuple[float, float, int]:
        params = m.estimated_billions
        if params is None and m.size_bytes:
            params = m.size_bytes / 1_000_000_000.0
        size_val = params if params is not None else 7.0
        # Prefer already-running model on close ties when prefer_loaded_model=True
        loaded_bonus = 0 if (tcfg.prefer_loaded_model and (m.running or m.id == active_model)) else 1
        return (size_val, float(m.size_bytes or 0), loaded_bonus)

    sorted_models = sorted(chat_models, key=_size_key)
    if tier == RoutingTier.FAST:
        return sorted_models[0].id
    if tier == RoutingTier.REASONING:
        # Prefer reasoning-named models if tied/largest; otherwise largest installed
        reasoning_named = [
            m
            for m in sorted_models
            if any(k in m.id.lower() for k in ("r1", "reason", "think", "coder", "qwen3"))
        ]
        if reasoning_named:
            return reasoning_named[-1].id
        return sorted_models[-1].id

    # STANDARD: prefer currently running model if present (avoids VRAM churn), else median
    if tcfg.prefer_loaded_model and active_model and active_model in known_ids:
        return active_model
    mid = len(sorted_models) // 2
    return sorted_models[mid].id


_DEFAULT_LOCAL_CONTEXT_WINDOW = 8_192
_MAX_LOCAL_CONTEXT_WINDOW = 16_384


def build_local_model_spec(
    model_id: str,
    tier: RoutingTier,
    *,
    context_window: int | None = None,
) -> ModelSpec:
    """Tag confirmed local Ollama/OpenJarvis models with zero marginal cost (D10 / D15)."""
    perf = {"fast": "economy", "standard": "standard", "reasoning": "strong"}[tier.value]
    caps = [CAP_CHAT, CAP_JSON]
    if tier in (RoutingTier.STANDARD, RoutingTier.REASONING):
        caps.append(CAP_CODE)
    if tier == RoutingTier.REASONING:
        caps.append(CAP_REASONING)
    raw_ctx = context_window if (context_window and context_window > 0) else _DEFAULT_LOCAL_CONTEXT_WINDOW
    capped_ctx = min(raw_ctx, _MAX_LOCAL_CONTEXT_WINDOW)
    return ModelSpec(
        provider="openjarvis",
        model=model_id,
        capabilities=caps,
        context_window=capped_ctx,
        input_price_per_1k=0.0,
        output_price_per_1k=0.0,
        latency_tier="fast" if tier == RoutingTier.FAST else "standard",
        performance_tier=perf,
        available=True,
        suitable_tasks=[
            TaskClass.INTENT,
            TaskClass.EXTRACT,
            TaskClass.SUMMARIZE,
            TaskClass.CHAT,
            *(
                [TaskClass.CODE, TaskClass.PLAN, TaskClass.ARCHITECTURE, TaskClass.REVIEW]
                if tier == RoutingTier.REASONING
                else []
            ),
        ],
        pricing_source="local_ollama_zero_marginal",
        notes="Local model confirmed in Ollama /api/tags (zero marginal API cost).",
    )


def _infer_tier_for_model(m: DiscoveredModel) -> RoutingTier:
    size = m.estimated_billions
    if size is not None:
        if size <= 1.5:
            return RoutingTier.FAST
        if size >= 7.0:
            return RoutingTier.REASONING
    if any(k in m.id.lower() for k in ("r1", "reason", "think", "coder")):
        return RoutingTier.REASONING
    return RoutingTier.STANDARD


def sync_local_models_to_registry(
    models: list[DiscoveredModel],
    registry: ModelRegistry,
) -> int:
    """Register only Ollama-confirmed local chat models with zero-marginal-cost specs (D15)."""
    count = 0
    for m in models:
        if not m.is_local or _is_embedding_model(m.id):
            continue
        spec = build_local_model_spec(
            m.id,
            _infer_tier_for_model(m),
            context_window=m.context_window,
        )
        registry.register(spec)
        count += 1
    return count


# Short TTL cache for model discovery (P1-2 / C4).
_DEFAULT_DISCOVERY_TTL_SECONDS = 20.0
_catalog_cache: dict[tuple[bool, str, str], tuple[float, ModelCatalogResponse]] = {}


def clear_model_catalog_cache() -> None:
    _catalog_cache.clear()


async def discover_models(
    *,
    settings: Settings | None = None,
    openjarvis_client: OpenJarvisClient | None = None,
    ollama_client: OllamaHealthClient | None = None,
    registry: ModelRegistry | None = None,
    cache_ttl_seconds: float = _DEFAULT_DISCOVERY_TTL_SECONDS,
    force_refresh: bool = False,
    use_cache: bool | None = None,
) -> ModelCatalogResponse:
    cfg = settings or get_settings()
    custom_clients = openjarvis_client is not None or ollama_client is not None
    caching_enabled = (not custom_clients) if use_cache is None else use_cache
    cache_key = (cfg.openjarvis_enabled, cfg.openjarvis_base_url, cfg.normalized_ollama_host)
    if caching_enabled and not force_refresh and cache_ttl_seconds > 0:
        cached = _catalog_cache.get(cache_key)
        if cached is not None and (time.monotonic() - cached[0]) <= cache_ttl_seconds:
            snap = cached[1].model_copy(deep=True)
            if registry is not None:
                sync_local_models_to_registry(snap.models, registry)
            return snap
    merged: dict[str, DiscoveredModel] = {}
    notes: list[str] = []

    oj_status = "disabled"
    if cfg.openjarvis_enabled:
        oj = openjarvis_client or OpenJarvisClient.from_settings(cfg)
        try:
            oj_models = await oj.list_models(timeout=5.0)
            oj_status = "ok"
            for m in oj_models:
                merged[m.id] = DiscoveredModel(
                    id=m.id,
                    source="openjarvis",
                    owned_by=m.owned_by,
                    # Fail-closed (D15): only mark local once confirmed in Ollama /api/tags.
                    is_local=False,
                    estimated_billions=estimate_param_billions(m.id),
                )
        except OpenJarvisError as exc:
            oj_status = "offline"
            notes.append(f"OpenJarvis: {exc}")

    ollama_status = "offline"
    running_models: list[str] = []
    oc = ollama_client or OllamaHealthClient.from_settings(cfg)
    try:
        tags = await oc.list_tags()
        running_models = await oc.list_running()
        running_set = set(running_models)
        ollama_status = "ok"
        for t in tags:
            existing = merged.get(t.name)
            est = estimate_param_billions(t.name, t.parameter_size)
            ctx_win = await oc.get_model_context_window(t.name)
            if existing is not None:
                existing.source = "both"
                existing.running = t.name in running_set
                existing.size_bytes = t.size_bytes
                existing.family = t.family
                existing.parameter_size = t.parameter_size
                existing.quantization_level = t.quantization_level
                existing.is_local = True
                existing.context_window = ctx_win
                existing.estimated_billions = est
            else:
                merged[t.name] = DiscoveredModel(
                    id=t.name,
                    source="ollama",
                    running=t.name in running_set,
                    size_bytes=t.size_bytes,
                    family=t.family,
                    parameter_size=t.parameter_size,
                    quantization_level=t.quantization_level,
                    owned_by="ollama",
                    is_local=True,
                    context_window=ctx_win,
                    estimated_billions=est,
                )
    except Exception as exc:  # noqa: BLE001
        notes.append(f"Ollama: {exc.__class__.__name__}")

    active_model = running_models[0] if running_models else (cfg.openjarvis_default_model.strip() or None)
    model_list = sorted(merged.values(), key=lambda m: (not m.running, m.size_bytes or 0, m.id))
    if registry is not None:
        sync_local_models_to_registry(model_list, registry)
    tcfg = get_tier_routing_config(cfg)
    resolved: dict[str, Any] = {
        t.value: resolve_tier_model(
            t, model_list, tier_config=tcfg, settings=cfg, active_model=active_model
        )
        for t in RoutingTier
    }
    result = ModelCatalogResponse(
        openjarvis_status=oj_status,
        ollama_status=ollama_status,
        active_model=active_model,
        running_models=running_models,
        models=model_list,
        tier_config=tcfg,
        resolved_tiers=resolved,
        detail="; ".join(notes) if notes else None,
    )
    if caching_enabled and cache_ttl_seconds > 0:
        _catalog_cache[cache_key] = (time.monotonic(), result.model_copy(deep=True))
    return result
