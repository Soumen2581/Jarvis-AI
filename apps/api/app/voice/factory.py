"""Provider selection — never hardcode a single vendor into core callers."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.interfaces.voice import STTProvider, TTSProvider, VoiceEngine
from app.services.disabled_engines import DisabledVoiceEngine
from app.voice.composite import CompositeVoiceEngine
from app.voice.fake import FakeSTTProvider, FakeTTSProvider
from app.voice.local_audio import LocalWhisperSTTProvider, MacOSSayTTSProvider
from app.voice.openai_audio import OpenAISTTProvider, OpenAITTSProvider


def get_stt_provider(settings: Settings | None = None) -> STTProvider:
    settings = settings or get_settings()
    provider = (settings.voice_stt_provider or "auto").lower()
    if provider == "fake":
        return FakeSTTProvider()
    if provider == "disabled":
        return _DisabledSTT()
    if provider in {"local_whisper", "whisper"}:
        local = LocalWhisperSTTProvider(settings)
        return local if local.is_configured() else _DisabledSTT()
    if provider in {"openai", "auto"}:
        openai = OpenAISTTProvider(settings)
        if openai.is_configured():
            return openai
        if provider == "openai":
            return _DisabledSTT()
        # auto: fall back to fake in test env before probing host binaries
        if settings.env == "test":
            return FakeSTTProvider()
        local = LocalWhisperSTTProvider(settings)
        if local.is_configured():
            return local
        return _DisabledSTT()
    return _DisabledSTT()


def get_tts_provider(settings: Settings | None = None) -> TTSProvider:
    settings = settings or get_settings()
    provider = (settings.voice_tts_provider or "auto").lower()
    if provider == "fake":
        return FakeTTSProvider()
    if provider == "disabled":
        return _DisabledTTS()
    if provider in {"macos_say", "say"}:
        local = MacOSSayTTSProvider(settings)
        return local if local.is_configured() else _DisabledTTS()
    if provider in {"openai", "auto"}:
        openai = OpenAITTSProvider(settings)
        if openai.is_configured():
            return openai
        if provider == "openai":
            return _DisabledTTS()
        if settings.env == "test":
            return FakeTTSProvider()
        local = MacOSSayTTSProvider(settings)
        if local.is_configured():
            return local
        return _DisabledTTS()
    return _DisabledTTS()


def get_voice_engine(settings: Settings | None = None) -> VoiceEngine:
    settings = settings or get_settings()
    if not settings.voice_enabled:
        return DisabledVoiceEngine()
    return CompositeVoiceEngine(get_stt_provider(settings), get_tts_provider(settings))


class _DisabledSTT(STTProvider):
    name = "disabled"

    def is_configured(self) -> bool:
        return False

    async def transcribe(self, audio: bytes, *, content_type: str = "audio/webm", language: str | None = None):
        del audio, content_type, language

        raise RuntimeError(
            "Speech-to-text is not configured. Set OPENAI_API_KEY or VOICE_STT_PROVIDER=fake for tests."
        )


class _DisabledTTS(TTSProvider):
    name = "disabled"

    def is_configured(self) -> bool:
        return False

    async def synthesize(self, text: str, *, voice: str | None = None, speed: float = 1.0):
        del text, speed
        from app.interfaces.voice import SpeechAudio

        return SpeechAudio(
            unavailable_reason="Text-to-speech is not configured. Falling back to text only.",
            provider=self.name,
            voice=voice,
        )
