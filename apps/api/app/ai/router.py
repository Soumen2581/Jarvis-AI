"""Model router — task-class selection + budget-aware completion (Phase 9 M4).

Reuses this single ModelRouter. Does not create a parallel routing engine.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.base import LLMMessage, LLMProvider, LLMResponse
from app.ai.ollama_provider import OllamaProvider
from app.ai.openai_provider import OpenAIProvider
from app.ai.openjarvis_provider import OpenJarvisProvider
from app.ai.registry import (
    CRITICAL_TASKS,
    TASK_DEFAULT_TIER,
    ModelRegistry,
    ModelSpec,
    TaskClass,
    get_model_registry,
)
from app.core.config import Settings, get_settings
from app.schemas.ai import AIProviderStatus, AIStatusResponse
from app.models.usage import UsageEvent
from app.services.budget import (
    BudgetDenied,
    BudgetScope,
    actual_cost_usd,
    commit_reservation,
    estimate_cost_usd,
    estimate_tokens_from_messages,
    reserve_budget,
)
from decimal import Decimal


@dataclass(frozen=True)
class ModelChoice:
    provider: str
    model: str
    tier: str
    task_class: str = TaskClass.CHAT
    rationale: str = ""
    pricing_unknown: bool = False
    spec: ModelSpec | None = None


class ModelRouter:
    """Model Intelligence boundary used by orchestrator/agents/assistant."""

    def __init__(
        self,
        settings: Settings | None = None,
        registry: ModelRegistry | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.registry = registry or get_model_registry()
        self._providers: dict[str, LLMProvider] = {
            "openai": OpenAIProvider(self.settings),
            "anthropic": AnthropicProvider(self.settings),
            "openjarvis": OpenJarvisProvider(self.settings),
            "ollama": OllamaProvider(self.settings),
        }
        # Legacy tier map (defaults follow registry + settings models)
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
        self.last_decision: ModelChoice | None = None

    def status(self) -> AIStatusResponse:
        openai = self._providers.get("openai")
        anthropic = self._providers.get("anthropic")
        openjarvis = self._providers.get("openjarvis")
        ollama = self._providers.get("ollama")
        openai_ok = bool(openai and openai.is_configured())
        anthropic_ok = bool(anthropic and anthropic.is_configured())
        openjarvis_ok = bool(openjarvis and openjarvis.is_configured())
        ollama_ok = bool(ollama and ollama.is_configured())
        ollama_default = self.settings.ollama_default_model.strip()
        if not ollama_default and ollama_ok and isinstance(ollama, OllamaProvider):
            models = ollama.discover_models_sync()
            ollama_default = models[0] if models else ""
        providers = [
            AIProviderStatus(
                provider="openai",
                configured=openai_ok,
                default_model=self.settings.openai_default_model,
                message=(
                    "OpenAI ready"
                    if openai_ok
                    else "Set OPENAI_API_KEY to enable OpenAI. The rest of DevOS runs without it."
                ),
            ),
            AIProviderStatus(
                provider="anthropic",
                configured=anthropic_ok,
                default_model=self.settings.anthropic_default_model,
                message=(
                    "Anthropic ready"
                    if anthropic_ok
                    else "Set ANTHROPIC_API_KEY to enable Anthropic (optional)."
                ),
            ),
            AIProviderStatus(
                provider="openjarvis",
                configured=openjarvis_ok,
                default_model=self.settings.openjarvis_default_model or "(auto-discover)",
                message=(
                    f"OpenJarvis enabled ({self.settings.openjarvis_base_url})"
                    if openjarvis_ok
                    else "Set OPENJARVIS_ENABLED=true to enable local OpenJarvis intelligence plane."
                ),
            ),
            AIProviderStatus(
                provider="ollama",
                configured=ollama_ok,
                default_model=ollama_default or "(auto-discover)",
                message=(
                    f"Ollama ready ({self.settings.normalized_ollama_host})"
                    if ollama_ok
                    else (
                        f"Ollama enabled ({self.settings.normalized_ollama_host}) but no chat model reachable."
                        if self.settings.ollama_enabled
                        else "Set OLLAMA_ENABLED=true to enable the shared local Ollama runtime."
                    )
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
        self._providers[name] = provider

    def configured_providers(self) -> set[str]:
        return {n for n, p in self._providers.items() if p.is_configured()}

    def select_for_tier(self, tier: str = "standard") -> ModelChoice:
        """Backward-compatible tier selection."""
        return self.select_for_task(TaskClass.CHAT, tier=tier)

    def select_for_task(
        self,
        task_class: str,
        *,
        tier: str | None = None,
        preferred_provider: str | None = None,
        preferred_model: str | None = None,
    ) -> ModelChoice:
        ollama = self._providers.get("ollama")
        if isinstance(ollama, OllamaProvider):
            ollama.sync_registry(self.registry)
        configured = self.configured_providers()
        if not configured:
            raise RuntimeError(
                "No AI provider configured. Set OLLAMA_ENABLED=true, OPENAI_API_KEY, or ANTHROPIC_API_KEY."
            )
        want_tier = tier or TASK_DEFAULT_TIER.get(task_class, "standard")
        spec, rationale = self.registry.find(
            task_class=task_class,
            tier=want_tier,
            provider_configured=configured,
            preferred_provider=preferred_provider,
            preferred_model=preferred_model,
        )
        if spec is None:
            # Critical: do not silent-downgrade
            if task_class in CRITICAL_TASKS:
                raise RuntimeError(rationale or f"No suitable model for {task_class}")
            # Non-critical fallback to legacy tier map
            provider_name, model = self._tier_map.get(want_tier, self._tier_map["standard"])
            if provider_name not in configured:
                provider_name = next(iter(configured))
                if provider_name == "openai":
                    model = self.settings.openai_default_model
                elif provider_name == "anthropic":
                    model = self.settings.anthropic_default_model
                elif provider_name == "ollama" and isinstance(ollama, OllamaProvider):
                    model = ollama.resolve_model()
                else:
                    model = self.settings.openjarvis_default_model
            choice = ModelChoice(
                provider=provider_name,
                model=model,
                tier=want_tier,
                task_class=task_class,
                rationale=f"Legacy fallback: {rationale}",
                pricing_unknown=True,
            )
            self.last_decision = choice
            return choice

        choice = ModelChoice(
            provider=spec.provider,
            model=spec.model,
            tier=want_tier,
            task_class=task_class,
            rationale=rationale,
            pricing_unknown=spec.input_price_per_1k is None,
            spec=spec,
        )
        self.last_decision = choice
        return choice

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        provider: str | None = None,
        model: str | None = None,
        tier: str | None = None,
        task_class: str | None = None,
        db: AsyncSession | None = None,
        user_id: UUID | None = None,
        project_id: UUID | None = None,
        execution_session_id: UUID | None = None,
        conversation_id: UUID | None = None,
        task_id: UUID | None = None,
        client_request_id: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        response_format: dict[str, Any] | None = None,
        enforce_budget: bool | None = None,
    ) -> LLMResponse:
        tc = task_class or TaskClass.CHAT
        tier_alias = {"fast": "economy", "reasoning": "strong"}.get(tier or "", tier)
        choice = self.select_for_task(
            tc,
            tier=tier_alias,
            preferred_provider=provider,
            preferred_model=model,
        )
        provider = choice.provider
        model = choice.model
        max_out = max_output_tokens or self.settings.ai_default_max_output_tokens
        enforce = (
            self.settings.ai_budget_enforcement if enforce_budget is None else enforce_budget
        )

        spec = choice.spec or self.registry.get(provider, model)
        if spec is None:
            spec = ModelSpec(
                provider=provider,
                model=model,
                capabilities=["chat"],
                input_price_per_1k=None,
                output_price_per_1k=None,
                suitable_tasks=[tc],
                pricing_source="unknown_model",
            )

        tokens_in_est = estimate_tokens_from_messages(messages)
        estimated, pricing_unknown = estimate_cost_usd(
            spec, tokens_in=tokens_in_est, tokens_out=max_out, settings=self.settings
        )

        reservation = None
        scope = BudgetScope(
            user_id=user_id,
            project_id=project_id,
            execution_session_id=execution_session_id,
            conversation_id=conversation_id,
        )
        if enforce:
            if db is None:
                raise BudgetDenied(
                    "Budget enforcement requires a database session; "
                    "refusing to call provider without accounting."
                )
            reservation = await reserve_budget(
                db,
                spec=spec,
                estimated_usd=estimated,
                pricing_unknown=pricing_unknown,
                task_class=tc,
                routing_tier=choice.tier,
                routing_rationale=choice.rationale,
                scope=scope,
                client_request_id=client_request_id,
                settings=self.settings,
            )

        try:
            import inspect

            provider_impl = self.get_provider(provider)
            call_kwargs: dict[str, Any] = {"model": model}
            sig = inspect.signature(provider_impl.complete)
            if temperature is not None and "temperature" in sig.parameters:
                call_kwargs["temperature"] = temperature
            if max_output_tokens is not None and "max_output_tokens" in sig.parameters:
                call_kwargs["max_output_tokens"] = max_output_tokens
            if response_format is not None and "response_format" in sig.parameters:
                call_kwargs["response_format"] = response_format
            response = await provider_impl.complete(messages, **call_kwargs)
        except Exception as exc:
            if reservation is not None and db is not None:
                await commit_reservation(
                    db,
                    reservation,
                    actual_usd=Decimal("0"),
                    tokens_in=0,
                    tokens_out=0,
                    task_id=task_id,
                    failure=True,
                    failure_reason=str(exc),
                )
            raise

        tokens_in = int(response.usage.tokens_in or tokens_in_est)
        tokens_out = int(response.usage.tokens_out or 0)
        actual, actual_unknown = actual_cost_usd(
            spec, tokens_in=tokens_in, tokens_out=tokens_out, settings=self.settings
        )
        if reservation is not None and db is not None:
            await commit_reservation(
                db,
                reservation,
                actual_usd=actual,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                task_id=task_id,
            )
        elif db is not None:
            # Accounting without hard enforcement (tests / soft mode)
            db.add(
                UsageEvent(
                    provider=provider,
                    model=model or "unknown",
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    cost_usd=actual,
                    task_id=task_id,
                    task_class=tc,
                    routing_tier=choice.tier,
                    routing_rationale=choice.rationale,
                    estimated_cost_usd=estimated,
                    user_id=user_id,
                    project_id=project_id,
                    execution_session_id=execution_session_id,
                    conversation_id=conversation_id,
                    client_request_id=client_request_id,
                    status="ok",
                    pricing_unknown="true" if (pricing_unknown or actual_unknown) else "false",
                )
            )
            await db.flush()

        if response.raw is None:
            response.raw = {}
        if isinstance(response.raw, dict):
            response.raw["routing"] = {
                "task_class": tc,
                "tier": choice.tier,
                "rationale": choice.rationale,
                "pricing_unknown": pricing_unknown or actual_unknown,
                "estimated_usd": float(estimated),
                "actual_usd": float(actual),
            }
        return response

    async def complete_stream(
        self,
        messages: list[LLMMessage],
        *,
        provider: str | None = None,
        model: str | None = None,
        tier: str | None = None,
        task_class: str | None = None,
        db: AsyncSession | None = None,
        user_id: UUID | None = None,
        project_id: UUID | None = None,
        execution_session_id: UUID | None = None,
        conversation_id: UUID | None = None,
        task_id: UUID | None = None,
        client_request_id: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        cancel_event: asyncio.Event | None = None,
        enforce_budget: bool | None = None,
    ) -> AsyncIterator[str]:
        """Budget-aware streaming completion with clean cancellation reconciliation."""
        tc = task_class or TaskClass.CHAT
        tier_alias = {"fast": "economy", "reasoning": "strong"}.get(tier or "", tier)
        choice = self.select_for_task(
            tc,
            tier=tier_alias,
            preferred_provider=provider,
            preferred_model=model,
        )
        chosen_provider = choice.provider
        chosen_model = choice.model
        max_out = max_output_tokens or self.settings.ai_default_max_output_tokens
        enforce = (
            self.settings.ai_budget_enforcement if enforce_budget is None else enforce_budget
        )

        spec = choice.spec or self.registry.get(chosen_provider, chosen_model)
        if spec is None:
            spec = ModelSpec(
                provider=chosen_provider,
                model=chosen_model,
                capabilities=["chat"],
                input_price_per_1k=None,
                output_price_per_1k=None,
                suitable_tasks=[tc],
                pricing_source="unknown_model",
            )

        tokens_in_est = estimate_tokens_from_messages(messages)
        estimated, pricing_unknown = estimate_cost_usd(
            spec, tokens_in=tokens_in_est, tokens_out=max_out, settings=self.settings
        )
        reservation = None
        if enforce:
            if db is None:
                raise BudgetDenied(
                    "Budget enforcement requires a database session; "
                    "refusing to stream without accounting."
                )
            reservation = await reserve_budget(
                db,
                spec=spec,
                estimated_usd=estimated,
                pricing_unknown=pricing_unknown,
                task_class=tc,
                routing_tier=choice.tier,
                routing_rationale=choice.rationale,
                scope=BudgetScope(
                    user_id=user_id,
                    project_id=project_id,
                    execution_session_id=execution_session_id,
                    conversation_id=conversation_id,
                ),
                client_request_id=client_request_id,
                settings=self.settings,
            )

        import inspect

        provider_impl = self.get_provider(chosen_provider)
        emitted_chars = 0
        failed_reason: str | None = None
        try:
            stream_fn = getattr(provider_impl, "complete_stream", None)
            if callable(stream_fn):
                s_kwargs: dict[str, Any] = {"model": chosen_model}
                sig = inspect.signature(stream_fn)
                if temperature is not None and "temperature" in sig.parameters:
                    s_kwargs["temperature"] = temperature
                if max_output_tokens is not None and "max_output_tokens" in sig.parameters:
                    s_kwargs["max_output_tokens"] = max_output_tokens
                async for delta in stream_fn(messages, **s_kwargs):
                    if cancel_event is not None and cancel_event.is_set():
                        raise asyncio.CancelledError("Cancelled via cancel_event")
                    emitted_chars += len(delta)
                    yield delta
            else:
                if cancel_event is not None and cancel_event.is_set():
                    raise asyncio.CancelledError("Cancelled via cancel_event")
                resp = await provider_impl.complete(messages, model=chosen_model)
                if resp.content:
                    emitted_chars += len(resp.content)
                    yield resp.content
        except asyncio.CancelledError:
            failed_reason = "cancelled"
            raise
        except Exception as exc:
            failed_reason = str(exc)
            raise
        finally:
            if reservation is not None and db is not None:
                stream_usage = getattr(provider_impl, "last_stream_usage", None)
                if stream_usage is not None and (stream_usage.tokens_in or stream_usage.tokens_out):
                    actual_in = int(stream_usage.tokens_in)
                    actual_out = int(stream_usage.tokens_out)
                else:
                    actual_in = tokens_in_est
                    actual_out = max(0, emitted_chars // 4)
                try:
                    if failed_reason is not None and emitted_chars == 0:
                        await asyncio.shield(
                            commit_reservation(
                                db,
                                reservation,
                                actual_usd=Decimal("0"),
                                tokens_in=0,
                                tokens_out=0,
                                task_id=task_id,
                                failure=True,
                                failure_reason=failed_reason,
                            )
                        )
                    else:
                        actual, _ = actual_cost_usd(
                            spec,
                            tokens_in=actual_in,
                            tokens_out=actual_out,
                            settings=self.settings,
                        )
                        await asyncio.shield(
                            commit_reservation(
                                db,
                                reservation,
                                actual_usd=actual,
                                tokens_in=actual_in,
                                tokens_out=actual_out,
                                task_id=task_id,
                                failure=failed_reason is not None,
                                failure_reason=failed_reason,
                            )
                        )
                except Exception:  # noqa: BLE001
                    pass


def get_model_router() -> ModelRouter:
    return ModelRouter()
