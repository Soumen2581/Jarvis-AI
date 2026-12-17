# ADR-011: Phase 9 Unified JARVIS Intelligence

## Status

Accepted — **M1–M3 implemented** (conversation substrate, HybridIntentRouter, semantic memory/ContextAssembler). M4+ (model budgets) not started. See ADR-012/013.

## Context

Phases 1–8 delivered orchestration, Project Intelligence, persistent memory, integrations, voice, and proactive scheduling as **separate capability centers**. Intent routing is heuristic; typed Autonomous Dev bypasses IntentRouter; there is no shared conversation timeline; semantic retrieval (`embedding_ref`) is unused; model budgets are advisory.

The product goal for Phase 9 is a **unified assistant** that coordinates existing engines — not a second orchestrator, memory database, or tool registry.

See [PHASE9_ARCHITECTURE_AUDIT.md](PHASE9_ARCHITECTURE_AUDIT.md) and [PHASE9_IMPLEMENTATION_PLAN.md](PHASE9_IMPLEMENTATION_PLAN.md).

## Decisions

1. **JARVIS Core as coordinator** — A thin `jarvis_core` (name TBD) service owns context assembly, intent routing, and dispatch. The **Orchestrator remains the only DAG/execution engine**.

2. **Hybrid IntentRouter** — LLM-assisted classification returning structured `IntentRoute`, with existing `DeveloperIntentRouter` as fallback when models are unavailable or confidence is low. Routers never execute tools or approve actions.

3. **Unified conversations** — Additive `conversations` / `conversation_messages` tables link text, voice turns, executions, recommendations, and notifications into one timeline. Voice tables are retained and dual-written.

4. **Semantic memory without duplication** — Activate embeddings via existing `embedding_ref` (and optional sidecar table keyed to `memory_entries` / chunks). Hybrid keyword + vector retrieval; do not create a parallel memory product store.

5. **Single front door UX** — Introduce `/assistant` (or equivalent) consolidating chat, inbox (approvals/recommendations/notifications), while specialist Centers remain.

6. **ModelRouter enrichment** — Route by task class, cost, latency, and complexity; **enforce** daily/request budgets. Fail closed to heuristic/text-only when over budget or providers down — never fabricate tool success.

7. **Computer/browser** — Continue using IntegrationService boundaries. Browser consequential actions and desktop remain approval-gated / disabled without a privileged backend. Chat cannot grant unrestricted host access.

8. **Approvals unchanged in spirit** — Model plans and spoken/typed text are never authorization. Proactive autonomy levels 0–3 remain; LEVEL 4 stays unimplemented.

9. **Validation honesty** — Live GitHub, voice providers, DockerSandbox, and scheduler recovery must be tested explicitly before claiming operational readiness.

10. **Implementation order** — Conversation substrate first (M1), then LLM intent (M2), then semantic memory (M3), per the implementation plan.

## Consequences

- Migration `011_phase9_m1` (additive) after `010_phase8` — conversations + messages.  
- Roadmap Phase 9 = Unified JARVIS Intelligence; M1 ships conversation spine; M2+ remain planned.  
- Feature flags for LLM intent (M2) enable rollback without schema drops.  
- Increased dependency on AI provider keys for full NLP/embeddings; core control plane remains usable without them (heuristic IntentRouter + honest degradation).

## Non-decisions (explicitly out of scope)

- Parallel orchestrator or agent runtime  
- Unrestricted shell/desktop  
- Automatic merge, deploy, purchase, or external messaging  
- LEVEL 4 autonomy  
- Replacing Postgres memory with an external-only vector DB as system of record  
- Resetting the development database  
