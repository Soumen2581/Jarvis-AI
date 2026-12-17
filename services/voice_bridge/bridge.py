"""Zero-dependency bridge helper forwarding isair/jarvis state transitions to DevOS.

Uses only Python stdlib so it can be imported inside the isolated `.envs/voicejarvis`
environment without conflicting with isair/jarvis's pinned dependencies.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

# Maps isair/jarvis ListeningState enum values -> DevOS VoiceEventType strings.
ISAIR_STATE_TO_EVENT: dict[str, str] = {
    "wake_word": "voice.listening",
    "collecting": "voice.transcription_started",
    "hot_window": "voice.listening",
    "wake_detected": "voice.wake_detected",
    "thinking": "assistant.thinking",
    "speaking": "assistant.speaking",
    "interrupted": "assistant.interrupted",
    "error": "voice.error",
}


class DevOSVoiceBridgeClient:
    """Thin HTTP client sending voice events and heartbeats to DevOS FastAPI."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_token: str | None = None,
        session_id: str = "desktop-default",
        timeout_seconds: float = 10.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("DEVOS_API_URL", "http://127.0.0.1:8100")).rstrip("/")
        self.api_token = (api_token if api_token is not None else os.environ.get("DEVOS_API_TOKEN", "")).strip()
        self.session_id = session_id
        self.timeout_seconds = timeout_seconds

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"DevOS bridge HTTP {exc.code}: {detail}") from exc

    def heartbeat(self) -> dict[str, Any]:
        return self._post("/api/v1/voice/heartbeat", {})

    def emit_state(self, isair_state: str, **extra: Any) -> dict[str, Any]:
        event_name = ISAIR_STATE_TO_EVENT.get(isair_state.lower(), "voice.error")
        payload: dict[str, Any] = {
            "event": event_name,
            "session_id": self.session_id,
            **{k: v for k, v in extra.items() if v is not None},
        }
        return self._post("/api/v1/voice/events", payload)

    def emit_transcript(
        self,
        transcript: str,
        *,
        confidence: float | None = None,
        language: str | None = None,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "event": "voice.transcription_completed",
            "session_id": self.session_id,
            "transcript": transcript,
        }
        if confidence is not None:
            payload["confidence"] = confidence
        if language is not None:
            payload["language"] = language
        if conversation_id is not None:
            payload["conversation_id"] = conversation_id
        return self._post("/api/v1/voice/events", payload)
