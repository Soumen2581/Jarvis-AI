# Phase 9 M4 — short implementation plan

## Goal
Upgrade **existing** `ModelRouter` with a configurable model registry, task-class routing, and **DB-backed** budget enforcement. No second router.

## Design
1. **Model registry** (`app/ai/registry.py`) — catalog of models with capabilities, context window, configurable input/output USD pricing (unknown ≠ 0), latency tier, suitability. Env/JSON overrides; never invent live prices as truth.
2. **Routing** — `select_for_task(task_class, …)` maps intent/summarize/chat/plan/code/architecture → economy|standard|strong + capability filters; record rationale; deterministic fallback without silent unsuitable downgrade for plan/code.
3. **Budget tables** (migration `013_phase9_m4`) — `ai_budget_limits`, `ai_budget_reservations`; extend `usage_events` with task_class, estimated/actual cost, reservation_id, scopes, status, client_request_id.
4. **Enforcement** — estimate → `SELECT FOR UPDATE` spend check → insert reservation → call provider → reconcile actual → commit/release. Hard block when over limit. Unknown pricing uses conservative max_request estimate. Idempotent via `client_request_id`.
5. **Wire** — Assistant, Voice, Intent, Intelligence, Orchestrator, AgentRuntime, Review call `ModelRouter.complete(..., db=, scopes=)`. Embeddings go through shared budget helper. Audit for bypasses.
6. **API/UI** — `/api/v1/ai/routing`, `/api/v1/ai/usage`, budget config endpoints; Settings “Model & Usage” panel from persisted data.
7. **Tests** — fake providers + fixed registry prices on `devos_test`.

## Non-goals
M5 inbox redesign; Redis-only accounting; fabricated market prices.
