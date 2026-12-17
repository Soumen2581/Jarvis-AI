# ADR-014 — Phase 9 M4: Intelligent Model Routing & Budget Enforcement

## Status

Accepted (2026-11-24)

## Context

DevOS already had a single `ModelRouter` boundary for LLM calls, but selection was tier-only and usage accounting was best-effort `UsageEvent` inserts without hard limits. Concurrent requests could overspend. Pricing was implicit. Phase 9 M4 requires configurable model registry, task-class routing, and **database-backed** budget reservations.

## Decision

1. **One router** — Extend `app/ai/router.py` `ModelRouter`. Do not add a parallel routing engine.
2. **Registry** — `app/ai/registry.py` catalogs provider/model, capabilities, context window, configurable USD/1K pricing, latency/performance tiers, suitability. Override via `AI_MODEL_REGISTRY_JSON`. Prices are **config estimates**, never treated as live market truth. Unknown prices use `AI_UNKNOWN_TOKEN_COST_USD_PER_1K` (never $0).
3. **Task classes** — `intent|extract|summarize|chat|plan|code|architecture|review|embedding|stt|tts` map to default tiers. Critical tasks (`plan`, `code`, `architecture`, `review`) refuse silent unsuitable downgrades.
4. **Budgets** — Tables `ai_budget_limits`, `ai_budget_reservations`; extended `usage_events`. Flow: estimate → `SELECT FOR UPDATE` limits → reserve → provider call → reconcile actual → commit/release. Idempotent via `client_request_id`. Soft mode (`AI_BUDGET_ENFORCEMENT=false`) still records usage when `db` is passed (test suite default).
5. **Metered non-chat** — Embeddings / STT / TTS use `metered_embedding` / `metered_audio` so they cannot bypass accounting.
6. **APIs/UI** — `/api/v1/ai/routing`, `/usage`, `/budgets`; Settings “Model & Usage” panel. Credentials never exposed.

## Consequences

- All `ModelRouter.complete(..., db=, task_class=, scopes=)` call sites participate in enforcement when enabled.
- Operators configure limits server-side; model output cannot change budgets.
- Migrations are additive (`013_phase9_m4`).

## Alternatives rejected

- Redis-only counters for financial accounting.
- Parallel “BudgetRouter” beside ModelRouter.
- Fabricating live vendor price tables as source of truth.
