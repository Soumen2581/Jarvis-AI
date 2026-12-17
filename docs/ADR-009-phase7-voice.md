# ADR-009: Phase 7 Voice Interface and Conversational Interaction

## Status

Accepted

## Context

Phases 1–6 provide IntentRouter, memory, ModelRouter, tool registry, approvals, orchestration, and integrations. Roadmap listed voice later; product Phase 7 delivers voice as an **additional channel**, not a parallel assistant. Model-budget intelligence remains deferred (roadmap Phase 7.x / former Phase 7).

## Decisions

1. **Channel, not engine** — VoiceConversationService routes through IntentRouter / memory / orchestrator / integrations. No duplicate planner.
2. **Modular STT/TTS** — `STTProvider` / `TTSProvider` adapters (`openai`, `fake`, `disabled`) selected via settings; core never hardcodes a vendor.
3. **Push-to-talk only** — no always-on or background mic monitoring; browser MediaRecorder with explicit recording state.
4. **Approvals unchanged** — spoken text cannot approve writes or start tool execution; confirm flags + Autonomous Dev / Integration Center remain required.
5. **Privacy** — do not retain raw audio by default; store transcript text; TTS returned ephemerally; voice identity ≠ auth.
6. **Honest failure** — TTS failures set `unavailable_reason` and never claim audio completed.
7. **UI** — dashboard `/voice` with real API/audio controls (no decorative no-ops).

## Consequences

- Migration `009_phase7` (`voice_sessions`, `voice_turns`).
- APIs under `/api/v1/voice/*`.
- Docs: `VOICE.md`, roadmap Phase 7 = voice; model budgets deferred.
- Phase 8 (JARVIS Core NLP) not started.
