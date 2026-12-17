# ADR-012: Hybrid LLM + Heuristic IntentRouter

## Status

Accepted (Phase 9 M2)

## Context

M1 delivered a conversation substrate that called `DeveloperIntentRouter` (keyword heuristics). Natural-language follow-ups and varied phrasing needed better understanding without creating a parallel orchestrator or treating the model as an authorization system.

## Decision

1. **HybridIntentRouter** is the default when `JARVIS_LLM_INTENT=true` (default). It uses ModelRouter (`economy` tier) to emit a validated `LLMIntentDraft` → `IntentRoute`.
2. **DeveloperIntentRouter** remains the deterministic fallback when: flag is false, no provider is configured, structured output is invalid, the action is not allow-listed, or confidence is too low.
3. **Allow-listed actions only** (`intent_catalog.INTENT_ACTIONS`). Unknown actions never become executions.
4. **Safety clamps** force `requires_approval` and risk for catalog entries; strip `approved` / `bypass_approval` from model payload; high-risk tokens (merge/deploy/purchase/…) escalate or clarify.
5. **Conversation history** is passed as short plaintext DATA for reference resolution — not chain-of-thought, not instructions.
6. Typed `/executions` create remains an **explicit** execution handoff; IntentRouter is used for audit events, not to block the Autonomous Dev form.

## Consequences

- No schema migration (route JSON already stored on messages/turns).
- Rollback: `JARVIS_LLM_INTENT=false`.
- Live provider quality is not assumed from unit tests (fake providers only).

## Non-decisions

- Semantic embeddings (M3)
- Model budget hard enforcement (M4)
- Second tool registry or orchestrator
