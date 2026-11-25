# ADR-001: Phase 1 foundations

## Status

Accepted

## Context

DevOS needs a durable control plane before autonomous agents execute code.

## Decisions

1. **Monorepo** with `apps/api` + `apps/web` for coordinated local development.
2. **PostgreSQL is source of truth**; Redis is included early for readiness and future workers.
3. **No fake agent activity** in the dashboard — empty/active states reflect persisted tasks only.
4. **AI providers are optional** — missing keys surface clear messages; CRUD still works.
5. **Autonomy levels are project settings** now; enforcement belongs to the future execution engine.
6. **Docker Compose pins Python 3.12** even if the host uses newer Python, for dependency stability.
7. **Tests must use `devos_test`** and refuse the development database URL.

## Consequences

Phase 2 can add orchestrator workers without redesigning persistence or the dashboard shell.
