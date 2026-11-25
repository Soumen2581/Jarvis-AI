"""Voice Engine boundary — STT/TTS (not implemented in current phases)."""

from __future__ import annotations

from abc import ABC, abstractmethod

from pydantic import BaseModel, Field


class Transcript(BaseModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    language: str | None = None


class SpeechAudio(BaseModel):
    format: str = "wav"
    sample_rate_hz: int = 16000
    # Audio bytes are never fabricated; adapters return real media or raise.
    unavailable_reason: str | None = "Voice engine not enabled"


class VoiceEngine(ABC):
    @abstractmethod
    async def transcribe(self, audio: bytes, *, content_type: str = "audio/wav") -> Transcript:
        raise NotImplementedError

    @abstractmethod
    async def synthesize(self, text: str, *, voice: str | None = None) -> SpeechAudio:
        raise NotImplementedError
