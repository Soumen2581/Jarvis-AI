"""OpenJarvis LLM provider registered inside DevOS's single ModelRouter.

Delegates all inference to OpenJarvisClient (which in turn calls the shared
Ollama runtime). Does not connect to cloud SDKs or Ollama directly.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.core.config import Settings
from app.integrations.openjarvis import OpenJarvisClient


class OpenJarvisProvider(LLMProvider):
    name = "openjarvis"

    def __init__(
        self,
        settings: Settings,
        *,
        client: OpenJarvisClient | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self.last_stream_usage: LLMUsage | None = None

    def is_configured(self) -> bool:
        return self._settings.openjarvis_configured

    def _ensure_client(self) -> OpenJarvisClient:
        if not self.is_configured():
            raise RuntimeError(
                "OpenJarvis provider is disabled. Set OPENJARVIS_ENABLED=true and "
                "OPENJARVIS_BASE_URL in your environment."
            )
        if self._client is None:
            self._client = OpenJarvisClient.from_settings(self._settings)
        return self._client

    def _resolve_model(self, model: str | None) -> str:
        chosen = (model or self._settings.openjarvis_default_model or "").strip()
        if not chosen:
            raise RuntimeError(
                "No OpenJarvis model selected. Pass model explicitly or configure "
                "OPENJARVIS_DEFAULT_MODEL / JARVIS_TIER_*_MODEL."
            )
        return chosen

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        client = self._ensure_client()
        selected_model = self._resolve_model(model)
        extra: dict[str, Any] | None = None
        if response_format is not None:
            extra = {"response_format": response_format}

        data = await client.chat_completions(
            model=selected_model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            temperature=temperature,
            max_tokens=max_output_tokens or self._settings.ai_default_max_output_tokens,
            extra=extra,
        )
        choices = data.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = str(msg.get("content") or "")

        usage_raw = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        usage = LLMUsage(
            tokens_in=int(usage_raw.get("prompt_tokens") or 0),
            tokens_out=int(usage_raw.get("completion_tokens") or 0),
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
        """Yield incremental text deltas from OpenJarvis streaming completions."""
        client = self._ensure_client()
        selected_model = self._resolve_model(model)
        self.last_stream_usage = None
        async for chunk in client.chat_completions_stream(
            model=selected_model,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            temperature=temperature,
            max_tokens=max_output_tokens or self._settings.ai_default_max_output_tokens,
        ):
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
