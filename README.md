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

### 1. Environment

```bash
cp .env.example .env
# Required for planning/agents:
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

### 3. API

```bash
cd apps/api && source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

### 4. Worker (required for agent execution)

```bash
cd apps/api && source .venv/bin/activate
python -m app.workers.runner
# or: make worker
```

### 5. Frontend

```bash
cd apps/web
npm install
npm run dev -- --hostname 127.0.0.1 --port 3000
```

- Dashboard: http://127.0.0.1:3000  
- Live Execution: http://127.0.0.1:3000/execution  
- API docs: http://127.0.0.1:8000/docs  

### 6. Full Compose

```bash
docker compose up --build
```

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

See [.env.example](.env.example). Phase 2 additions:

- `WORKER_CONCURRENCY`, `WORKER_JOB_TIMEOUT_SECONDS`, `WORKER_MAX_ATTEMPTS`
- `FILE_LEASE_TTL_SECONDS`
- `REDIS_QUEUE_KEY`

**Never commit real secrets.**

## Next phases

3. Deeper project intelligence / retrieval memory  
4. Sandboxed worktree + shell execution behind leases  
5. Quality engine + bounded repair  
6. GitHub integration  
7. Model router budgets + richer Cursor packaging  
