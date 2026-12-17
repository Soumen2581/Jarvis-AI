"""Registration helper for OpenJarvis AgentRegistry."""

from __future__ import annotations

from typing import Any

from devos_agents.agents import DEVOS_AGENT_CLASSES
from devos_agents.base import DevOSAgentBase


def register_all_agents(registry: Any | None = None) -> list[str]:
    """Register all 7 DevOS custom agents idempotently into AgentRegistry."""
    target = registry
    if target is None:
        from openjarvis.core.registry import AgentRegistry

        target = AgentRegistry

    registered: list[str] = []
    for cls in DEVOS_AGENT_CLASSES:
        key = cls.agent_id
        exists = False
        has_fn = getattr(target, "get", None)
        if callable(has_fn):
            try:
                has_fn(key)
                exists = True
            except KeyError:
                exists = False
        if not exists:
            reg_val = getattr(target, "register_value", None)
            if callable(reg_val):
                reg_val(key, cls)
            else:
                target.register(key)(cls)
        registered.append(key)
    return registered


def get_agent_descriptors() -> list[dict[str, Any]]:
    return [cls.descriptor().__dict__ for cls in DEVOS_AGENT_CLASSES]


__all__ = ["DEVOS_AGENT_CLASSES", "DevOSAgentBase", "get_agent_descriptors", "register_all_agents"]
