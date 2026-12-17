"""DevOS custom OpenJarvis agents package."""

from devos_agents.agents import (
    DEVOS_AGENT_CLASSES,
    AssistantAgent,
    CodingAgent,
    MemoryAgent,
    OrchestratorAgent,
    ReasoningAgent,
    ResearchAgent,
    SystemAgent,
)
from devos_agents.registry import get_agent_descriptors, register_all_agents

__all__ = [
    "DEVOS_AGENT_CLASSES",
    "AssistantAgent",
    "CodingAgent",
    "MemoryAgent",
    "OrchestratorAgent",
    "ReasoningAgent",
    "ResearchAgent",
    "SystemAgent",
    "get_agent_descriptors",
    "register_all_agents",
]
