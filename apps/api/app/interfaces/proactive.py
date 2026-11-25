"""Proactive Intelligence Engine boundary — schedules/monitors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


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


class ProactiveIntelligenceEngine(ABC):
    @abstractmethod
    async def list_workflows(self) -> list[ScheduledWorkflow]:
        raise NotImplementedError

    @abstractmethod
    async def evaluate(self) -> list[ProactiveAlert]:
        raise NotImplementedError
