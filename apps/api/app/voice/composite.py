"""Composite VoiceEngine over configured STT/TTS providers."""

from __future__ import annotations

from app.interfaces.voice import SpeechAudio, STTProvider, Transcript, TTSProvider, VoiceEngine


class CompositeVoiceEngine(VoiceEngine):
    def __init__(self, stt: STTProvider, tts: TTSProvider) -> None:
        self.stt = stt
        self.tts = tts

    async def transcribe(self, audio: bytes, *, content_type: str = "audio/wav") -> Transcript:
        return await self.stt.transcribe(audio, content_type=content_type)

    async def synthesize(self, text: str, *, voice: str | None = None) -> SpeechAudio:
        return await self.tts.synthesize(text, voice=voice)
