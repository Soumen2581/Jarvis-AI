"""Computer Interaction Engine boundary — browser/desktop (disabled by default)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum

from pydantic import BaseModel, Field


class ComputerActionType(StrEnum):
    BROWSER_NAVIGATE = "browser.navigate"
    BROWSER_CLICK = "browser.click"
    BROWSER_TYPE = "browser.type"
    DESKTOP_FOCUS = "desktop.focus"
    DESKTOP_SCREENSHOT = "desktop.screenshot"


class ComputerAction(BaseModel):
    action: ComputerActionType
    target: str | None = None
    payload: dict = Field(default_factory=dict)
    requires_approval: bool = True


class ComputerActionResult(BaseModel):
    ok: bool
    action: ComputerActionType
    message: str
    # Never claim success without a real adapter execution.
    executed: bool = False
    evidence: dict = Field(default_factory=dict)


class ComputerInteractionEngine(ABC):
    """Controlled host interaction. Must never imply unrestricted OS access."""

    @abstractmethod
    async def execute(self, action: ComputerAction) -> ComputerActionResult:
        raise NotImplementedError
