"""Local Ollama LLM provider registered inside DevOS's single ModelRouter.

Connects strictly to the single shared Ollama daemon (`OLLAMA_HOST`, default
`http://127.0.0.1:11434`). Does not spawn a second inference daemon.

Zero marginal cost (`$0.00`) is reported ONLY when the configured Ollama host
resolves to a loopback address (D15). Remote Ollama hosts remain unpriced
(`None` -> conservative estimate).
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.ai.registry import (
    CAP_CHAT,
    CAP_CODE,
    CAP_JSON,
    CAP_REASONING,
    ModelRegistry,
    ModelSpec,
    TaskClass,
)
from app.core.config import Settings

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "host.docker.internal"})
_PROBE_TTL_SECONDS = 15.0
_PROBE_TIMEOUT_SECONDS = 0.6


def is_loopback_ollama_host(host: str) -> bool:
    """Return True only when the Ollama host points to a local machine address."""
    try:
        parsed = urlparse(host if "://" in host else f"http://{host}")
        hostname = (parsed.hostname or "").strip().lower()
        return hostname in _LOOPBACK_HOSTS
    except Exception:  # noqa: BLE001
        return False


def _is_embedding_model(model_id: str) -> bool:
    low = model_id.lower()
    return any(tok in low for tok in ("embed", "bge-", "e5-", "nomic-embed", "mxbai-embed"))


class OllamaProvider(LLMProvider):
    """LLMProvider backed by the single shared Ollama daemon."""

    name = "ollama"

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sync_transport: httpx.BaseTransport | None = None,
        available_models: list[str] | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._sync_transport = sync_transport
        self._static_models = list(available_models) if available_models is not None else None
        self._cached_models: list[str] | None = None
        self._cached_at: float = 0.0
        self.last_stream_usage: LLMUsage | None = None

    @property
    def base_url(self) -> str:
        return self._settings.normalized_ollama_host

    @property
    def is_local(self) -> bool:
        return is_loopback_ollama_host(self.base_url)

    def clear_probe_cache(self) -> None:
        self._cached_models = None
        self._cached_at = 0.0

    def discover_models_sync(self, *, force: bool = False) -> list[str]:
        """Return installed non-embedding Ollama model IDs (briefly cached)."""
        if self._static_models is not None:
            return [m for m in self._static_models if not _is_embedding_model(m)]
        now = time.monotonic()
        if not force and self._cached_models is not None and (now - self._cached_at) < _PROBE_TTL_SECONDS:
            return list(self._cached_models)
        if not self._settings.ollama_enabled or not self.base_url:
            self._cached_models = []
            self._cached_at = now
            return []
        try:
            with httpx.Client(
                base_url=self.base_url,
                timeout=_PROBE_TIMEOUT_SECONDS,
                transport=self._sync_transport,
            ) as client:
                resp = client.get("/api/tags")
                resp.raise_for_status()
                data = resp.json()
            raw_models = data.get("models") if isinstance(data, dict) else []
            names: list[str] = []
            for item in raw_models or []:
                if isinstance(item, dict):
                    nm = str(item.get("name") or item.get("model") or "").strip()
                    if nm and not _is_embedding_model(nm):
                        names.append(nm)
            self._cached_models = names
            self._cached_at = now
            return list(names)
        except Exception:  # noqa: BLE001
            self._cached_models = []
            self._cached_at = now
            return []

    def is_configured(self) -> bool:
        if not self._settings.ollama_enabled or not self.base_url:
            return False
        if self._static_models is not None:
            return len(self.discover_models_sync()) > 0
        # If an explicit default model is set and we're using an injected async transport,
        # treat it as configured without forcing a sync socket probe.
        if self._transport is not None and (self._settings.ollama_default_model or "").strip():
            return True
        return len(self.discover_models_sync()) > 0

    def resolve_model(self, model: str | None = None) -> str:
        if model and model.strip():
            return model.strip()
        configured_default = (self._settings.ollama_default_model or "").strip()
        if configured_default:
            return configured_default
        models = self.discover_models_sync()
        if models:
            return models[0]
        raise RuntimeError(
            "No Ollama model available. Pull a model (e.g. `ollama pull llama3.2:3b`) "
            "or set OLLAMA_DEFAULT_MODEL."
        )

    def _classify_tier(self, model_id: str) -> tuple[str, str]:
        """Map an Ollama model to (performance_tier, latency_tier) for adaptive routing."""
        low = model_id.lower().strip()
        fast_cfg = (self._settings.jarvis_tier_fast_model or "").lower().strip()
        std_cfg = (self._settings.jarvis_tier_standard_model or "").lower().strip()
        strong_cfg = (self._settings.jarvis_tier_reasoning_model or "").lower().strip()
        if strong_cfg and low == strong_cfg:
            return ("strong", "slow")
        if std_cfg and low == std_cfg:
            return ("standard", "standard")
        if fast_cfg and low == fast_cfg:
            return ("economy", "fast")
        # Heuristic fallback by parameter tag / family when multiple local models are installed.
        if any(tok in low for tok in ("14b", "16b", "24b", "27b", "32b", "70b", "deepseek-r1", "qwq")):
            return ("strong", "slow")
        if any(tok in low for tok in ("7b", "8b", "9b", "11b", "12b", "13b")):
            return ("standard", "standard")
        if any(tok in low for tok in ("1b", "1.5b", "2b", "3b", "4b", "mini", "tiny")):
            return ("economy", "fast")
        return ("economy", "standard")

    def sync_registry(self, registry: ModelRegistry) -> None:
        """Ensure active Ollama chat & embedding models are registered for adaptive routing."""
        if not self.is_configured():
            return
        models = self.discover_models_sync()
        default_model = (self._settings.ollama_default_model or "").strip()
        targets = list(models)
        if default_model and default_model not in targets:
            targets.insert(0, default_model)
        for cfg_model in (
            self._settings.jarvis_tier_fast_model,
            self._settings.jarvis_tier_standard_model,
            self._settings.jarvis_tier_reasoning_model,
        ):
            cm = (cfg_model or "").strip()
            if cm and cm not in targets and (not models or cm in models):
                targets.append(cm)
        price = 0.0 if self.is_local else None
        pricing_source = "local_ollama_zero_marginal" if self.is_local else "remote_ollama_unknown"
        for model_id in targets:
            if registry.get(self.name, model_id) is not None:
                continue
            perf_tier, lat_tier = self._classify_tier(model_id)
            registry.register(
                ModelSpec(
                    provider=self.name,
                    model=model_id,
                    capabilities=[CAP_CHAT, CAP_JSON, CAP_CODE, CAP_REASONING],
                    context_window=65_536,
                    input_price_per_1k=price,
                    output_price_per_1k=price,
                    latency_tier=lat_tier,
                    performance_tier=perf_tier,
                    available=True,
                    suitable_tasks=[
                        TaskClass.INTENT,
                        TaskClass.EXTRACT,
                        TaskClass.SUMMARIZE,
                        TaskClass.CHAT,
                        TaskClass.PLAN,
                        TaskClass.CODE,
                        TaskClass.REVIEW,
                    ],
                    pricing_source=pricing_source,
                    notes=(
                        "Local Ollama model on loopback host (zero marginal API cost)."
                        if self.is_local
                        else "Remote Ollama host (pricing unknown)."
                    ),
                )
            )
        emb_model = (self._settings.ollama_embedding_model or "").strip()
        if emb_model and registry.get(self.name, emb_model) is None:
            registry.register(
                ModelSpec(
                    provider=self.name,
                    model=emb_model,
                    capabilities=["embed"],
                    context_window=8_192,
                    input_price_per_1k=price,
                    output_price_per_1k=0.0 if self.is_local else None,
                    latency_tier="fast",
                    performance_tier="economy",
                    available=True,
                    suitable_tasks=[],
                    pricing_source=pricing_source,
                    notes="Local Ollama embedding model (zero marginal API cost)." if self.is_local else "Remote Ollama embedding model.",
                )
            )

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        if not self.is_configured():
            raise RuntimeError(
                "Ollama provider is not available. Enable OLLAMA_ENABLED=true and ensure "
                f"Ollama is running at {self.base_url} with at least one chat model."
            )
        selected_model = self.resolve_model(model)
        body: dict[str, Any] = {
            "model": selected_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "stream": False,
        }
        if max_output_tokens is not None:
            body["max_tokens"] = max_output_tokens
        if response_format is not None:
            body["response_format"] = response_format

        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self._settings.ollama_timeout_seconds,
            transport=self._transport,
        ) as client:
            resp = await client.post("/v1/chat/completions", json=body)
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = str(msg.get("content") or "")

        usage_raw = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        usage = LLMUsage(
            tokens_in=int(usage_raw.get("prompt_tokens") or 0),
            tokens_out=int(usage_raw.get("completion_tokens") or 0),
            cost_usd=0.0 if self.is_local else 0.0,
        )
        return LLMResponse(
            content=content,
            model=str(data.get("model") or selected_model),
            provider=self.name,
            usage=usage,
            raw=data,
        )

    async def complete_stream(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        if not self.is_configured():
            raise RuntimeError(
                "Ollama provider is not available. Enable OLLAMA_ENABLED=true and ensure "
                f"Ollama is running at {self.base_url} with at least one chat model."
            )
        selected_model = self.resolve_model(model)
        self.last_stream_usage = None
        body: dict[str, Any] = {
            "model": selected_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "stream": True,
        }
        if max_output_tokens is not None:
            body["max_tokens"] = max_output_tokens

        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self._settings.ollama_timeout_seconds,
            transport=self._transport,
        ) as client:
            async with client.stream("POST", "/v1/chat/completions", json=body) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    stripped = line.strip()
                    if not stripped or not stripped.startswith("data:"):
                        continue
                    payload = stripped[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    usage_raw = chunk.get("usage")
                    if isinstance(usage_raw, dict):
                        self.last_stream_usage = LLMUsage(
                            tokens_in=int(usage_raw.get("prompt_tokens") or 0),
                            tokens_out=int(usage_raw.get("completion_tokens") or 0),
                        )
                    choices = chunk.get("choices") or []
                    if choices and isinstance(choices[0], dict):
                        delta = choices[0].get("delta") or {}
                        text = delta.get("content")
                        if isinstance(text, str) and text:
                            yield text
