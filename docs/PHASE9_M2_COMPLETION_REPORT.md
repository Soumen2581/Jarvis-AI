# Phase 9 M2 Completion Report — Intelligent Intent Routing

**Date:** 2026-11-24  
**Test database:** `devos_test` only  
**Scope:** M2 only — M3 semantic memory not started

## 1. Architecture changes

- Extended `IntentRoute` / `IntentRequest` (additive fields: entities, clarification, risk, routing_source, required_tools, conversation_history).
- Added `HybridIntentRouter` + `LLMIntentDraft` validation + `intent_catalog` allow-list.
- `get_intent_router()` returns Hybrid when `JARVIS_LLM_INTENT=true`, else heuristic only.
- Assistant and Voice pass conversation history into routing; publish `intent.routed` system events.
- Assistant dispatch handles `conversation.clarify`, `conversation.reply`, `system.help`, `execution.status` without creating accidental execution sessions.
- Typed `/executions` create audits via IntentRouter but remains an explicit plan handoff.
- ADR: `docs/ADR-012-hybrid-intent-router.md`

No Alembic migration (JSONB `intent_route` already existed). Development DB not reset.

## 2. Routing behavior

1. If LLM disabled / unconfigured → heuristic.  
2. Else classify with ModelRouter `economy` tier → validate JSON schema.  
3. Disallowed / invalid / provider error → heuristic_fallback.  
4. Catalog clamps approval + risk; strip authorization flags from payload.  
5. High-risk phrasing → override / clarification.  
6. Ambiguous follow-ups without history → `conversation.clarify`.  
7. Follow-ups with history → resolve to prior capability when possible.

## 3. Supported intents (allow-list)

| Action | Domain / service |
|--------|------------------|
| conversation.reply / clarify | assistant |
| execution.plan / status | orchestrator |
| memory.upsert / retrieve | memory |
| intelligence.index / search | intelligence |
| integrations.github.read / write | integrations |
| integrations.browser.open | integrations |
| proactive.plan / status | proactive |
| system.help | assistant |

## 4. Fallback behavior

- `JARVIS_LLM_INTENT=false` → `DeveloperIntentRouter` only  
- No AI keys → heuristic  
- Invalid JSON / timeout / disallowed action → `heuristic_fallback`  
- Never fabricates successful tool execution from a routing failure  

## 5. APIs

Unchanged paths. Enriched `intent_route` on assistant/voice message payloads and `/api/v1/jarvis/intent`.

Setting: `JARVIS_LLM_INTENT` (see `.env.example`).

## 6. UI changes

`/assistant` shows interpreted action, routing source, concise rationale/confidence, and clarification prompts. No chain-of-thought.

## 7. Tests

- `tests/test_phase9_m2_intent.py` — LLM classify, fallback, invalid JSON, disallowed action, approval clamp, ambiguity, multi-turn, flag, high-risk, assistant/memory/proactive/execution paths  
- Full suite on `devos_test`: **141 passed, 1 skipped**

## 8. Security validation

- Model cannot set `requires_approval=False` on catalog-required actions  
- Payload authz keys stripped  
- Chat still never starts tools without existing approval flows  
- Project ownership / operator checks unchanged  
- Forbidden auto actions (merge/deploy/purchase/…) escalated  

## 9. Known limitations

- Heuristic + short-history LLM only — no semantic memory (M3)  
- No hard budget enforcement (M4)  
- Reference resolution is history-string based, not entity linking  
- Token-level streaming of classifier thoughts not exposed (by design)  

## 10. Live-provider validation status

| Capability | Live validated? | Notes |
|------------|-----------------|-------|
| Structured intent via fake provider | Yes (automated) | |
| Heuristic fallback | Yes | |
| OpenAI/Anthropic live classify | **No** | Not claimed |
| Production misroute rate | **No** | Needs live eval later |

## 11. Recommendation for M3 (do not start yet)

Implement **ContextAssembler + semantic memory** next: embeddings bound to existing `embedding_ref`, hybrid retrieve in `retrieve_for_context`, inject PI snippets as a separate untrusted block. M2 already passes history/memory text into routing; M3 improves retrieval quality without changing the IntentRouter contract.
