# ADR-010: Phase 8 Proactive Intelligence and Background Autonomy

## Status

Accepted

## Context

Phases 1–7 provide orchestration, memory, integrations, voice, approvals, and workers. Roadmap listed proactive later; product Phase 8 delivers monitoring, persistent scheduling, recommendations, and notifications **without** a parallel agent engine. JARVIS Core NLP remains deferred.

## Decisions

1. **ProactiveEngine** implements `ProactiveIntelligenceEngine` and reuses IntentRouter/memory/queue/approvals/events.
2. **Persistent scheduler** in Postgres (`proactive_schedules` / `proactive_schedule_runs`) with timezone-aware next-run, pause/resume/cancel, `FOR UPDATE SKIP LOCKED` claiming, and worker job types `proactive_tick` / `proactive_schedule_run`.
3. **Event monitoring** with dedupe keys + checkpoints; internal sources first; optional GitHub Actions poll when credentials exist; external payloads marked untrusted.
4. **Decision layer** produces provenance-backed recommendations; LLMs never authorize; duplicate fingerprints suppressed.
5. **Autonomy levels 0–3** (default **1**); LEVEL 4 not implemented; LEVEL 3 limited to explicit allow-list (never merge/deploy/shell/purchases).
6. **Notifications** in-app with dedupe; email/push/voice channel flags reserved but inactive.
7. **Proactive Center** dashboard at `/proactive` with live API data only.

## Consequences

- Migration `010_phase8`.
- Docs: `PROACTIVE.md`, roadmap Phase 8 = proactive; Phase 9 = JARVIS Core NLP (not started).
