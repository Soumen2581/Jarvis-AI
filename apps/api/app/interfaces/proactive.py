"""Proactive Intelligence Engine — schedules, monitors, recommendations.

Integrates with IntentRouter, memory, orchestration, approvals, and events.
Does not replace the orchestrator. LLMs never authorize actions.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ProactiveAutonomyLevel(StrEnum):
    """Proactive autonomy — distinct from project AutonomyLevel (dev workflow)."""

    LEVEL_0_MONITOR = "0"  # observe only
    LEVEL_1_RECOMMEND = "1"  # default — suggestions/plans, no execute
    LEVEL_2_APPROVED_EXECUTION = "2"  # execute only after explicit human approval
    LEVEL_3_RESTRICTED = "3"  # pre-authorized low-risk reversible only
    # LEVEL 4 unrestricted — intentionally not implemented


class ScheduleKind(StrEnum):
    ONCE = "once"
    INTERVAL = "interval"
    CRON = "cron"
    CONDITIONAL = "conditional"


class RecommendationStatus(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"
    EXPIRED = "expired"
    EXECUTED = "executed"


class ScheduledWorkflow(BaseModel):
    id: str
    name: str
    cron: str | None = None
    interval_seconds: int | None = None
    enabled: bool = False
    project_id: UUID | None = None
    requires_approval: bool = True
    payload: dict = Field(default_factory=dict)


class ProactiveAlert(BaseModel):
    title: str
    body: str
    severity: str = "info"
    created_at: datetime | None = None
    project_id: UUID | None = None
    source_event_id: str | None = None


class RecommendationProvenance(BaseModel):
    event_ids: list[str] = Field(default_factory=list)
    memory_titles: list[str] = Field(default_factory=list)
    signals: list[str] = Field(default_factory=list)
    rationale: str = ""
    decision_version: str = "phase8.v1"


class ProactiveRecommendation(BaseModel):
    id: str | None = None
    project_id: UUID | None = None
    title: str
    summary: str
    priority: str = "medium"
    impact: str = "medium"
    status: RecommendationStatus = RecommendationStatus.OPEN
    fingerprint: str
    provenance: RecommendationProvenance
    proposed_action: str | None = None
    requires_approval: bool = True
    autonomy_min_level: ProactiveAutonomyLevel = ProactiveAutonomyLevel.LEVEL_2_APPROVED_EXECUTION


class ProactiveIntelligenceEngine(ABC):
    @abstractmethod
    async def list_workflows(self) -> list[ScheduledWorkflow]:
        raise NotImplementedError

    @abstractmethod
    async def evaluate(self) -> list[ProactiveAlert]:
        raise NotImplementedError

    async def tick(self) -> dict[str, Any]:
        """Optional scheduler/monitor tick — default no-op for disabled engines."""
        return {"ok": False, "executed": False, "message": "tick not implemented"}
