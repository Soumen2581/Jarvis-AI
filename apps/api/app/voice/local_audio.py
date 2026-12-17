"""Lightweight local STT/TTS adapters for Apple Silicon / POSIX hosts.

- `MacOSSayTTSProvider`: zero-download, zero-VRAM TTS using built-in `/usr/bin/say`.
- `LocalWhisperSTTProvider`: invokes an already-installed `whisper-cli` (whisper.cpp),
  `mlx_whisper`, or `whisper` CLI binary. Never downloads models automatically.
"""

from __future__ import annotations

import asyncio
import base64
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from app.core.config import Settings, get_settings
from app.interfaces.voice import SpeechAudio, STTProvider, Transcript, TTSProvider

_OPENAI_TO_MACOS_VOICE: dict[str, str] = {
    "alloy": "Daniel",
    "echo": "Daniel",
    "fable": "Daniel",
    "onyx": "Daniel",
    "nova": "Samantha",
    "shimmer": "Samantha",
}
_SAFE_VOICE_RE = re.compile(r"^[A-Za-z0-9 _()-]{1,48}$")


def _resolve_macos_voice(requested: str | None) -> str:
    if not requested or not requested.strip():
        return "Daniel"
    cleaned = requested.strip()
    mapped = _OPENAI_TO_MACOS_VOICE.get(cleaned.lower())
    if mapped:
        return mapped
    if _SAFE_VOICE_RE.match(cleaned):
        return cleaned
    return "Daniel"


class MacOSSayTTSProvider(TTSProvider):
    """Built-in macOS speech synthesis (`/usr/bin/say`) returning 22.05 kHz WAV bytes."""

    name = "macos_say"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_configured(self) -> bool:
        return sys.platform == "darwin" and shutil.which("say") is not None

    async def synthesize(
        self,
        text: str,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> SpeechAudio:
        cleaned = (text or "").strip()
        chosen = _resolve_macos_voice(voice or self.settings.voice_tts_voice)
        if not cleaned:
            return SpeechAudio(
                unavailable_reason="Empty text cannot be spoken",
                provider=self.name,
                voice=chosen,
            )
        say_bin = shutil.which("say")
        if sys.platform != "darwin" or not say_bin:
            return SpeechAudio(
                unavailable_reason="macOS `say` is unavailable on this host",
                provider=self.name,
                voice=chosen,
            )

        rate_wpm = max(90, min(360, round(180 * max(0.5, min(2.0, speed)))))
        timeout = float(self.settings.voice_request_timeout_seconds)
        fd, out_path = tempfile.mkstemp(prefix="devos-tts-", suffix=".wav")
        os.close(fd)
        try:
            proc = await asyncio.create_subprocess_exec(
                say_bin,
                "-v",
                chosen,
                "-r",
                str(rate_wpm),
                "--data-format=LEI16@22050",
                "-o",
                out_path,
                cleaned[:4096],
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except TimeoutError:
                proc.kill()
                await proc.communicate()
                return SpeechAudio(
                    unavailable_reason=f"macOS say timed out after {timeout:.0f}s",
                    provider=self.name,
                    voice=chosen,
                )

            if proc.returncode != 0:
                err = (stderr or b"").decode("utf-8", errors="replace").strip()
                # If a custom voice name is missing, retry once with default system voice.
                if chosen != "Daniel" and "not found" in err.lower():
                    return await self.synthesize(cleaned, voice="Daniel", speed=speed)
                return SpeechAudio(
                    unavailable_reason=f"macOS say exited {proc.returncode}: {err[:200]}",
                    provider=self.name,
                    voice=chosen,
                )

            raw = Path(out_path).read_bytes()
            if len(raw) <= 44:
                return SpeechAudio(
                    unavailable_reason="macOS say produced empty WAV audio",
                    provider=self.name,
                    voice=chosen,
                )
            return SpeechAudio(
                format="wav",
                sample_rate_hz=22050,
                audio_base64=base64.b64encode(raw).decode("ascii"),
                provider=self.name,
                voice=chosen,
                unavailable_reason=None,
            )
        finally:
            try:
                os.unlink(out_path)
            except OSError:
                pass


class LocalWhisperSTTProvider(STTProvider):
    """Local Whisper CLI wrapper (`whisper-cli`, `mlx_whisper`, or `whisper`).

    Requires an already-installed binary; never downloads models implicitly.
    """

    name = "local_whisper"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @staticmethod
    def _detect_binary() -> tuple[str, str] | None:
        for candidate in ("whisper-cli", "mlx_whisper", "whisper"):
            path = shutil.which(candidate)
            if path:
                return candidate, path
        return None

    def is_configured(self) -> bool:
        detected = self._detect_binary()
        if detected is None:
            return False
        kind, _ = detected
        if kind == "whisper-cli":
            model = (self.settings.voice_stt_model or "").strip()
            return bool(model and Path(model).is_file())
        return True

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/webm",
        language: str | None = None,
    ) -> Transcript:
        if not audio:
            raise ValueError("Empty audio payload")
        detected = self._detect_binary()
        if detected is None:
            raise RuntimeError(
                "No local Whisper CLI found (install whisper-cli, mlx_whisper, or whisper, "
                "or set OPENAI_API_KEY)."
            )
        kind, binary = detected
        timeout = float(self.settings.voice_request_timeout_seconds)
        ext = "wav"
        ct = (content_type or "").lower()
        if "webm" in ct:
            ext = "webm"
        elif "ogg" in ct:
            ext = "ogg"
        elif "mp4" in ct or "m4a" in ct:
            ext = "m4a"
        elif "mpeg" in ct or "mp3" in ct:
            ext = "mp3"

        with tempfile.TemporaryDirectory(prefix="devos-stt-") as tmpdir:
            tmp = Path(tmpdir)
            src = tmp / f"input.{ext}"
            src.write_bytes(audio)
            wav_path = src
            if ext != "wav":
                ffmpeg = shutil.which("ffmpeg")
                if not ffmpeg:
                    raise RuntimeError("ffmpeg is required to transcode non-WAV audio for local Whisper")
                wav_path = tmp / "input.wav"
                conv = await asyncio.create_subprocess_exec(
                    ffmpeg,
                    "-y",
                    "-i",
                    str(src),
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    str(wav_path),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
                _, cerr = await asyncio.wait_for(conv.communicate(), timeout=timeout)
                if conv.returncode != 0:
                    raise RuntimeError(
                        f"ffmpeg conversion failed: {cerr.decode('utf-8', errors='replace')[:200]}"
                    )

            model = self.settings.voice_stt_model or "base"
            if kind == "whisper-cli":
                cmd = [binary, "-f", str(wav_path), "-nt", "-np"]
                if model and Path(model).is_file():
                    cmd.extend(["-m", model])
                if language:
                    cmd.extend(["-l", language])
            else:
                cmd = [
                    binary,
                    str(wav_path),
                    "--output-format",
                    "txt",
                    "--output-dir",
                    str(tmp),
                ]
                if model and model != "whisper-1":
                    cmd.extend(["--model", model])
                if language:
                    cmd.extend(["--language", language])

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except TimeoutError as exc:
                proc.kill()
                await proc.communicate()
                raise RuntimeError(f"{kind} timed out after {timeout:.0f}s") from exc

            if proc.returncode != 0:
                raise RuntimeError(
                    f"{kind} exited {proc.returncode}: {stderr.decode('utf-8', errors='replace')[:240]}"
                )

            txt_file = tmp / f"{wav_path.stem}.txt"
            if kind != "whisper-cli" and txt_file.is_file():
                text = txt_file.read_text(encoding="utf-8", errors="replace").strip()
            else:
                text = stdout.decode("utf-8", errors="replace").strip()

            if not text:
                raise RuntimeError(f"{kind} returned empty transcript")
            return Transcript(
                text=text,
                confidence=0.8,
                language=language,
                provider=f"local_{kind}",
                preview=True,
            )
