"""Base classes for DevOS custom agents targeting OpenJarvis AgentRegistry.

When installed inside the OpenJarvis environment, subclasses inherit directly
from ``openjarvis.agents._stubs.ToolUsingAgent`` (or ``BaseAgent``). When
imported in isolated CI without OpenJarvis installed, a minimal compatible
base is provided so agent contracts, registration, cancellation, and trace IDs
can still be verified deterministically.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

try:  # pragma: no cover - exercised when installed in .envs/openjarvis
    from openjarvis.agents._stubs import AgentContext, AgentResult, BaseAgent
    from openjarvis.core.events import Event, EventType

    HAS_OPENJARVIS = True
except ImportError:
    HAS_OPENJARVIS = False

    @dataclass
    class AgentContext:  # type: ignore[no-redef]
        conversation: Any = None
        tools: list[str] = field(default_factory=list)
        memory_results: list[Any] = field(default_factory=list)
        metadata: dict[str, Any] = field(default_factory=dict)

    @dataclass
    class AgentResult:  # type: ignore[no-redef]
        content: str
        tool_results: list[Any] = field(default_factory=list)
        turns: int = 0
        metadata: dict[str, Any] = field(default_factory=dict)

    class BaseAgent:  # type: ignore[no-redef]
        agent_id: str = ""
        accepts_tools: bool = False
        supports_managed_tool_fallback: bool = False
        required_capabilities: tuple[str, ...] = ()
        uses_direct_operations: bool = False

        def __init__(
            self,
            engine: Any,
            model: str,
            *,
            bus: Any = None,
            temperature: float | None = None,
            max_tokens: int | None = None,
            prompt_builder: Any = None,
            engine_options: dict[str, Any] | None = None,
            capability_policy: Any = None,
            rate_limiter: Any = None,
            agent_id: str | None = None,
            tools: list[Any] | None = None,
        ) -> None:
            self._engine = engine
            self._model = model
            self._bus = bus
            self._temperature = temperature
            self._max_tokens = max_tokens
            self._prompt_builder = prompt_builder
            self._engine_options = dict(engine_options or {})
            self._capability_policy = capability_policy
            self._rate_limiter = rate_limiter
            self._runtime_agent_id = agent_id or getattr(self, "agent_id", "")
            self._tools = list(tools or [])


@dataclass(frozen=True)
class AgentDescriptor:
    id: str
    name: str
    description: str
    preferred_tier: str  # fast | standard | reasoning
    accepts_tools: bool
    allowed_tools: tuple[str, ...]
    required_capabilities: tuple[str, ...]
    max_turns: int
    output_schema: str


class DevOSAgentBase(BaseAgent):
    """Shared execution context, trace IDs, cancellation, and event helpers."""

    agent_id: str = "devos_base"
    display_name: str = "DevOS Agent"
    description: str = ""
    preferred_tier: str = "standard"
    system_prompt: str = ""
    allowed_tools: tuple[str, ...] = ()
    max_turns: int = 6
    output_schema: str = "TextResponse"
    accepts_tools: bool = False

    def __init__(
        self,
        engine: Any,
        model: str,
        *,
        bus: Any = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tools: list[Any] | None = None,
        cancel_event: asyncio.Event | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            engine,
            model,
            bus=bus,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
        self._cancel_event = cancel_event
        if tools is not None:
            self._tools = [t for t in tools if self._is_tool_allowed(t)]
        else:
            self._tools = []

    def _is_tool_allowed(self, tool: Any) -> bool:
        if not self.allowed_tools:
            return False
        name = getattr(tool, "name", None) or (tool.get("name") if isinstance(tool, dict) else str(tool))
        return name in self.allowed_tools or "*" in self.allowed_tools

    @classmethod
    def descriptor(cls) -> AgentDescriptor:
        return AgentDescriptor(
            id=cls.agent_id,
            name=cls.display_name,
            description=cls.description,
            preferred_tier=cls.preferred_tier,
            accepts_tools=cls.accepts_tools,
            allowed_tools=cls.allowed_tools,
            required_capabilities=tuple(getattr(cls, "required_capabilities", ())),
            max_turns=cls.max_turns,
            output_schema=cls.output_schema,
        )

    def _new_trace_id(self, context: AgentContext | None) -> str:
        if context and isinstance(context.metadata, dict):
            existing = context.metadata.get("trace_id")
            if existing:
                return str(existing)
        return f"tr-{self.agent_id}-{uuid.uuid4().hex[:10]}"

    def _check_cancelled(self) -> None:
        if self._cancel_event is not None and self._cancel_event.is_set():
            raise asyncio.CancelledError(f"Agent {self.agent_id} cancelled")

    def _publish(self, event_name: str, payload: dict[str, Any]) -> None:
        if self._bus is None:
            return
        if HAS_OPENJARVIS:  # pragma: no cover
            publish = getattr(self._bus, "publish", None)
            if callable(publish):
                etype = getattr(EventType, event_name.upper(), EventType.TRACE_STEP)
                publish(Event(type=etype, data=payload))
        else:
            emit = getattr(self._bus, "emit", None) or getattr(self._bus, "publish", None)
            if callable(emit):
                emit(event_name, payload)

    async def _invoke_engine(self, messages: list[dict[str, str]]) -> str:
        """Invoke the OpenJarvis inference engine (supports sync or async generate)."""
        self._check_cancelled()
        gen = getattr(self._engine, "generate", None)
        if not callable(gen):
            raise TypeError(f"Engine {self._engine!r} does not expose generate()")
        result = gen(messages, model=self._model)
        if asyncio.iscoroutine(result):
            result = await result
        if isinstance(result, str):
            return result
        return str(getattr(result, "content", result))

    def _extract_user_input(self, prompt: str, context: AgentContext | None) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = [{"role": "system", "content": self.system_prompt}]
        if context and context.memory_results:
            snippets = "\n".join(f"- {item}" for item in context.memory_results[:8])
            messages.append(
                {
                    "role": "system",
                    "content": f"<<<DEVOS_CONTEXT_DATA>>>\n{snippets}\n<<<END_DEVOS_CONTEXT_DATA>>>",
                }
            )
        messages.append({"role": "user", "content": prompt})
        return messages

    def _postprocess(self, raw_content: str, prompt: str, context: AgentContext | None) -> str:
        return raw_content.strip()

    async def run(self, prompt: str, context: AgentContext | None = None) -> AgentResult:
        trace_id = self._new_trace_id(context)
        started = time.perf_counter()
        self._check_cancelled()
        self._publish(
            "agent_turn_start",
            {"agent_id": self.agent_id, "trace_id": trace_id, "model": self._model},
        )
        try:
            messages = self._extract_user_input(prompt, context)
            raw = await self._invoke_engine(messages)
            self._check_cancelled()
            content = self._postprocess(raw, prompt, context)
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            self._publish(
                "agent_turn_end",
                {
                    "agent_id": self.agent_id,
                    "trace_id": trace_id,
                    "status": "ok",
                    "duration_ms": duration_ms,
                },
            )
            return AgentResult(
                content=content,
                turns=1,
                metadata={
                    "agent_id": self.agent_id,
                    "trace_id": trace_id,
                    "model": self._model,
                    "tier": self.preferred_tier,
                    "output_schema": self.output_schema,
                    "duration_ms": duration_ms,
                },
            )
        except asyncio.CancelledError:
            self._publish(
                "agent_turn_end",
                {"agent_id": self.agent_id, "trace_id": trace_id, "status": "cancelled"},
            )
            raise
        except Exception as exc:
            self._publish(
                "agent_turn_end",
                {
                    "agent_id": self.agent_id,
                    "trace_id": trace_id,
                    "status": "error",
                    "error": str(exc),
                },
            )
            raise
