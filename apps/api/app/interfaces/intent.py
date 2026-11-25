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
    UNKNOWN = "unknown"


class IntentRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    project_id: UUID | None = None
    channel: str = "dashboard"  # dashboard | voice | api | schedule
    metadata: dict[str, Any] = Field(default_factory=dict)


class IntentRoute(BaseModel):
    domain: IntentDomain
    action: str
    confidence: float = Field(ge=0.0, le=1.0)
    requires_approval: bool = False
    target_service: str
    payload: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""


class IntentRouter(ABC):
    """Route natural-language requests to subsystem coordinators."""

    @abstractmethod
    async def route(self, request: IntentRequest) -> IntentRoute:
        raise NotImplementedError
