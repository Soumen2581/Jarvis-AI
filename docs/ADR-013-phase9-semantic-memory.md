# ADR-013: Phase 9 M3 Semantic Memory + ContextAssembler

## Status

Accepted (Phase 9 M3)

## Context

M1–M2 delivered conversation substrate and hybrid intent routing. Memory retrieval remained keyword-only; `embedding_ref` was unused. Assistant, Voice, execution planning, and agents each assembled context differently.

## Decisions

1. **Sidecar embeddings** — Additive `memory_embeddings` table stores JSON float vectors; `memory_entries.embedding_ref` = `mememb:{uuid}`. No second memory database; pgvector optional later.
2. **EmbeddingProvider** under `app/ai` — OpenAI (real) + Fake (tests) + Disabled; selected via `EMBEDDING_PROVIDER` (`auto`/`openai`/`fake`/`disabled`).
3. **Hybrid retrieval** — Configurable semantic/keyword weights; approved-only by default; exclude archived/rejected/expired/superseded; keyword fallback when embeddings unavailable; never fabricate hits.
4. **ContextAssembler** — Single service for conversation + memory + project intelligence + project snapshot with char limits, dedupe, provenance, secret scrubbing, and untrusted markers. Wired into Assistant, Voice, Orchestrator planning, and agent runtime.
5. **Ports** — DevOS dashboard `3100`, API `8100` (docs `http://localhost:8100/docs`).

## Consequences

- Migration `012_phase9_m3` after `011_phase9_m1`.
- Without `OPENAI_API_KEY`, retrieval degrades to keyword honestly.
- Context never authorizes actions; approvals unchanged.

## Non-decisions

- M4 budget enforcement
- M5 inbox redesign
- Parallel orchestrator / memory product store
- Requiring pgvector for M3
