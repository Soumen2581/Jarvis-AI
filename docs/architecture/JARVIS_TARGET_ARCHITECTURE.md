# J.A.R.V.I.S. — Target System Architecture

- **Status:** Draft v1.0 (Post-Audit Baseline)
- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos` (`feat/jarvis-integration`, audited at `9c39912`)

---

## 1. Architectural Invariants (Non-Negotiable)

1. **DevOS is the sole control plane** — owns authentication, authorization, approvals, autonomy policy, PostgreSQL persistence, canonical conversations, memory ownership, budgets, telemetry, and audit logs.
2. **Hermes Agent is the sole primary autonomous execution runtime** — runs isolated in `.envs/hermes` (`127.0.0.1:8642`). No LangChain, LangSmith, CrewAI, or competing orchestrator may be introduced. OpenJarvis remains strictly a disabled legacy rollback.
3. **Hermes is the sole MCP client/owner** — configured in `.envs/hermes-home/config.yaml`. DevOS does not open duplicate MCP connections; it exposes `packages/devos-mcp/server.py` (stdio) backed by authenticated loopback endpoints (`/api/v1/jarvis/internal/*`, `X-DevOS-Internal-Token`).
4. **Ollama is the sole shared local inference daemon** — single instance on `127.0.0.1:11434` (`OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_MODELS=/Volumes/Brainwavez/OllamaModels`).
5. **Browser communicates strictly with DevOS (`:8100`)** — never directly to Hermes, Ollama, PostgreSQL, Redis, or MCP servers.
6. **Single conversation & memory pipeline** — text, voice, wake-word, and proactive triggers all converge on `AssistantService` + `ContextAssembler` + `IntentRouter` + PostgreSQL.
7. **Zero silent bypasses** — every approval gate, tool policy, and autonomy check is enforced server-side in DevOS (plus Hermes's `subagent_auto_approve: false`).

---

## 2. High-Level System Topology

```text
┌────────────────────────────────────────────────────────────────────────────┐
│                     PRESENTATION & VISUALIZATION LAYER                     │
│  Next.js 16 (127.0.0.1:3100) · Tailwind · Space Grotesk / Inter / Mono     │
│  ┌──────────────┐  ┌──────────────────┐  ┌─────────────┐  ┌─────────────┐ │
│  │ /app Console │  │ /assistant Chat  │  │ /voice PTT  │  │ /agents     │ │
│  │ + Live Orb   │  │ + Unified Thread │  │ + Wake Word │  │ /mcp /usage │ │
│  └──────┬───────┘  └────────┬─────────┘  └──────┬──────┘  └──────┬──────┘ │
└─────────┼───────────────────┼───────────────────┼────────────────┼────────┘
          │ HTTP / SSE (strictly 127.0.0.1:8100, CORS allow-list)  │
          ▼                                                        ▼
┌────────────────────────────────────────────────────────────────────────────┐
│                      DEVOS CONTROL PLANE (FastAPI :8100)                   │
│                                                                            │
│  ┌─────────────────────┐  ┌──────────────────────┐  ┌───────────────────┐ │
│  │  Security Engine    │  │  Cognitive & Routing │  │  Communication    │ │
│  │  • Auth / JWT / RBAC│  │  • IntentRouter      │  │  • AssistantSvc   │ │
│  │  • AutonomyPolicy   │  │    (Hermes/Ollama +  │  │  • VoiceSvc       │ │
│  │    (Levels 1–3)     │  │     Cloud + Fallback)│  │    (shared thread)│ │
│  │  • ApprovalStore    │  │  • ModelRouter       │  │  • JarvisEventHub │ │
│  │    (TTL + scopes)   │  │    (capability/tier) │  │    (SSE + Orb)    │ │
│  │  • Durable AuditLog │  │  • ContextAssembler  │  │  • Notifications  │ │
│  └─────────────────────┘  └──────────┬───────────┘  └───────────────────┘ │
│                                      │                                     │
│  ┌─────────────────────┐  ┌──────────▼───────────┐  ┌───────────────────┐ │
│  │  Memory Engine      │  │  Awareness Engine    │  │  Voice Adapters   │ │
│  │  • Short-term (DB)  │  │  • SystemHealthSvc   │  │  • LocalWhisper   │ │
│  │  • Long-term (appr.)│  │    (CPU/RAM/Disk/    │  │    (whisper-cli   │ │
│  │  • Project + Git    │  │     Docker/Services/ │  │     Metal GPU)    │ │
│  │  • Operational      │  │     Frontend/Worker) │  │  • MacOSSay TTS   │ │
│  │    (run outcomes)   │  │  • MetricsHistory    │  │  • OpenAI (opt.)  │ │
│  │  • Embeddings       │  │  • Latency/Err MW    │  └───────────────────┘ │
│  │    (Ollama/OpenAI)  │  │  • ProactiveMonitor  │                        │
│  └─────────────────────┘  └──────────────────────┘                        │
│                                      │                                     │
│  ┌───────────────────────────────────▼───────────────────────────────────┐ │
│  │  Background Worker (`python -m app.workers.runner` or API scheduler)  │ │
│  │  • TaskAgentRuntime (worktree-isolated DAG tasks)                     │ │
│  │  • ProactiveScheduler (polling, anomaly detection, dedupe, retention) │ │
│  └───────────────────────────────────────────────────────────────────────┘ │
└──────────────────┬─────────────────────────────┬───────────────────────────┘
                   │                             │ Bearer HERMES_API_KEY
                   ▼                             ▼
┌────────────────────────────────────┐  ┌────────────────────────────────────┐
│        PERSISTENCE & CACHE         │  │   HERMES AGENT RUNTIME (:8642)     │
│  (Docker on /Volumes/Brainwavez)   │  │   .envs/hermes · v1.0.6            │
│  • PostgreSQL 16 (127.0.0.1:5432)  │  │  • SOUL.md (J.A.R.V.I.S. persona)  │
│  • Redis 7 (127.0.0.1:6379)        │  │  • 6 Curated Skills (+42 built-in) │
│                                    │  │  • 8 Bounded Specialist Profiles   │
│                                    │  │    (ephemeral `delegate_task`,     │
│                                    │  │     max_children=3, depth=1)       │
│                                    │  │  • MCP Client (sole owner)         │
└────────────────────────────────────┘  │    └─► packages/devos-mcp (stdio)  │
                                        │        └─► :8100/jarvis/internal/* │
                                        │            (X-DevOS-Internal-Token)│
                                        └─────────────────┬──────────────────┘
                                                          │ OpenAI-compat
                                                          ▼
                                        ┌────────────────────────────────────┐
                                        │   SHARED INFERENCE (:11434)        │
                                        │  • Ollama (single resident model)  │
                                        │  • /Volumes/Brainwavez/OllamaModels│
                                        │  • Optional Cloud API fallback     │
                                        │    (OpenAI / Anthropic / OpenRtr)  │
                                        └────────────────────────────────────┘
```

---

## 3. Target Layer Contracts & Data Flows

### 3.1 Unified Cognitive Lifecycle (12 Steps)
All user turns (from `/assistant`, `/voice`, `/app` quick-bar, or wake-word) flow through `AssistantService.post_message` / `stream_message`:
1. **Receive** — normalize payload, attach `channel` (`assistant` | `voice` | `wake_word` | `command_bar`), `conversation_id` (auto-create/resume per user/project), and idempotency key.
2. **Identify Intent** — `IntentRouter` classifies into `conversation`, `system_inspect`, `project_continue`, `execution_plan`, `memory_op`, `agent_delegate`, or `approval_action`. Uses `ModelRouter` (extended with a **Hermes/Ollama local provider** in `app/ai/`) when available; falls back cleanly to deterministic heuristics.
3. **Retrieve Context** — `ContextAssembler` loads bounded recent conversation history, active project metadata, and relevant approved `memory_entries` (semantic search via Ollama/OpenAI embeddings with keyword fallback).
4. **Inspect Live State (when needed)** — for `system_inspect` or `project_continue`, injects fresh read-only DevOS health/telemetry or `git status`/`git log`/open tasks snapshot.
5. **Select Capabilities** — simple `conversation` queries stream directly through Hermes (`POST /v1/chat/completions` or `/v1/responses`). Complex objectives invoke Hermes runs (`POST /v1/runs`) with optional `skill` and `specialist` profile.
6. **Plan** — for `execution_plan` or complex runs, produce an explicit structured plan before mutating state.
7. **Evaluate Permissions** — `ApprovalPolicyEngine` checks the requested `ApprovalAction` against the active **Autonomy Level (1–3)** and scope (`project` / `global` / `system`).
8. **Execute Authorized Steps** — autonomous actions proceed; gated actions pause and persist a pending `ApprovalRequest` with TTL (`expires_at`).
9. **Monitor Progress** — Hermes SSE events (`GET /v1/runs/{id}/events`) and voice events publish into `JarvisEventHub`, updating `AssistantOrbState` and `GET /api/v1/jarvis/stream`.
10. **Verify Results** — parent J.A.R.V.I.S. / worker validates tool outputs, test exit codes, or diff integrity before summarizing.
11. **Report Outcome** — stream natural, persona-aligned response separating facts, inferences, recommendations, completed actions, and pending approvals. If `channel` is `voice`/`wake_word` and `auto_speak=true`, synthesize TTS and stream audio.
12. **Preserve Operational Context** — persist user & assistant messages to PostgreSQL `messages`, record execution/approval events to durable audit log, and emit an optional **candidate** operational memory entry on significant successes/failures.

### 3.2 Unified Model Abstraction (`app/ai/`)
Add a lightweight `OllamaProvider` (or `HermesLocalProvider`) behind `LLMProvider` in `app/ai/`:
- Exposes local Ollama models discovered from `OLLAMA_HOST` (`127.0.0.1:11434`) to `ModelRouter` without launching a second daemon.
- Unblocks LLM-assisted `IntentRouter`, Autonomous Dev planning (`Orchestrator`), and local embeddings (`OllamaEmbeddingProvider` using a tiny model like `nomic-embed-text` on `/Volumes/Brainwavez` when installed) without requiring paid cloud keys.
- `ModelRouter` selects models based on capability (`tools`, `context_window >= 64000` for Hermes), task tier (`fast` / `standard` / `reasoning`), loaded-model residency, and budget.
- Cost verification stays fail-closed (`$0` only when verified local).

### 3.3 Unified Autonomy & Approval Engine (`app/services/approvals.py`)
Consolidate `AutonomyLevel` (`enums.py`) and `ProactiveAutonomyLevel` (`proactive/autonomy.py`) onto a single 3-level scale (`1 = reactive`, `2 = assisted`, `3 = autonomous`) with a clean migration/mapping layer preserving API compatibility:
- `ApprovalPolicy` honors `min_autonomy_for_auto` (default `None` for sensitive/destructive actions).
- Pending approvals stored in PostgreSQL with:
  - `id`, `request_id` (Hermes linkage), `action`, `scope`, `project_id`, `conversation_id`, `run_id`
  - `status` (`pending` | `approved_once` | `approved_session` | `denied` | `expired` | `cancelled`)
  - `expires_at` (default e.g. 10 minutes for interactive runs, 24h for proactive recommendations)
  - `decided_by`, `decided_at`, `reason`
- Every approval decision, tool execution, and Hermes run transition writes an 8-field record to PostgreSQL (`system_events` / dedicated `audit_logs` table) instead of only the in-memory `deque(maxlen=200)`.

### 3.4 System-Awareness & Historical Telemetry (`app/services/system_health.py`)
- **Expanded Probes (all optional/graceful):**
  - Existing: `devos_api`, `postgres`, `redis`, `hermes`, `openjarvis`, `ollama`, `voice_daemon`, CPU, memory, root disk.
  - Added: external SSD mount status (`/Volumes/Brainwavez` free/total), Docker container status & restart counts (via Docker socket or CLI with short timeout — gracefully `"unavailable"` when Docker is off), Next.js frontend HTTP probe (`127.0.0.1:3100`), worker heartbeat (`worker_jobs` / Redis key), active Hermes runs, and API latency/error-rate rolling window (lightweight FastAPI middleware).
- **Historical Metrics:**
  - Lightweight `telemetry_samples` table (or periodic 60s sample written by the background monitor, pruned after 7 days) storing CPU %, RAM %, internal/external disk %, API p50/p95 latency, error count, and service-up bitmask/JSON.
  - Exposed via `GET /api/v1/jarvis/telemetry/history?window=1h|6h|24h|7d`.

### 3.5 Persistent Proactive Monitor (`app/services/proactive/`)
- Wire a single opt-in/default-on lightweight `asyncio` loop inside `app/workers/runner.py` (and optionally a toggleable in-process monitor in `main.py` lifespan gated by `PROACTIVE_MONITOR_ENABLED`, so single-command host dev actually monitors continuously without faking it).
- Clearly expose `monitor_running: bool` and `last_tick_at` in `/api/v1/proactive/status` and `/api/v1/jarvis/health`.
- Extend `monitor.py` beyond executions/GitHub to evaluate:
  - Service down / flapping (e.g., Docker container restart count increased).
  - Disk pressure (internal NVMe `> 90%` warn, `> 95%` critical).
  - Unified memory pressure (`> 88%` sustained).
  - Unavailable model / unmounted external drive.
  - Stalled Hermes runs / failed background worker jobs.
  - Recurring errors (same error signature `>= 3` times within window).
- Deduplication via `ProactiveEvent.dedupe_key` + configurable per-rule cooldowns + severity thresholds (`info` / `warning` / `critical`) to prevent spam.

### 3.6 Unified Voice & Text Pipeline
- Upgrade `POST /api/v1/voice/stream` to accept an optional `conversation_id` (defaulting to the user's active voice/shared conversation in PostgreSQL when DB is online, and degrading gracefully to stateless mode only when DB is offline):
  - Loads recent history & approved memory via `ContextAssembler`.
  - Runs through `IntentRouter` (so saying *"Hey Jarvis, inspect my environment"* or *"continue where we left off"* gets the exact same routing as typing it!).
  - Persists user transcript and assistant reply into `messages` with `voice_turn_id` / `channel="voice"`.
- Keep `POST /api/v1/voice/transcribe?quiet=true` for zero-noise standby wake-word probes.
- Keep `WAKE_WORD_ENABLED` default `false` in code (opt-in per user/session in `.env` and UI).
- Optional future extension (Milestone 4/5): hoist wake-word listener into the shared Next.js `Shell` so it survives navigating between `/app`, `/assistant`, and `/voice`, plus optional standalone local macOS listener script posting to `/api/v1/voice/events` for browser-closed operation.

### 3.7 Memory & Operational Continuity
- Extend `packages/devos-mcp/server.py` (read-only / proposal-only) with:
  - `devos_project_status(project_id?)` — live git branch/status/recent commits + open tasks + pending approvals + blockers for a registered project.
  - `devos_docker_status()` — read-only container health & restart counts.
  - `devos_telemetry_history(window)` — recent metric trend & active proactive alerts.
  - `devos_logs_tail(service, lines)` — bounded, secret-redacted read-only tail of DevOS/Hermes logs.
- Automate **operational memory** candidates (`category=failure|solution|known_issue`) when Hermes runs or worker executions repeatedly fail or succeed after a prior failure.
- Add retention policy (`expires_at` / `archive_after_days`) cleaned up by the proactive scheduler.

### 3.8 Storage & External-Drive Resilience (MacBook Air M4)
- **Internal NVMe (`/System/Volumes/Data`):** OS, source repo (`~/Projects/devos`), `.envs/hermes` (`~300 MB`), `apps/api/.venv`, `apps/web/node_modules`, Homebrew binaries (`whisper-cpp`, `ffmpeg`, `ollama`).
- **External Samsung T7 (`/Volumes/Brainwavez`):** Docker Desktop VM image (Postgres + Redis volumes), `OllamaModels/`, `WhisperModels/`.
- **Unmount resilience:**
  - `LocalWhisperSTTProvider.is_configured()` already checks model file existence (`b06a395`).
  - `system_health.py` explicitly probes `/Volumes/Brainwavez` and reports `external_storage: unavailable` when unmounted.
  - Never relocate or recreate Docker volumes automatically when the drive is absent.
