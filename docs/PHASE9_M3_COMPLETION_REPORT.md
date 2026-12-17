# Phase 9 M3 Completion Report — Semantic Memory & ContextAssembler

**Date:** 2026-11-24  
**Test database:** `devos_test` only  
**Scope:** M3 only — M4/M5 not started

## 0. Ports

| Surface | Port |
|---------|------|
| Frontend (Next.js) | **3100** |
| Backend API (Uvicorn) | **8100** |
| API docs | http://localhost:8100/docs |

Updated: `.env` / `.env.example`, `NEXT_PUBLIC_API_URL`, CORS, Docker Compose, Dockerfiles, Makefile, `package.json` scripts, README, `api.ts`, health copy. Repo search shows **no stale DevOS refs** to `localhost:3000` / `localhost:8000` as app ports.

## 1. Architecture

- `EmbeddingProvider` (`app/ai/embeddings.py`) — OpenAI + Fake + Disabled
- `memory_embeddings` sidecar + `embedding_ref` (`mememb:{id}`)
- Hybrid search in `search_memory` / `retrieve_for_context`
- `ContextAssembler` shared by Assistant, Voice, Orchestrator, agent runtime
- ADR-013

Migration: **`012_phase9_m3`** (additive; applied to development DB without reset).

## 2. Retrieval behavior

- Default: approved memories only; exclude archived/rejected/expired/superseded
- Hybrid score = weighted semantic cosine + keyword overlap (+ tiny recency nudge)
- Weights: `EMBEDDING_HYBRID_SEMANTIC_WEIGHT` / `EMBEDDING_HYBRID_KEYWORD_WEIGHT`
- Modes: `hybrid` | `keyword_fallback` | `keyword` | `failed`
- Global writes still require `approve_global=true`
- Project isolation preserved

## 3. ContextAssembler

Assembles project snapshot, conversation excerpt, hybrid memory (wrapped as DATA), optional PI snippets; scrub secrets; enforce `CONTEXT_ASSEMBLER_MAX_CHARS`; track provenance per source. Never authorizes actions.

## 4. UI

- Memory Center: retrieval mode, keyword/semantic score components, embedding_ref hint
- Assistant: context sources list + retrieval mode / keyword fallback

## 5. Tests (`devos_test`)

**151 passed, 1 skipped**

M3 suite uses **fake** embeddings (`EMBEDDING_PROVIDER=fake`). Live OpenAI embeddings **not** claimed.

## 6. Security

- Keys never logged
- Secret patterns scrubbed in assembler
- Memory injection markers for prompt-injection resistance
- Cross-project leakage tests retained
- Approvals / IntentRouter (M2) unchanged

## 7. Known limitations

- Vectors stored as JSONB (not pgvector ANN index) — fine for current scale
- PI still lexical (chunk embeddings deferred)
- No M4 budget hard enforcement
- Live embedding quality not measured in CI

## 8. Live vs mocked

| Capability | Status |
|------------|--------|
| Fake embedding + hybrid rank | Automated / mocked |
| Keyword fallback | Automated |
| OpenAI embeddings | **Not live-validated** |
| Port remap config | Verified in files; start locally on 3100/8100 |

## 9. Recommendation for M4

Model routing intelligence + **budget enforcement** next — do not start until M3 is accepted.
