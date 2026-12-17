"""Voice Engine boundary — STT/TTS, sessions, streaming interruption.

Voice is an additional channel into existing IntentRouter / orchestration.
Spoken text is never authorization to bypass approvals.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class VoiceSessionStatus(StrEnum):
    ACTIVE = "active"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"
    CLOSED = "closed"


class VoiceTurnRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class Transcript(BaseModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    language: str | None = None
    provider: str = "none"
    preview: bool = True


class SpeechAudio(BaseModel):
    format: str = "mp3"
    sample_rate_hz: int = 24000
    # Real media bytes or explicit unavailability — never fabricate success.
    audio_base64: str | None = None
    unavailable_reason: str | None = None
    provider: str = "none"
    voice: str | None = None

    @property
    def ok(self) -> bool:
        return bool(self.audio_base64) and not self.unavailable_reason


class VoiceSettings(BaseModel):
    tts_voice: str = "alloy"
    tts_speed: float = Field(default=1.0, ge=0.5, le=2.0)
    auto_speak: bool = True
    language: str | None = None


class STTProvider(ABC):
    """Speech-to-text adapter — no hardcoded vendor in core."""

    name: str

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/webm",
        language: str | None = None,
    ) -> Transcript:
        raise NotImplementedError


class TTSProvider(ABC):
    """Text-to-speech adapter."""

    name: str

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> SpeechAudio:
        raise NotImplementedError


class VoiceEngine(ABC):
    """Facade over STT + TTS used by services."""

    @abstractmethod
    async def transcribe(self, audio: bytes, *, content_type: str = "audio/wav") -> Transcript:
        raise NotImplementedError

    @abstractmethod
    async def synthesize(self, text: str, *, voice: str | None = None) -> SpeechAudio:
        raise NotImplementedError


class VoicePendingAction(BaseModel):
    """Consequential action proposed by voice — never auto-executed."""

    kind: str
    summary: str
    requires_confirmation: bool = True
    execution_session_id: UUID | None = None
    intent_action: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class VoiceReply(BaseModel):
    text: str
    intent_domain: str | None = None
    intent_action: str | None = None
    requires_approval: bool = False
    pending_action: VoicePendingAction | None = None
    speech: SpeechAudio | None = None
    memory_titles: list[str] = Field(default_factory=list)
    turn_id: UUID | None = None
