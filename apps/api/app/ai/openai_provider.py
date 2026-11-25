"""OpenAI LLM provider."""

from __future__ import annotations

from typing import Any

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.core.config import Settings


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = None

    def is_configured(self) -> bool:
        return self._settings.openai_configured

    def _ensure_client(self):
        if not self.is_configured():
            raise RuntimeError(
                "OpenAI API key is not configured. Set OPENAI_API_KEY in your environment."
            )
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(
                api_key=self._settings.openai_api_key,
                timeout=self._settings.ai_request_timeout_seconds,
            )
        return self._client

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        client = self._ensure_client()
        selected_model = model or self._settings.openai_default_model
        kwargs: dict[str, Any] = {
            "model": selected_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
        }
        if response_format is not None:
            kwargs["response_format"] = response_format

        result = await client.chat.completions.create(**kwargs)
        choice = result.choices[0].message.content or ""
        usage = LLMUsage(
            tokens_in=getattr(result.usage, "prompt_tokens", 0) or 0,
            tokens_out=getattr(result.usage, "completion_tokens", 0) or 0,
        )
        return LLMResponse(
            content=choice,
            model=selected_model,
            provider=self.name,
            usage=usage,
            raw=result.model_dump() if hasattr(result, "model_dump") else None,
        )
