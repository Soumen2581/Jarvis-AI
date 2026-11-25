# ADR-002: Phase 2 orchestration stack

## Status

Accepted

## Context

Phase 1 provided projects/tasks/memory and an LLM abstraction. Phase 2 needs real planning, DAG scheduling, workers, leases, and live events without claiming file mutation capabilities.

## Decisions

1. **Postgres remains authoritative** for sessions, tasks, dependencies, jobs, leases, and events.
2. **Redis is a dispatch bus** (`LPUSH`/`RPOP` of job IDs) plus cancel/heartbeat keys — not the sole job store.
3. **Custom durable queue** instead of Celery/ARQ to avoid dual sources of truth and keep the stack lean (already depended on `redis`).
4. **Structured Pydantic plans** are mandatory; invalid/cyclic graphs are rejected before persistence.
5. **Approval gate** before DAG materialization and job enqueue.
6. **SSE** for live updates with sequence-based resume (`?after=`).
7. **Agents analyze/propose only** in Phase 2 — file leases coordinate intent, repository writes stay disabled.
8. **Worker reclaim** restores interrupted claimed/running jobs after timeout.

## Consequences

Phase 3/4 can attach a sandboxed execution interface behind existing leases without redesigning the DAG or event model.
