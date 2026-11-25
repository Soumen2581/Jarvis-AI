"""Explicitly disabled JARVIS engines — refuse rather than fabricate."""

from __future__ import annotations

from app.interfaces.computer import (
    ComputerAction,
    ComputerActionResult,
    ComputerInteractionEngine,
)
from app.interfaces.proactive import (
    ProactiveAlert,
    ProactiveIntelligenceEngine,
    ScheduledWorkflow,
)
from app.interfaces.voice import SpeechAudio, Transcript, VoiceEngine


class DisabledVoiceEngine(VoiceEngine):
    async def transcribe(self, audio: bytes, *, content_type: str = "audio/wav") -> Transcript:
        raise RuntimeError("Voice engine is not enabled in this phase. No transcription was performed.")

    async def synthesize(self, text: str, *, voice: str | None = None) -> SpeechAudio:
        return SpeechAudio(unavailable_reason="Voice engine is not enabled in this phase.")


class DisabledComputerEngine(ComputerInteractionEngine):
    async def execute(self, action: ComputerAction) -> ComputerActionResult:
        return ComputerActionResult(
            ok=False,
            action=action.action,
            executed=False,
            message=(
                "Computer interaction is disabled. Unrestricted host access is never granted. "
                "No browser/desktop action was performed."
            ),
        )


class DisabledProactiveEngine(ProactiveIntelligenceEngine):
    async def list_workflows(self) -> list[ScheduledWorkflow]:
        return []

    async def evaluate(self) -> list[ProactiveAlert]:
        return []
