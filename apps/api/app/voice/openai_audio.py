"""OpenAI Whisper STT + TTS adapters — only active when OPENAI_API_KEY is set."""

from __future__ import annotations

import base64
import io

from app.core.config import Settings, get_settings
from app.interfaces.voice import SpeechAudio, STTProvider, Transcript, TTSProvider
from app.services.credentials import EnvCredentialStore


class OpenAISTTProvider(STTProvider):
    name = "openai_whisper"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_configured(self) -> bool:
        return bool(self.settings.openai_configured)

    async def _api_key(self) -> str | None:
        key = self.settings.openai_api_key
        if key and key.strip():
            return key.strip()
        return await EnvCredentialStore().get("OPENAI_API_KEY")

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/webm",
        language: str | None = None,
    ) -> Transcript:
        if not audio:
            raise ValueError("Empty audio payload")
        api_key = await self._api_key()
        if not api_key:
            raise RuntimeError("OpenAI STT is not configured")

        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key, timeout=self.settings.voice_request_timeout_seconds)
        ext = "webm"
        if "wav" in content_type:
            ext = "wav"
        elif "mpeg" in content_type or "mp3" in content_type:
            ext = "mp3"
        elif "ogg" in content_type:
            ext = "ogg"
        elif "mp4" in content_type or "m4a" in content_type:
            ext = "m4a"

        file_obj = io.BytesIO(audio)
        file_obj.name = f"utterance.{ext}"
        kwargs: dict = {
            "model": self.settings.voice_stt_model,
            "file": file_obj,
        }
        if language:
            kwargs["language"] = language
        result = await client.audio.transcriptions.create(**kwargs)
        text = (getattr(result, "text", None) or str(result) or "").strip()
        if not text:
            raise RuntimeError("Transcription returned empty text")
        return Transcript(
            text=text,
            confidence=0.8,
            language=language,
            provider=self.name,
            preview=True,
        )


class OpenAITTSProvider(TTSProvider):
    name = "openai_tts"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_configured(self) -> bool:
        return bool(self.settings.openai_configured)

    async def _api_key(self) -> str | None:
        key = self.settings.openai_api_key
        if key and key.strip():
            return key.strip()
        return await EnvCredentialStore().get("OPENAI_API_KEY")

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
        api_key = await self._api_key()
        if not api_key:
            return SpeechAudio(
                unavailable_reason="OpenAI TTS is not configured",
                provider=self.name,
                voice=voice,
            )

        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key, timeout=self.settings.voice_request_timeout_seconds)
        chosen = voice or self.settings.voice_tts_voice
        try:
            response = await client.audio.speech.create(
                model=self.settings.voice_tts_model,
                voice=chosen,
                input=text[:4096],
                speed=max(0.5, min(2.0, speed)),
                response_format="mp3",
            )
            raw = await response.aread()
        except Exception as exc:  # noqa: BLE001
            return SpeechAudio(
                unavailable_reason=f"TTS failed: {exc}",
                provider=self.name,
                voice=chosen,
            )
        if not raw:
            return SpeechAudio(
                unavailable_reason="TTS returned empty audio",
                provider=self.name,
                voice=chosen,
            )
        return SpeechAudio(
            format="mp3",
            sample_rate_hz=24000,
            audio_base64=base64.b64encode(raw).decode("ascii"),
            provider=self.name,
            voice=chosen,
            unavailable_reason=None,
        )
