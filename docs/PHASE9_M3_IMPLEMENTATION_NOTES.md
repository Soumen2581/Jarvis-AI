# Phase 9 M3 — short implementation plan

**Ports first:** Frontend `3100`, API `8100`, docs `http://localhost:8100/docs`.

## Approach (no parallel engines)

1. **EmbeddingProvider** behind `app/ai` — OpenAI embeddings + Fake; `embedding_ref` on `memory_entries` points at sidecar `memory_embeddings` rows (`mememb:{uuid}`).
2. **Hybrid retrieve** — extend `search_memory` / `retrieve_for_context`: keyword + cosine(semantic); configurable weights; approved-only; fallback to keyword if embeddings unavailable.
3. **ContextAssembler** — one service assembling conversation + memory + PI snippets + project snapshot with limits, dedupe, provenance, untrusted markers; used by Assistant, Voice, Orchestrator (planning), agent runtime.
4. **Wire** existing call sites; preserve M1/M2 APIs and intent routing.
5. **UI** — Memory search shows mode/scores; Assistant shows context sources.
6. **Tests** — fake embedding provider; full suite on `devos_test`.

## Non-goals
M4 budgets, M5 redesign, pgvector requirement, second memory DB.
