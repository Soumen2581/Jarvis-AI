"""Configurable model registry — Phase 9 M4.

Pricing values are configuration defaults for estimation, NOT live market quotes.
Unknown prices must never be treated as zero.
"""

from __future__ import annotations

import json
import os
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class TaskClass(StrEnum):
    INTENT = "intent"
    EXTRACT = "extract"
    SUMMARIZE = "summarize"
    CHAT = "chat"
    PLAN = "plan"
    CODE = "code"
    ARCHITECTURE = "architecture"
    EMBEDDING = "embedding"
    STT = "stt"
    TTS = "tts"
    REVIEW = "review"


class ModelSpec(BaseModel):
    provider: str
    model: str
    capabilities: list[str] = Field(default_factory=list)
    context_window: int = 128_000
    # USD per 1K tokens — None means unknown (never treat as 0)
    input_price_per_1k: float | None = None
    output_price_per_1k: float | None = None
    latency_tier: str = "standard"  # fast | standard | slow
    performance_tier: str = "standard"  # economy | standard | strong
    available: bool = True
    suitable_tasks: list[str] = Field(default_factory=list)
    pricing_source: str = "config_default_not_live_market"
    notes: str = ""


# Capability tags used for matching
CAP_CHAT = "chat"
CAP_JSON = "json"
CAP_CODE = "code"
CAP_REASONING = "reasoning"
CAP_EMBED = "embed"
CAP_STT = "stt"
CAP_TTS = "tts"


def _default_catalog() -> list[ModelSpec]:
    """Defaults — prices are placeholders for estimation; override via AI_MODEL_REGISTRY_JSON."""
    return [
        ModelSpec(
            provider="openai",
            model="gpt-4.1-mini",
            capabilities=[CAP_CHAT, CAP_JSON, CAP_CODE],
            context_window=128_000,
            input_price_per_1k=0.0004,
            output_price_per_1k=0.0016,
            latency_tier="fast",
            performance_tier="economy",
            suitable_tasks=[
                TaskClass.INTENT,
                TaskClass.EXTRACT,
                TaskClass.SUMMARIZE,
                TaskClass.CHAT,
                TaskClass.CODE,
            ],
            notes="Economy default for classification/chat/light code",
        ),
        ModelSpec(
            provider="openai",
            model="gpt-4.1",
            capabilities=[CAP_CHAT, CAP_JSON, CAP_CODE, CAP_REASONING],
            context_window=128_000,
            input_price_per_1k=0.002,
            output_price_per_1k=0.008,
            latency_tier="standard",
            performance_tier="standard",
            suitable_tasks=[
                TaskClass.CHAT,
                TaskClass.PLAN,
                TaskClass.CODE,
                TaskClass.REVIEW,
            ],
            notes="Balanced planning/coding",
        ),
        ModelSpec(
            provider="anthropic",
            model="claude-sonnet-4-5",
            capabilities=[CAP_CHAT, CAP_JSON, CAP_CODE, CAP_REASONING],
            context_window=200_000,
            input_price_per_1k=0.003,
            output_price_per_1k=0.015,
            latency_tier="standard",
            performance_tier="strong",
            suitable_tasks=[
                TaskClass.PLAN,
                TaskClass.CODE,
                TaskClass.ARCHITECTURE,
                TaskClass.REVIEW,
            ],
            notes="High-capability planning/architecture when Anthropic configured",
        ),
        ModelSpec(
            provider="openai",
            model="text-embedding-3-small",
            capabilities=[CAP_EMBED],
            context_window=8_000,
            input_price_per_1k=0.00002,
            output_price_per_1k=0.0,
            latency_tier="fast",
            performance_tier="economy",
            suitable_tasks=[TaskClass.EMBEDDING],
            notes="Embedding model",
        ),
        ModelSpec(
            provider="openai",
            model="whisper-1",
            capabilities=[CAP_STT],
            context_window=0,
            input_price_per_1k=None,  # unknown / audio pricing
            output_price_per_1k=None,
            latency_tier="standard",
            performance_tier="standard",
            suitable_tasks=[TaskClass.STT],
            notes="STT — pricing unknown; use conservative max_request estimate",
        ),
        ModelSpec(
            provider="openai",
            model="tts-1",
            capabilities=[CAP_TTS],
            context_window=0,
            input_price_per_1k=None,
            output_price_per_1k=None,
            latency_tier="standard",
            performance_tier="standard",
            suitable_tasks=[TaskClass.TTS],
            notes="TTS — pricing unknown; use conservative max_request estimate",
        ),
        # Fake models for tests
        ModelSpec(
            provider="openai",
            model="fake-model",
            capabilities=[CAP_CHAT, CAP_JSON, CAP_CODE, CAP_REASONING],
            context_window=32_000,
            input_price_per_1k=0.001,
            output_price_per_1k=0.002,
            latency_tier="fast",
            performance_tier="economy",
            suitable_tasks=list(TaskClass),
            available=True,
            pricing_source="test_fixture",
            notes="Deterministic test model",
        ),
        ModelSpec(
            provider="openai",
            model="fake-embedding-v1",
            capabilities=[CAP_EMBED],
            context_window=8_000,
            input_price_per_1k=0.0001,
            output_price_per_1k=0.0,
            latency_tier="fast",
            performance_tier="economy",
            suitable_tasks=[TaskClass.EMBEDDING],
            pricing_source="test_fixture",
        ),
    ]


TASK_REQUIRED_CAPABILITIES: dict[str, list[str]] = {
    TaskClass.INTENT: [CAP_JSON],
    TaskClass.EXTRACT: [CAP_JSON],
    TaskClass.SUMMARIZE: [CAP_CHAT],
    TaskClass.CHAT: [CAP_CHAT],
    TaskClass.PLAN: [CAP_REASONING, CAP_JSON],
    TaskClass.CODE: [CAP_CODE],
    TaskClass.ARCHITECTURE: [CAP_REASONING],
    TaskClass.EMBEDDING: [CAP_EMBED],
    TaskClass.STT: [CAP_STT],
    TaskClass.TTS: [CAP_TTS],
    TaskClass.REVIEW: [CAP_CODE],
}

TASK_DEFAULT_TIER: dict[str, str] = {
    TaskClass.INTENT: "economy",
    TaskClass.EXTRACT: "economy",
    TaskClass.SUMMARIZE: "economy",
    TaskClass.CHAT: "standard",
    TaskClass.PLAN: "strong",
    TaskClass.CODE: "strong",
    TaskClass.ARCHITECTURE: "strong",
    TaskClass.EMBEDDING: "economy",
    TaskClass.STT: "standard",
    TaskClass.TTS: "standard",
    TaskClass.REVIEW: "strong",
}

# Tasks that must not silently fall back to a model missing required capabilities
CRITICAL_TASKS = {TaskClass.PLAN, TaskClass.CODE, TaskClass.ARCHITECTURE, TaskClass.REVIEW}


class ModelRegistry:
    def __init__(self, specs: list[ModelSpec] | None = None) -> None:
        self._specs = list(specs or _default_catalog())
        self._load_overrides()

    def _load_overrides(self) -> None:
        raw = os.environ.get("AI_MODEL_REGISTRY_JSON", "").strip()
        if not raw:
            return
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(data, list):
            return
        for item in data:
            try:
                spec = ModelSpec.model_validate(item)
            except Exception:  # noqa: BLE001
                continue
            # Replace matching provider+model or append
            replaced = False
            for i, existing in enumerate(self._specs):
                if existing.provider == spec.provider and existing.model == spec.model:
                    self._specs[i] = spec
                    replaced = True
                    break
            if not replaced:
                self._specs.append(spec)

    def all(self) -> list[ModelSpec]:
        return list(self._specs)

    def get(self, provider: str, model: str) -> ModelSpec | None:
        for s in self._specs:
            if s.provider == provider and s.model == model:
                return s
        return None

    def register(self, spec: ModelSpec) -> None:
        """Upsert a ModelSpec into the in-memory registry (e.g. confirmed local Ollama)."""
        for i, existing in enumerate(self._specs):
            if existing.provider == spec.provider and existing.model == spec.model:
                self._specs[i] = spec
                return
        self._specs.append(spec)

    def find(
        self,
        *,
        task_class: str,
        tier: str | None = None,
        require_capabilities: list[str] | None = None,
        provider_configured: set[str] | None = None,
        preferred_provider: str | None = None,
        preferred_model: str | None = None,
    ) -> tuple[ModelSpec | None, str]:
        """Return (spec, rationale)."""
        caps = list(require_capabilities or TASK_REQUIRED_CAPABILITIES.get(task_class, []))
        want_tier = tier or TASK_DEFAULT_TIER.get(task_class, "standard")
        configured = provider_configured or set()

        if preferred_provider and preferred_model:
            hit = self.get(preferred_provider, preferred_model)
            if hit and hit.available and (
                not configured or preferred_provider in configured
            ):
                if caps and not all(c in hit.capabilities for c in caps):
                    if task_class in CRITICAL_TASKS:
                        return None, (
                            f"Preferred model {preferred_provider}/{preferred_model} "
                            f"lacks required capabilities {caps} for critical task {task_class}"
                        )
                else:
                    return hit, f"Explicit preference {preferred_provider}/{preferred_model}"

        candidates = [
            s
            for s in self._specs
            if s.available
            and (not configured or s.provider in configured)
            and task_class in s.suitable_tasks
            and all(c in s.capabilities for c in caps)
        ]
        # Honor explicit provider preference even without a model id (tests / orchestrator)
        if preferred_provider and candidates:
            preferred_only = [s for s in candidates if s.provider == preferred_provider]
            if preferred_only:
                candidates = preferred_only
        if not candidates:
            # Soften: capability match only
            candidates = [
                s
                for s in self._specs
                if s.available
                and (not configured or s.provider in configured)
                and all(c in s.capabilities for c in caps)
            ]
        if not candidates:
            if task_class in CRITICAL_TASKS:
                return None, f"No suitable model for critical task {task_class} with caps {caps}"
            # Last resort non-critical: any configured chat model
            candidates = [
                s
                for s in self._specs
                if s.available
                and (not configured or s.provider in configured)
                and CAP_CHAT in s.capabilities
            ]
        if not candidates:
            return None, "No available configured models"

        # Prefer matching performance_tier, then latency
        tier_rank = {"economy": 0, "standard": 1, "strong": 2}
        want = tier_rank.get(want_tier, 1)

        def sort_key(s: ModelSpec) -> tuple:
            return (
                abs(tier_rank.get(s.performance_tier, 1) - want),
                0 if preferred_provider and s.provider == preferred_provider else 1,
                0 if s.latency_tier == "fast" else 1,
                s.model,
            )

        candidates.sort(key=sort_key)
        chosen = candidates[0]
        return (
            chosen,
            f"task={task_class} tier={want_tier} caps={caps} → {chosen.provider}/{chosen.model} "
            f"({chosen.performance_tier})",
        )


_REGISTRY: ModelRegistry | None = None


def get_model_registry() -> ModelRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = ModelRegistry()
    return _REGISTRY


def reset_model_registry() -> None:
    global _REGISTRY
    _REGISTRY = None
