# DevOS Architecture

AI Developer Operating System with a long-term trajectory toward a **JARVIS-like personal AI operating system**.

Current product focus remains developer automation (Phases 1–2). JARVIS modules are planned behind explicit interfaces and safety gates — see [JARVIS_ROADMAP.md](JARVIS_ROADMAP.md).

## 1. Technical architecture

DevOS is a **monorepo** with two runtime apps and shared infrastructure:

| Layer | Technology | Role |
|-------|------------|------|
| Dashboard | Next.js 16 + React 19 + TypeScript + Tailwind + shadcn/ui | Engineering control plane |
| API | FastAPI + Pydantic v2 + SQLAlchemy 2 (async) | Orchestration & persistence boundary |
| Data | PostgreSQL 16 | Source of truth for projects, tasks, memory, usage |
| Cache / bus | Redis 7 | Health, future workers, emergency-stop flags |
| Infra | Docker Compose | Local multi-service development |

**Phase 1 scope:** register projects, create/track tasks, health checks, LLM provider abstraction (optional keys), real dashboard data. No fake agent simulation.

**Phase 2 scope:** AI orchestrator, validated execution plans, persisted DAGs, Redis+Postgres worker queue, agent runtime (analysis/proposals), file leases, SSE live events, execution dashboard.

**JARVIS extensibility (2.5):** intent boundary, tool registry, memory scopes, system event bus, approval catalog, disabled voice/computer/proactive interfaces.

**Phase 3:** Project Intelligence — repository indexing, lexical retrieval, untrusted-context assembly, IntentRouter + tool-registry integration. Semantic embeddings reserved via `embedding_ref`.

**Phase 4:** Autonomous Developer Engine — Git worktrees, allow-listed sandbox, real file ops under leases, changesets, independent review, rollback. Unrestricted shell remains disabled.

**Phase 4.5:** API token authn/authz, Docker-backed sandbox adapter (network off by default), resource limits, process-tree cancellation. See ADR-006. `LocalProcessSandbox` remains available and does **not** claim container isolation.

**Phase 5:** Persistent personal/project memory — lifecycle (candidate/approved/archived/superseded), categories, provenance, keyword retrieval, safe agent injection, Memory Center UI. Complements Project Intelligence; does not replace it. See ADR-007.

**Phase 6:** Connected tools — `IntegrationAdapter` + `IntegrationService`, encrypted credential vault, GitHub (read + approved write), controlled browser (fetch/extract), ComputerAdapter disabled by default, Integration Center UI. See ADR-008.

**Phase 7:** Voice channel — modular STT/TTS providers, push-to-talk UI, session/turns, routes into IntentRouter/memory/orchestration with the same approvals as typed input. See ADR-009.

**Phase 8:** Proactive engine — persistent scheduler, event monitoring/checkpoints, provenance-backed recommendations, autonomy levels 0–3 (default 1), in-app notifications, Proactive Center UI. See ADR-010.

**Phase 9 M1–M4 (implemented):** Conversation substrate; HybridIntentRouter (ADR-012); semantic memory + ContextAssembler (ADR-013); **model registry + budget-aware ModelRouter** (ADR-014). Ports: UI `3100`, API `8100`. **M5** (unified inbox UX) not started.

**Later phases:** privileged computer backends, Firecracker, quality engine (gated).

```
┌─────────────────────────────────────────────────────────────┐
│            Channels (dashboard · future voice/API)           │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────┐
│                 JARVIS Core (IntentRouter)                   │
│        approvals · model intelligence · event bus            │
└───┬───────────────┬───────────────────┬─────────────────────┘
    │               │                   │
    ▼               ▼                   ▼
 Memory Engine  Developer Engine   Other engines
 (scoped +      (orchestrator,     (voice*/computer*/
  retrieval*)    DAG, workers,      proactive*)
                 agents, leases)
 * future / interface-only today
└────────────────────────────┬────────────────────────────────┘
                             │
                    PostgreSQL + Redis
```

### Current runtime (Phases 1–2)

```
┌─────────────────────────────────────────────────────────────┐
│                     Dashboard (Next.js)                      │
│  Overview · Assistant · … · Voice · Proactive │
└────────────────────────────┬────────────────────────────────┘
                             │ REST / JSON / SSE
┌────────────────────────────▼────────────────────────────────┐
│                      API (FastAPI)                           │
│  ┌──────────────┐ ┌──────────────┐ ┌─────────────────────┐  │
│  │ Model Router │ │ Orchestrator │ │ Worker Queue        │  │
│  └──────────────┘ └──────────────┘ └─────────────────────┘  │
│  ┌──────────────┐ ┌──────────────┐ ┌─────────────────────┐  │
│  │ Agent Runtime│ │ Tool Registry│ │ Event Bus           │  │
│  └──────────────┘ └──────────────┘ └─────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ Project Intelligence (index / search / snapshot)     │  │
│  └──────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ Integrations (GitHub / browser / computer*)          │  │
│  └──────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ Voice channel (STT/TTS → IntentRouter)               │  │
│  └──────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ Proactive (scheduler / monitor / recommendations)    │  │
│  └──────────────────────────────────────────────────────┘  │
└──────────────┬───────────────────────────────┬──────────────┘
               │                               │
        PostgreSQL                          Redis
```

## 2. System component diagram

```
User Request
    │
    ▼
Dashboard ──► API Gateway (FastAPI routers)
                │
                ├── Project Service ──► projects table
                ├── Task Service ────► tasks table
                ├── Agent Registry ──► static specialist definitions
                ├── Memory Service ─► memory_entries (Phase 1 schema)
                ├── AI Provider ────► OpenAI / Anthropic (optional)
                └── Health ─────────► Postgres + Redis probes
```

Phase 2 execution path:

```
Request → Orchestrator (LLM plan) → Approval → Persist DAG
    → Queue ready tasks (Redis notify / Postgres jobs)
    → Worker → Agent Runtime (structured analysis)
    → Events (SSE) → Schedule dependents → Complete
```

Later:

```
Agent Runtime → Worktrees / shell → Quality Engine → PR
```

## 3. Recommended repository structure

```
devos/
├── apps/
│   ├── api/                 # FastAPI backend
│   │   ├── app/
│   │   │   ├── api/v1/      # HTTP routes
│   │   │   ├── ai/          # Model Intelligence (provider-independent)
│   │   │   ├── interfaces/  # JARVIS engine protocols
│   │   │   ├── tools/       # Tool registry
│   │   │   ├── workers/     # Background workers
│   │   │   ├── core/        # config, logging, security
│   │   │   ├── db/          # session, base
│   │   │   ├── models/      # SQLAlchemy models
│   │   │   ├── schemas/     # Pydantic DTOs
│   │   │   └── services/    # Business logic
│   │   ├── alembic/
│   │   └── tests/
│   └── web/                 # Next.js dashboard
├── docs/                    # Architecture, ADRs, JARVIS roadmap
├── docker-compose.yml
├── .env.example
└── README.md
```

## 4. Database schema

Phase 1:

- **projects**, **tasks**, **memory_entries**, **usage_events**, **agent_runs**

Phase 2 additions:

- **execution_sessions** — orchestration root (request, plan, status)
- **task_dependencies** — DAG edges
- **agent_events** — sequenced audit/SSE log
- **file_leases** — exclusive write / shared read coordination
- **worker_jobs** — durable job records (idempotent)
- **tasks** extended with `execution_session_id`, `node_key`, retries
- **agent_runs** extended with session link, payloads, attempt, worker_id

JARVIS extensibility:

- **memory_entries.scope** (`project`|`global`), nullable `project_id`, `embedding_ref`
- **system_events** — cross-subsystem audit bus

Phase 3 Project Intelligence:

- **project_index_runs** — indexing passes (status, stats, optional model summary)
- **indexed_chunks** — project-scoped file excerpts (`untrusted` metadata); never global

Task status: `pending → queued → running → blocked | completed | failed | cancelled`

Execution status: `draft → planning → awaiting_approval → running → completed|failed|cancelled|rejected`

Autonomy levels (project setting): `1` suggest, `2` plan+implement (approve commit), `3` full PR, `4` approved maintenance.

## 5. API design

Base: `/api/v1`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Liveness |
| GET | `/health/ready` | Postgres + Redis readiness |
| GET/POST | `/projects` | List / register |
| GET | `/projects/{id}` | Detail |
| GET/POST | `/tasks` | List / create (optional `project_id`) |
| GET/PATCH | `/tasks/{id}` | Detail / update status |
| GET | `/agents` | Specialist catalog |
| GET | `/overview` | Dashboard aggregates (real counts) |
| GET | `/ai/status` | Provider configuration status |
| GET | `/memory` | List memory entries |
| POST | `/memory` | Create memory entry |
| GET/POST | `/executions` | List / create+plan |
| GET | `/executions/{id}` | Detail (tasks, DAG, runs, events) |
| POST | `/executions/{id}/approve` | Materialize DAG + queue |
| POST | `/executions/{id}/reject` | Reject plan |
| POST | `/executions/{id}/cancel` | Cancel + stop queue |
| GET | `/executions/{id}/events` | Event history (`after`) |
| GET | `/executions/{id}/stream` | SSE live events |
| GET | `/tools` | Tool registry |
| POST | `/tools/invoke` | Dry-run / gated tool invoke (no fabrication) |
| POST | `/jarvis/intent` | Intent routing boundary |
| GET | `/jarvis/approvals` | Approval policy catalog |
| POST | `/projects/{id}/intelligence/index` | Index local repository (project-scoped) |
| GET | `/projects/{id}/intelligence` | Intelligence snapshot |
| POST | `/projects/{id}/intelligence/search` | Lexical search (untrusted context) |
| GET | `/projects/{id}/intelligence/runs` | Index run history |
| POST | `/projects/{id}/intelligence/runs/{run_id}/cancel` | Request cancel |
| GET | `/projects/{id}/intelligence/chunks` | List indexed chunks |
| GET | `/projects/{id}/intelligence/events` | Intelligence `system_events` |
| POST | `/executions/{id}/review` | Start independent change review |
| POST | `/executions/{id}/approve-changes` | Human approve worktree changes |
| POST | `/executions/{id}/reject-changes` | Human reject worktree changes |
| POST | `/executions/{id}/rollback` | Reset/cleanup isolated worktree |
| GET | `/sandbox/status` | Sandbox adapter + allow-list + limits |
| GET | `/sandbox/worktrees` | Active isolated worktrees (authz) |
| GET | `/auth/me` | Auth principal introspection (no secrets) |
| GET/POST | `/memory` | List / create memories (scoped, authz) |
| POST | `/memory/ingest` | Create candidate memory |
| POST | `/memory/search` | Keyword search + wrapped context |
| GET | `/memory/duplicates` | Duplicate groups |
| GET | `/memory/conflicts` | Conflicting approved entries |
| GET/PATCH/DELETE | `/memory/{id}` | Inspect / edit / delete |
| POST | `/memory/{id}/approve\|reject\|archive\|restore\|supersede` | Lifecycle |
| GET | `/integrations` | Integration status (live) |
| GET | `/integrations/activity` | Recent integration audits |
| POST | `/integrations/{id}/connect` | Store encrypted credential |
| GET | `/integrations/{id}/credentials` | Credential metadata (no secrets) |
| DELETE | `/integrations/{id}/credentials/{cid}` | Revoke credential |
| POST | `/integrations/{id}/invoke` | Capability invoke (approval-gated writes) |
| POST | `/integrations/{id}/cancel/{audit_id}` | Cancel if supported |
| GET | `/voice/status` | STT/TTS provider status + retention policy |
| POST | `/voice/sessions` | Create voice session |
| GET | `/voice/sessions` | List sessions |
| GET | `/voice/sessions/{id}` | Session + turns |
| PATCH | `/voice/sessions/{id}/settings` | Voice/TTS settings |
| POST | `/voice/sessions/{id}/transcribe` | Upload audio → transcript preview |
| POST | `/voice/sessions/{id}/turns` | Submit utterance (edit allowed) |
| POST | `/voice/sessions/{id}/speak` | TTS for text |
| POST | `/voice/sessions/{id}/interrupt` | Interrupt playback / barge-in |
| POST | `/voice/sessions/{id}/cancel` | End session / stop |
| GET | `/proactive/status` | Engine status + autonomy defaults |
| POST | `/proactive/tick` | Manual monitor/schedule tick |
| GET/PUT | `/proactive/settings` | Autonomy + monitoring |
| GET/POST | `/proactive/schedules` | List / create schedules |
| POST | `/proactive/schedules/{id}/pause\|resume\|cancel` | Schedule control |
| GET | `/proactive/events` | Monitored events |
| GET | `/proactive/recommendations` | Provenance-backed recommendations |
| GET | `/proactive/notifications` | In-app notifications |

## 6. Agent communication design

Phase 1 exposes an **Agent Registry** (roles, tools, permissions, model hints) without executing agents.

Phase 2+ contract:

```json
{
  "task_id": "uuid",
  "agent": "backend_developer",
  "input": { "goal": "...", "context_refs": ["..."] },
  "constraints": { "paths_allowed": ["apps/api/**"], "max_retries": 2 },
  "output_schema": "AgentResult"
}
```

Rules:

- One writer agent per file lease (execution engine).
- Orchestrator owns DAG & retries; agents do not spawn siblings freely.
- Structured JSON outputs via provider tool/schema APIs.

## 7. Execution lifecycle (target)

1. Ingest request → normalize intent  
2. Project intelligence snapshot  
3. Plan + task DAG  
4. Acquire worktree  
5. Dispatch agents (parallel where independent)  
6. Quality gates + bounded repair  
7. Independent review  
8. Branch + PR (never push main by default)  
9. Persist memory + usage  
10. Report

Phase 1 only persists steps 0–partial-1 (project + task records).

## 8. Security architecture

- Secrets via environment / `.env` through `CredentialStore` (never committed, never logged)
- Phase 6: Fernet-encrypted `integration_credentials` vault; APIs never return plaintext tokens
- No hardcoded API keys
- Approval policy catalog for destructive / external / credential / computer / global-memory actions
- Autonomy gates for execution; tool risk metadata; shell/computer disabled by default
- Website/repo content treated as untrusted data (wrapped markers)
- API CORS limited to dashboard origin
- SQL parameterized via ORM
- File leases for write coordination
- Phase 4.5: Bearer/API-token auth when `DEVOS_AUTH_REQUIRED=true`; Docker sandbox optional via `SANDBOX_BACKEND=docker`
- Future: HSM/KMS vault backends, signed webhooks, Firecracker/VM isolation

## 9. Implementation roadmap

| Phase | Deliverable |
|-------|-------------|
| **1** | API + DB + Redis + dashboard + projects/tasks + AI abstraction |
| **2** | Orchestrator + DAG + Redis/PG workers + agent runtime + leases + SSE |
| **2.5** | JARVIS extensibility seams (interfaces, tools, memory scope, system events) |
| **3** | Project intelligence + lexical retrieval (`ProjectIntelligence` interface) |
| **3.x** | Semantic / embedding retrieval on `embedding_ref` |
| **4** | Autonomous worktrees + sandbox allow-list + review/rollback (ADR-005) |
| **4.5** | API auth, Docker sandbox, resource limits (ADR-006) |
| **5** | Persistent memory lifecycle + retrieval (ADR-007) |
| **4.x** | Firecracker/VM sandbox adapter swap |
| **5.x** | Quality engine + bounded repair |
| **6** | GitHub/browser integrations + Integration Center (ADR-008) |
| **7** | Voice channel STT/TTS + conversational UI (ADR-009) |
| **7.x** | Model budgets/fallback intelligence + Cursor packaging |
| **8** | Proactive scheduler/monitor/notifications (ADR-010) |
| **9 M1** | Conversation substrate + Assistant API/UI (ADR-011) |
| **9 M2** | Hybrid LLM + heuristic IntentRouter (ADR-012) |
| **9 M3** | Semantic memory + ContextAssembler (ADR-013) |
| **9 M4** | Model registry + DB budget enforcement (done — ADR-014) |
| **9 M5** | Unified inbox UX (not started) |
| **10+** | Voice polish, gated computer backends — see JARVIS_ROADMAP.md |

## 10. Risks and trade-offs

| Decision | Trade-off |
|----------|-----------|
| Monorepo | Simpler local DX; larger CI matrix later |
| Redis + Postgres jobs | Slight ops cost; durable orchestration |
| Async SQLAlchemy | Better concurrency; slightly harder debugging |
| Optional AI keys | App runs without providers; AI features degrade gracefully |
| No fake live agents/tools | Honest UX; quieter until adapters exist |
| Interfaces before implementations | Extra abstractions now; avoids rewrites later |
| Python 3.12 image in Docker | Host may be 3.14; container pins supported LTS for deps |

## Architecture decisions (ADR summary)

1. **PostgreSQL is source of truth**; Redis is ephemeral coordination.
2. **Provider-independent LLM protocol** with OpenAI first, Anthropic optional.
3. **Tasks are first-class**; agent runs are children of tasks (Phase 2).
4. **Never push to main by default**; PRs only when autonomy ≥ 3.
5. **Cursor remains the interactive IDE**; DevOS complements via rules/skills/MCP later — no claim of direct Cursor process control.
6. **JARVIS is the long-term OS shape**; developer automation remains the near-term product surface (ADR-003).
7. **Tools and engines must not fabricate execution**; disabled adapters return `executed=False`.
8. **Project Intelligence is project-scoped and untrusted-by-default**; consumers use `ProjectIntelligence`, not tables (ADR-004).
