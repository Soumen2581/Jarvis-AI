"""Pydantic contracts for the DevOS JARVIS integration layer."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class AssistantOrbState(StrEnum):
    """Real backend-driven states for the central assistant orb."""

    OFFLINE = "offline"
    INITIALIZING = "initializing"
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    REASONING = "reasoning"
    EXECUTING_TOOL = "executing_tool"
    SPEAKING = "speaking"
    INTERRUPTED = "interrupted"
    ERROR = "error"


class RoutingTier(StrEnum):
    """Logical complexity-based model execution tiers."""

    FAST = "fast"
    STANDARD = "standard"
    REASONING = "reasoning"


class ActionRiskClass(StrEnum):
    """Four-level action classification for tool & approval gates."""

    READ_ONLY = "read_only"
    REVERSIBLE = "reversible"
    EXTERNAL_SIDE_EFFECT = "external_side_effect"
    DESTRUCTIVE = "destructive"


class VoiceEventType(StrEnum):
    """Event contract shared by the desktop voice adapter and DevOS."""

    VOICE_LISTENING = "voice.listening"
    VOICE_WAKE_DETECTED = "voice.wake_detected"
    VOICE_TRANSCRIPTION_STARTED = "voice.transcription_started"
    VOICE_TRANSCRIPTION_COMPLETED = "voice.transcription_completed"
    ASSISTANT_THINKING = "assistant.thinking"
    ASSISTANT_SPEAKING = "assistant.speaking"
    ASSISTANT_INTERRUPTED = "assistant.interrupted"
    VOICE_ERROR = "voice.error"


class VoiceEvent(BaseModel):
    """Normalized voice pipeline event sent from the voice adapter to DevOS."""

    event: VoiceEventType
    session_id: str | None = None
    conversation_id: UUID | None = None
    project_id: UUID | None = None
    transcript: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    wake_word: str | None = None
    language: str | None = None
    audio_level: float | None = Field(default=None, ge=0.0, le=1.0)
    error: str | None = None
    client_request_id: str | None = Field(default=None, max_length=128)
    dispatch: bool = True
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)


class FeatureFlagsResponse(BaseModel):
    """Effective safe-by-default JARVIS feature flags."""

    hermes_enabled: bool = False
    openjarvis_enabled: bool
    voice_enabled: bool
    voice_daemon_enabled: bool
    wake_word_enabled: bool
    desktop_actions_enabled: bool
    autonomous_execution_enabled: bool
    proactive_enabled: bool


class ServiceStatus(BaseModel):
    """Health status of a single local runtime service."""

    name: str
    status: str  # ok | degraded | offline | disabled
    enabled: bool = True
    endpoint: str | None = None
    latency_ms: float | None = None
    detail: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SystemTelemetry(BaseModel):
    """Real host resource telemetry. Fields are null when unavailable — never fabricated."""

    platform: str
    machine: str
    cpu_count: int | None = None
    cpu_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    load_avg_1m: float | None = None
    memory_total_bytes: int | None = None
    memory_used_bytes: int | None = None
    memory_available_bytes: int | None = None
    memory_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    disk_total_bytes: int | None = None
    disk_free_bytes: int | None = None
    disk_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    external_storage_path: str | None = None
    external_storage_mounted: bool | None = None
    external_storage_total_bytes: int | None = None
    external_storage_free_bytes: int | None = None
    external_storage_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    docker_available: bool | None = None
    docker_containers: list[dict[str, Any]] = Field(default_factory=list)
    api_metrics: dict[str, Any] = Field(default_factory=dict)
    gpu_note: str | None = None
    source: str = "stdlib"


class OllamaModelInfo(BaseModel):
    """Read-only model metadata reported by the shared Ollama daemon."""

    name: str
    size_bytes: int | None = None
    digest: str | None = None
    modified_at: str | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    running: bool = False


class OpenJarvisModel(BaseModel):
    """Model metadata reported by OpenJarvis /v1/models."""

    id: str
    object: str = "model"
    owned_by: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class OpenJarvisAgent(BaseModel):
    """Agent entry returned by OpenJarvis /v1/agents."""

    id: str
    name: str
    status: str = "idle"
    agent_type: str | None = None
    model: str | None = None
    description: str | None = None
    tools: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolPermissionMeta(BaseModel):
    """Permission & risk metadata layered by DevOS onto discovered MCP/OpenJarvis tools."""

    name: str
    description: str = ""
    server: str | None = None
    input_schema: dict[str, Any] = Field(default_factory=dict)
    risk_class: ActionRiskClass = ActionRiskClass.EXTERNAL_SIDE_EFFECT
    required_permission: str = "operator"
    requires_approval: bool = True
    timeout_seconds: int = 30
    status: str = "available"


class OpenJarvisTrace(BaseModel):
    """Execution trace summary returned by OpenJarvis /v1/traces."""

    trace_id: str
    agent_id: str | None = None
    status: str = "unknown"
    model: str | None = None
    started_at: str | None = None
    duration_ms: float | None = None
    steps: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RuntimeHealthResponse(BaseModel):
    """Aggregated health response exposed to the DevOS frontend (never raw upstream URLs for secrets)."""

    status: str  # ok | degraded | offline
    orb_state: AssistantOrbState
    active_runtime: str = "unavailable"  # hermes | openjarvis | unavailable
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    active_model: str | None = None
    services: list[ServiceStatus] = Field(default_factory=list)
    telemetry: SystemTelemetry
    flags: FeatureFlagsResponse
    monitor: dict[str, Any] = Field(default_factory=dict)
