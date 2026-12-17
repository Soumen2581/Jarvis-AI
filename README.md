# DevOS — AI Developer Operating System

Production-oriented control plane for an autonomous AI engineering team.

**Phase 1:** projects, tasks, memory, AI abstraction, dashboard.  
**Phase 2:** AI orchestration, validated DAGs, Redis+Postgres workers, agent runtime, file leases, SSE live execution UI.

Cursor remains the primary interactive IDE. DevOS complements it; it does not claim direct Cursor process control.

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and:

- [JARVIS long-term roadmap](docs/JARVIS_ROADMAP.md)
- [ADR-001 Phase 1 foundations](docs/ADR-001-phase1-foundations.md)
- [ADR-002 Phase 2 orchestration](docs/ADR-002-phase2-orchestration.md)
- [ADR-003 JARVIS extensibility](docs/ADR-003-jarvis-extensibility.md)
- [ADR-004 Phase 3 Project Intelligence](docs/ADR-004-phase3-intelligence.md)
- [ADR-005 Phase 4 Autonomous Developer](docs/ADR-005-phase4-autonomous.md)
- [ADR-006 Phase 4.5 Security Hardening](docs/ADR-006-phase45-security-hardening.md)
- [ADR-007 Phase 5 Persistent Memory](docs/ADR-007-phase5-persistent-memory.md)
- [ADR-008 Phase 6 Integrations](docs/ADR-008-phase6-integrations.md)
- [ADR-009 Phase 7 Voice](docs/ADR-009-phase7-voice.md)
- [ADR-010 Phase 8 Proactive](docs/ADR-010-phase8-proactive.md)
- [ADR-011 Phase 9 Unified Intelligence](docs/ADR-011-phase9-unified-intelligence.md)
- [ADR-014 Model routing & budgets](docs/ADR-014-phase9-model-routing-budgets.md)
- [Phase 9 architecture audit](docs/PHASE9_ARCHITECTURE_AUDIT.md)
- [Phase 9 implementation plan](docs/PHASE9_IMPLEMENTATION_PLAN.md)
- [Phase 9 M4 completion](docs/PHASE9_M4_COMPLETION_REPORT.md)
- [Integrations setup](docs/INTEGRATIONS.md)
- [Voice setup](docs/VOICE.md)
- [Proactive setup](docs/PROACTIVE.md)
- [Phase 4 validation report](docs/PHASE4_VALIDATION_REPORT.md)
- [Phase 4.5 completion report](docs/PHASE45_COMPLETION_REPORT.md)
- [Phase 5 completion report](docs/PHASE5_COMPLETION_REPORT.md)
- [Phase 6 completion report](docs/PHASE6_COMPLETION_REPORT.md)
- [Phase 7 completion report](docs/PHASE7_COMPLETION_REPORT.md)
- [Phase 8 completion report](docs/PHASE8_COMPLETION_REPORT.md)

## Stack

| Area | Choice | Notes |
|------|--------|-------|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind 4 | shadcn-style UI primitives |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2 async | Python 3.12+ (Docker pins 3.12) |
| Data | PostgreSQL 16 | Source of truth for execution state |
| Queue | Redis 7 + `worker_jobs` table | Redis notifies; Postgres is authoritative |
| AI | Provider protocol + OpenAI / Anthropic | Planning/agents require a key |
| Infra | Docker Compose | api, web, worker, postgres, redis |

## Quick start

### Ports (Phase 9 M3+)

| Service | URL |
|---------|-----|
| Dashboard | http://localhost:3100 |
| API | http://localhost:8100 |
| API docs | http://localhost:8100/docs |

### 1. Environment

```bash
cp .env.example .env
# Required for planning/agents / live embeddings:
# OPENAI_API_KEY=sk-...
```

### 2. Infrastructure + migrate

```bash
docker compose up -d postgres redis
cd apps/api
uv venv .venv && source .venv/bin/activate
uv pip install -e ".[dev]"
alembic upgrade head
```

### 3. API + frontend (preferred)

```bash
# From repo root — loads .env and clears stale API_PORT/CORS overrides
make api    # http://localhost:8100  (docs: /docs)
make web    # http://localhost:3100
```

If you start processes manually, **unset stale shell exports** first. Environment variables beat `.env`, so leftover `API_PORT=8000` / `API_CORS_ORIGINS=http://localhost:3000` / `NEXT_PUBLIC_API_URL=http://localhost:8000` will break CORS and the UI:

```bash
unset API_CORS_ORIGINS API_PORT NEXT_PUBLIC_API_URL
set -a && source .env && set +a
cd apps/api && source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --reload --port 8100
# other terminal:
cd apps/web && npm run dev -- --hostname 0.0.0.0 --port 3100
```

### 4. Worker (required for agent execution)

```bash
cd apps/api && source .venv/bin/activate
python -m app.workers.runner
# or: make worker
```

### 5. URLs

- Dashboard: http://127.0.0.1:3100  
- Live Execution: http://127.0.0.1:3100/execution  
- Assistant: http://127.0.0.1:3100/assistant  
- API docs: http://127.0.0.1:8100/docs  

### 6. Full Compose

```bash
docker compose up --build
```

Compose maps UI **3100** and API **8100**; do not use `docker compose down -v` (that deletes DB volumes).
## Phase 2 workflow

1. Register a project.
2. Open **Live Execution**, enter a natural-language request, choose mode.
3. Orchestrator calls the configured LLM and returns a structured plan.
4. Review the plan → **Approve & run** (required).
5. DAG is persisted; ready tasks are queued.
6. Worker runs specialist agents (analysis / proposals — **no repository file writes** in Phase 2).
7. Watch DAG + agent cards + SSE event stream update from real DB records.
8. History survives API/worker restarts.

Without an API key, project/task management still works; planning returns HTTP 503 with a clear message.

## Tests

```bash
cd apps/api && source .venv/bin/activate
docker compose -f ../../docker-compose.yml exec -T postgres \
  psql -U devos -d postgres -c "CREATE DATABASE devos_test;" 2>/dev/null || true
make test
```

## Environment variables

See [.env.example](.env.example). Notable settings:

- Worker: `WORKER_CONCURRENCY`, `WORKER_JOB_TIMEOUT_SECONDS`, `FILE_LEASE_TTL_SECONDS`
- Auth (Phase 4.5): `DEVOS_AUTH_REQUIRED`, `DEVOS_API_TOKEN` / `DEVOS_API_TOKENS`
- Sandbox: `SANDBOX_BACKEND=local_process|docker`, `SANDBOX_ENABLE_NETWORK`, memory/CPU/pids/output limits

**Authentication:** CORS is not auth. When `DEVOS_AUTH_REQUIRED=true`, send `Authorization: Bearer <token>` (SSE may use `?access_token=`).

**Sandbox isolation:**

| Backend | What it enforces | What it does not |
|---------|------------------|------------------|
| `local_process` | Worktree cwd jail, argv allow-list, rlimits, process-group kill | Container/network namespaces |
| `docker` | Network-off container, worktree-only mount, non-root, cap-drop, cgroup limits | VM/Firecracker isolation |

**Never commit real secrets.**

## Memory (Phase 5)

- **Memory Center** UI: `/memory` — filter, search, approve/reject/archive/delete, provenance.
- Lifecycle: candidate → approved/rejected; archive/restore; supersede (history kept).
- Global writes still require `approve_global=true`.
- Agents receive only relevant approved memories, wrapped as data (not instructions).
- Project Intelligence remains the codebase index; memory stores preferences/decisions/history.

## Integrations (Phase 6)

- **Integration Center** UI: `/integrations` — live connection status, capabilities, activity, disconnect.
- GitHub: encrypted token vault; reads once connected; writes require explicit approval (no auto push/merge).
- Controlled browser: http(s) fetch/extract with untrusted-content wrapping (not desktop control).
- Computer adapter: disabled by default; no unrestricted host GUI.
- See [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

## Voice (Phase 7)

- **Voice** UI: `/voice` — push-to-talk, transcription preview/edit, conversation transcript, interrupt/stop.
- STT/TTS via configurable providers (`openai` / `fake` / `disabled`); uses existing credentials.
- Routes into IntentRouter, memory, and orchestration with the **same** approval rules as typed input.
- No always-on listening; spoken text is never authorization.
- See [docs/VOICE.md](docs/VOICE.md).

## Proactive (Phase 8)

- **Proactive Center** UI: `/proactive` — schedules, events, recommendations, notifications, autonomy.
- Default autonomy **LEVEL 1** (recommend only). LEVEL 4 not implemented.
- Persistent Postgres scheduler + event checkpoints; worker jobs on existing queue.
- See [docs/PROACTIVE.md](docs/PROACTIVE.md).

## Phase 9 M4 — Model routing & budgets

- Configurable model registry + task-class routing via existing `ModelRouter` (ADR-014).
- DB-backed budget limits/reservations; usage on Settings → Model & Usage.
- See [PHASE9_M4_COMPLETION_REPORT.md](docs/PHASE9_M4_COMPLETION_REPORT.md).

## DevOS JARVIS Integration (OpenJarvis + Ollama + isair/jarvis + ReactBits)

DevOS acts as the single application control plane over **OpenJarvis** (`:8000`, agents/MCP/traces), a single shared **Ollama** daemon (`:11434`), and an optional isolated **isair/jarvis** desktop voice process (personal/non-commercial use only).

- Architecture & decisions: [docs/architecture/JARVIS_ARCHITECTURE.md](docs/architecture/JARVIS_ARCHITECTURE.md), [JARVIS_INTEGRATION_PLAN.md](docs/architecture/JARVIS_INTEGRATION_PLAN.md), [JARVIS_DECISIONS.md](docs/architecture/JARVIS_DECISIONS.md)
- Implementation report & setup: [docs/JARVIS_IMPLEMENTATION_REPORT.md](docs/JARVIS_IMPLEMENTATION_REPORT.md)
- Isolated CLI wrappers (no `jarvis` binary collision): `scripts/devos`, `scripts/openjarvis`, `scripts/voicejarvis`
- All new runtime flags (`OPENJARVIS_ENABLED`, `VOICE_DAEMON_ENABLED`, `WAKE_WORD_ENABLED`, `DESKTOP_ACTIONS_ENABLED`, `AUTONOMOUS_EXECUTION_ENABLED`) default to `false`.

## Next phases

5.x Quality engine + bounded repair  
9 M5 Unified inbox UX (see Phase 9 plan)  




