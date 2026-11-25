"""Anthropic LLM provider (optional; uses HTTP if SDK unavailable)."""

from __future__ import annotations

from typing import Any

import httpx

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.core.config import Settings


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def is_configured(self) -> bool:
        return self._settings.anthropic_configured

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        if not self.is_configured():
            raise RuntimeError(
                "Anthropic API key is not configured. Set ANTHROPIC_API_KEY in your environment."
            )

        selected_model = model or self._settings.anthropic_default_model
        system_parts = [m.content for m in messages if m.role == "system"]
        chat_messages = [
            {"role": m.role, "content": m.content}
            for m in messages
            if m.role in {"user", "assistant"}
        ]
        if not chat_messages:
            chat_messages = [{"role": "user", "content": "Hello"}]

        payload: dict[str, Any] = {
            "model": selected_model,
            "max_tokens": 2048,
            "temperature": temperature,
            "messages": chat_messages,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)

        # response_format is OpenAI-oriented; Anthropic ignores it in Phase 1.
        _ = response_format

        async with httpx.AsyncClient(timeout=self._settings.ai_request_timeout_seconds) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self._settings.anthropic_api_key or "",
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        text_blocks = [
            block.get("text", "")
            for block in data.get("content", [])
            if block.get("type") == "text"
        ]
        usage_data = data.get("usage", {})
        return LLMResponse(
            content="\n".join(text_blocks),
            model=selected_model,
            provider=self.name,
            usage=LLMUsage(
                tokens_in=int(usage_data.get("input_tokens", 0)),
                tokens_out=int(usage_data.get("output_tokens", 0)),
            ),
            raw=data,
        )
