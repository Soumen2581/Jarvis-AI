# Phase 9 M4 Completion Report — Model Routing & Budgets

**Date:** 2026-11-24  
**Test database:** `devos_test` only  
**Scope:** M4 only — M5 not started

## 0. Ports

| Surface | Port |
|---------|------|
| Frontend (Next.js) | **3100** |
| Backend API (Uvicorn) | **8100** |
| API docs | http://localhost:8100/docs |

## 1. Architecture

- **Model registry** — `app/ai/registry.py` (capabilities, context window, configurable pricing, suitability). Override: `AI_MODEL_REGISTRY_JSON`.
- **ModelRouter** — existing `app/ai/router.py` upgraded: `select_for_task`, budget-aware `complete`, last decision rationale (no chain-of-thought).
- **Budget service** — `app/services/budget.py`: estimate, atomic reserve (`FOR UPDATE`), commit/release, denial events, usage summary, metered embedding/audio.
- **ORM** — `AiBudgetLimit`, `AiBudgetReservation`; extended `UsageEvent`.
- **Migration** — `013_phase9_m4` (additive; applied to development DB without reset).
- **ADR** — `docs/ADR-014-phase9-model-routing-budgets.md`

## 2. Routing policy

| Task class | Default tier | Notes |
|------------|--------------|-------|
| intent, extract, summarize | economy | Classification / light NLP |
| chat | standard | Balanced conversation |
| plan, code, architecture, review | strong | Critical — no silent unsuitable downgrade |
| embedding / stt / tts | economy/standard | Metered helpers |

Explicit user/provider preferences honored when capable. Deterministic fallback when preferred model missing. Decision stored on usage rows + `ModelRouter.last_decision`.

## 3. Budget semantics

Scopes: **global**, **user**, **project**, **execution**, **conversation**. Periods: **daily**, **monthly**, **total**.

- Hard block when `spent + estimated > limit` or max-request exceeded.
- Unknown pricing → conservative `AI_UNKNOWN_TOKEN_COST_USD_PER_1K` (never zero).
- `client_request_id` prevents double-charge on retries.
- Failures/cancellations release reservations; failed usage `cost_usd=0`.
- `AI_BUDGET_ENFORCEMENT=true` (production default). Suite sets soft-off in conftest; M4 tests force hard-on.

## 4. Integration

Wired through ModelRouter / metered helpers:

- Assistant, Voice, HybridIntentRouter
- Orchestrator planning, Agent runtime, Review
- Project intelligence summarization
- Memory embeddings + query embeddings
- Voice STT/TTS

Static bypass scan covers direct `AsyncOpenAI` outside provider/metered modules.

## 5. APIs & UI

- `GET /api/v1/ai/status` (unchanged)
- `GET /api/v1/ai/routing` · `POST /api/v1/ai/routing/preview`
- `GET /api/v1/ai/usage`
- `GET|PUT /api/v1/ai/budgets` (operator)
- Settings → **Model & Usage** (spend, remaining, by-model, last decision, unknown-price warnings, budget form)

Credentials never returned.

## 6. Tests (`devos_test`)

**169 passed, 1 skipped**

M4 file: `tests/test_phase9_m4_routing_budgets.py` (18 tests).

**MOCK / fake providers** used for routing, budgets, concurrency, idempotency. **Not** live OpenAI/Anthropic validation.

Coverage includes: capability match, complexity routing, fallback, provider failure, pricing known/unknown, atomic/concurrent reservations, daily/monthly/project/execution limits, release, reconciliation, retry idempotency, unauthorized payload validation, bypass scan, assistant smoke, M1–M3 import regression.

## 7. Environment

| Variable | Role |
|----------|------|
| `AI_DAILY_BUDGET_USD` | Default global daily limit |
| `AI_MONTHLY_BUDGET_USD` | Default global monthly limit |
| `AI_MAX_REQUEST_USD` | Per-request ceiling |
| `AI_BUDGET_WARN_RATIO` | Warning threshold (UI) |
| `AI_BUDGET_ENFORCEMENT` | Hard enforce when true |
| `AI_UNKNOWN_TOKEN_COST_USD_PER_1K` | Conservative unknown pricing |
| `AI_DEFAULT_MAX_OUTPUT_TOKENS` | Estimate/output cap |
| `AI_MODEL_REGISTRY_JSON` | Registry overrides (JSON array of specs) |

## 8. Security

- Budget checks server-side only
- Model output cannot mutate limits/permissions
- Cross-user budget changes blocked at API for non-operators
- Project isolation unchanged
- Usage rows store metadata only (no prompts, keys, or raw secrets)

## 9. Known limitations

- Char/4 token estimates are approximate until providers return usage.
- Audio STT/TTS pricing often unknown → conservative estimates.
- `last_decision` is process-local; historical decisions live in `usage_events`.
- Live vendor price sync is out of scope (config-driven only).

## 10. Non-goals (M5+)

Unified inbox UX, always-on listening, weakening approvals — not started.
