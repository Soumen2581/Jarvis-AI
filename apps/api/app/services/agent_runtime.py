"""Unified AgentRuntime abstraction so DevOS runs one primary intelligence engine.

Prevents Hermes Agent and OpenJarvis from acting as two competing primary
orchestrators simultaneously. The selected runtime is resolved explicitly from
`JARVIS_AGENT_RUNTIME` (`auto` | `hermes` | `openjarvis`), exposed in health
responses, and never switched silently without logging.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.integrations.hermes import HermesClient, HermesError
from app.integrations.openjarvis import OpenJarvisClient, OpenJarvisError
from app.services.task_agent_runtime import AgentRuntime, AgentRuntimeError

logger = get_logger("devos.agent_runtime")

RuntimeName = Literal["hermes", "openjarvis", "unavailable"]


@dataclass(frozen=True)
class RuntimeProbe:
    name: RuntimeName
    status: str  # ok | offline | disabled | error
    endpoint: str | None = None
    detail: str | None = None


class AgentRuntimeBackend(Protocol):
    name: RuntimeName

    async def probe(self) -> RuntimeProbe: ...
    async def list_models(self) -> list[dict[str, Any]]: ...


class HermesRuntime:
    """Primary autonomous agent runtime backed by Nous Research Hermes Agent."""

    name: RuntimeName = "hermes"

    def __init__(self, settings: Settings, client: HermesClient | None = None) -> None:
        self.settings = settings
        self.client = client or HermesClient.from_settings(settings)

    async def probe(self) -> RuntimeProbe:
        if not self.settings.hermes_enabled:
            return RuntimeProbe(
                name="hermes",
                status="disabled",
                endpoint=self.settings.hermes_base_url,
                detail="Set HERMES_ENABLED=true and HERMES_API_KEY to enable",
            )
        try:
            await self.client.health()
            return RuntimeProbe(name="hermes", status="ok", endpoint=self.settings.hermes_base_url)
        except HermesError as exc:
            return RuntimeProbe(
                name="hermes",
                status="offline",
                endpoint=self.settings.hermes_base_url,
                detail=str(exc),
            )

    async def list_models(self) -> list[dict[str, Any]]:
        return await self.client.list_models()


class OpenJarvisRuntime:
    """Legacy/optional compatibility runtime backed by OpenJarvis."""

    name: RuntimeName = "openjarvis"

    def __init__(self, settings: Settings, client: OpenJarvisClient | None = None) -> None:
        self.settings = settings
        self.client = client or OpenJarvisClient.from_settings(settings)

    async def probe(self) -> RuntimeProbe:
        if not self.settings.openjarvis_enabled:
            return RuntimeProbe(
                name="openjarvis",
                status="disabled",
                endpoint=self.settings.openjarvis_base_url,
                detail="Set OPENJARVIS_ENABLED=true to enable",
            )
        try:
            await self.client.health()
            return RuntimeProbe(
                name="openjarvis",
                status="ok",
                endpoint=self.settings.openjarvis_base_url,
            )
        except OpenJarvisError as exc:
            return RuntimeProbe(
                name="openjarvis",
                status="offline",
                endpoint=self.settings.openjarvis_base_url,
                detail=str(exc),
            )

    async def list_models(self) -> list[dict[str, Any]]:
        models = await self.client.list_models()
        return [m.model_dump() for m in models]


class UnavailableRuntime:
    """Fallback when neither Hermes nor OpenJarvis is enabled."""

    name: RuntimeName = "unavailable"

    def __init__(self, reason: str = "No agent runtime enabled (set HERMES_ENABLED=true).") -> None:
        self.reason = reason

    async def probe(self) -> RuntimeProbe:
        return RuntimeProbe(name="unavailable", status="disabled", detail=self.reason)

    async def list_models(self) -> list[dict[str, Any]]:
        return []


def resolve_active_runtime_name(settings: Settings | None = None) -> RuntimeName:
    """Determine the single primary agent runtime name without starting any process."""
    cfg = settings or get_settings()
    choice = cfg.jarvis_agent_runtime.strip().lower()
    if choice == "hermes":
        if cfg.hermes_configured:
            return "hermes"
        return "unavailable"
    if choice == "openjarvis":
        if cfg.openjarvis_configured:
            return "openjarvis"
        return "unavailable"
    # "auto": prefer Hermes as primary when configured, else OpenJarvis for legacy rollback.
    if cfg.hermes_configured and cfg.openjarvis_configured:
        logger.warning(
            "both_runtimes_enabled_selecting_hermes",
            selected="hermes",
            note="Hermes takes precedence over OpenJarvis when JARVIS_AGENT_RUNTIME=auto.",
        )
        return "hermes"
    if cfg.hermes_configured:
        return "hermes"
    if cfg.openjarvis_configured:
        return "openjarvis"
    return "unavailable"


def resolve_agent_runtime(settings: Settings | None = None) -> AgentRuntimeBackend:
    """Return the active `AgentRuntimeBackend` instance for the current settings."""
    cfg = settings or get_settings()
    selected = resolve_active_runtime_name(cfg)
    if selected == "hermes":
        return HermesRuntime(cfg)
    if selected == "openjarvis":
        return OpenJarvisRuntime(cfg)
    return UnavailableRuntime(
        reason=(
            f"Requested runtime '{cfg.jarvis_agent_runtime}' is not enabled or missing API key. "
            "Set HERMES_ENABLED=true and HERMES_API_KEY in .env."
        )
    )
