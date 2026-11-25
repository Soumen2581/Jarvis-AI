"""Model router — selects providers and tracks configuration status."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.base import LLMMessage, LLMProvider, LLMResponse
from app.ai.openai_provider import OpenAIProvider
from app.core.config import Settings, get_settings
from app.schemas.ai import AIProviderStatus, AIStatusResponse


@dataclass(frozen=True)
class ModelChoice:
    provider: str
    model: str
    tier: str


class ModelRouter:
    """Model Intelligence boundary used by orchestrator/agents.

    Extensible for future fallback chains and capability-based routing without
    coupling callers to a specific vendor.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._providers: dict[str, LLMProvider] = {
            "openai": OpenAIProvider(self.settings),
            "anthropic": AnthropicProvider(self.settings),
        }
        # Tier → preferred (provider, model). Overridable later via config/DB.
        self._tier_map: dict[str, tuple[str, str]] = {
            "economy": ("openai", self.settings.openai_default_model),
            "standard": ("openai", self.settings.openai_default_model),
            "strong": (
                "anthropic" if self.settings.anthropic_configured else "openai",
                self.settings.anthropic_default_model
                if self.settings.anthropic_configured
                else self.settings.openai_default_model,
            ),
        }

    def status(self) -> AIStatusResponse:
        providers = [
            AIProviderStatus(
                provider="openai",
                configured=self._providers["openai"].is_configured(),
                default_model=self.settings.openai_default_model,
                message=(
                    "OpenAI ready"
                    if self._providers["openai"].is_configured()
                    else "Set OPENAI_API_KEY to enable OpenAI. The rest of DevOS runs without it."
                ),
            ),
            AIProviderStatus(
                provider="anthropic",
                configured=self._providers["anthropic"].is_configured(),
                default_model=self.settings.anthropic_default_model,
                message=(
                    "Anthropic ready"
                    if self._providers["anthropic"].is_configured()
                    else "Set ANTHROPIC_API_KEY to enable Anthropic (optional)."
                ),
            ),
        ]
        any_configured = any(p.configured for p in providers)
        return AIStatusResponse(
            any_configured=any_configured,
            providers=providers,
            daily_budget_usd=self.settings.ai_daily_budget_usd,
            request_timeout_seconds=self.settings.ai_request_timeout_seconds,
            note=(
                "At least one provider is configured."
                if any_configured
                else "No AI providers configured. Project/task management works; AI calls are disabled."
            ),
        )

    def get_provider(self, name: str = "openai") -> LLMProvider:
        provider = self._providers.get(name)
        if provider is None:
            raise ValueError(f"Unknown provider: {name}")
        return provider

    def register_provider(self, name: str, provider: LLMProvider) -> None:
        """Allow future adapters to register without rewriting callers."""
        self._providers[name] = provider

    def select_for_tier(self, tier: str = "standard") -> ModelChoice:
        """Pick a provider/model for a capability tier with simple fallback."""
        preferred = self._tier_map.get(tier, self._tier_map["standard"])
        provider_name, model = preferred
        if self._providers.get(provider_name) and self._providers[provider_name].is_configured():
            return ModelChoice(provider=provider_name, model=model, tier=tier)

        # Fallback: first configured provider
        for name, provider in self._providers.items():
            if provider.is_configured():
                default = (
                    self.settings.openai_default_model
                    if name == "openai"
                    else self.settings.anthropic_default_model
                )
                return ModelChoice(provider=name, model=default, tier=tier)
        raise RuntimeError(
            "No AI provider configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY."
        )

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        provider: str | None = None,
        model: str | None = None,
        tier: str | None = None,
    ) -> LLMResponse:
        if tier and not provider:
            choice = self.select_for_tier(tier)
            provider = choice.provider
            model = model or choice.model
        provider = provider or "openai"
        return await self.get_provider(provider).complete(messages, model=model)


def get_model_router() -> ModelRouter:
    return ModelRouter()
