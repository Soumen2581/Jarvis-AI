"""JARVIS Core — intent understanding boundary."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class IntentDomain(StrEnum):
    DEVELOPER = "developer"
    MEMORY = "memory"
    INTELLIGENCE = "intelligence"
    SYSTEM = "system"
    VOICE = "voice"
    COMPUTER = "computer"
    PROACTIVE = "proactive"
    CONVERSATION = "conversation"
    UNKNOWN = "unknown"


class IntentRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    project_id: UUID | None = None
    channel: str = "dashboard"  # dashboard | voice | api | schedule | assistant
    metadata: dict[str, Any] = Field(default_factory=dict)
    # Optional short transcript for follow-up resolution (not chain-of-thought)
    conversation_history: str = ""


class IntentRoute(BaseModel):
    """Validated routing decision. Never grants permissions by itself."""

    domain: IntentDomain
    action: str
    confidence: float = Field(ge=0.0, le=1.0)
    requires_approval: bool = False
    target_service: str
    payload: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""
    # Phase 9 M2 — additive fields (backward compatible)
    entities: dict[str, Any] = Field(default_factory=dict)
    needs_clarification: bool = False
    clarification_question: str | None = None
    risk_level: str = Field(default="low")  # low | medium | high | critical
    routing_source: str = Field(default="heuristic")  # llm | heuristic | heuristic_fallback | …
    required_tools: list[str] = Field(default_factory=list)


class IntentRouter(ABC):
    """Route natural-language requests to subsystem coordinators."""

    @abstractmethod
    async def route(self, request: IntentRequest) -> IntentRoute:
        raise NotImplementedError
