"""Deterministic fake STT/TTS for automated tests — not live audio providers."""

from __future__ import annotations

import base64

from app.interfaces.voice import SpeechAudio, STTProvider, Transcript, TTSProvider


class FakeSTTProvider(STTProvider):
    """Returns a fixed or payload-embedded transcript. Label tests as MOCK."""

    name = "fake_stt"

    def __init__(self, default_text: str = "Inspect my project and identify the biggest outstanding issue.") -> None:
        self.default_text = default_text

    def is_configured(self) -> bool:
        return True

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/webm",
        language: str | None = None,
    ) -> Transcript:
        del content_type, language
        if not audio:
            raise ValueError("Empty audio payload")
        # Allow tests to embed UTF-8 text after a magic prefix
        if audio.startswith(b"FAKE_STT:"):
            text = audio[len(b"FAKE_STT:") :].decode("utf-8", errors="replace")
        else:
            text = self.default_text
        return Transcript(text=text, confidence=0.91, language="en", provider=self.name, preview=True)


class FakeTTSProvider(TTSProvider):
    """Produces a tiny synthetic wav-like payload. Not a real voice."""

    name = "fake_tts"

    def is_configured(self) -> bool:
        return True

    async def synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> SpeechAudio:
        if not text.strip():
            return SpeechAudio(
                unavailable_reason="Empty text cannot be spoken",
                provider=self.name,
                voice=voice,
            )
        # Minimal RIFF/WAV header + silence — proves bytes exist without claiming human speech
        payload = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt "
        payload += (16).to_bytes(4, "little") + (1).to_bytes(2, "little") + (1).to_bytes(2, "little")
        payload += (8000).to_bytes(4, "little") + (8000).to_bytes(4, "little")
        payload += (1).to_bytes(2, "little") + (8).to_bytes(2, "little")
        payload += b"data" + (0).to_bytes(4, "little")
        # Embed speed marker for assertions
        marker = f"speed={speed:.2f}".encode()
        return SpeechAudio(
            format="wav",
            sample_rate_hz=8000,
            audio_base64=base64.b64encode(payload + marker).decode("ascii"),
            provider=self.name,
            voice=voice or "fake",
            unavailable_reason=None,
        )
