# DevOS JARVIS — Target Architecture & Phase 0 Audit

**Date:** 2026-12-17 (Rev 2 — Principal Architect Audit)  
**Status:** Rev 2 — Architecture Corrected (Phases 0–7 scaffolded/implemented on `feat/jarvis-integration` @ `de0c270`; remediation checklist active in `JARVIS_INTEGRATION_PLAN.md`)  
**Repository:** `~/Projects/devos`  
**Branch / HEAD:** `feat/jarvis-integration` @ `de0c270` (branched from `master` @ `1e3a5ed`; baseline checkpointed at `4c448a7`)

> **Rev 2 audit note:** The original Phase 0 audit recorded `master` @ `1e3a5ed` before implementation. Since then, Phases 0–7 (and polish commit `de0c270`) were committed on `feat/jarvis-integration`, `psutil==7.2.2` was installed in `apps/api/.venv`, and `ollama 0.40.21` was installed and started on `127.0.0.1:11434`. Several **paper-only contracts** and **security/topology gaps** were identified during the principal-architect review and are corrected below and in `JARVIS_INTEGRATION_PLAN.md` (P0–P3). **No application code was modified as part of Rev 2.**

---

## 1. Host Environment Audit (Verified)

| Check | Observed Value | Implication |
|---|---|---|
| Machine | Apple M4, 16 GB unified memory (`17,179,869,184` bytes) | Supports 1 small + 1 medium quantized local model carefully; avoid loading multiple models simultaneously. |
| OS | macOS (Darwin `27.3.0`) | `isair/jarvis` documents dictation unavailable on macOS 26+. |
| Disk (`/System/Volumes/Data`) | `228Gi` total, `190Gi` used, **`13Gi` available (94%)** | **Severe constraint.** Cannot download large LLM weights (e.g. 27B), PyTorch, Whisper, and Chatterbox simultaneously without freeing space. |
| Python (default & DevOS `.venv`) | `Python 3.14.0` | **Conflict:** `OpenJarvis` requires `>=3.11,<3.14`. `OpenJarvis` and `isair/jarvis` **must** use separate `uv`-managed Python 3.12/3.13 venvs. |
| Node / npm | `v26.8.1` / `11.19.0` | Compatible with Next.js 16 + ReactBits `shadcn` CLI. |
| Package tools | `uv`, `brew`, `gh`, `docker` installed | `uv` can provision isolated Python 3.12 venvs. |
| Docker daemon | **Not running** (images on external drive) | Postgres 16 (`5432`) and Redis 7 (`6379`) are offline; DB-backed `devos_test` suite deferred. Last recorded baseline: `169 passed, 1 skipped` (Phase 9 M4 report). Non-DB suite: `76 passed`. |
| Ollama | **Installed (`0.40.21`, Homebrew)**, running on `127.0.0.1:11434` (`0` models) | Single host daemon via `brew services start ollama` (also installed `python@3.15` + `mlx`). Set `OLLAMA_MODELS` on external drive before pulling multi-GB weights. |
| Listening ports (`3100,8000,8100,11434,5432,6379`) | `3100`, `8100`, `11434` active in preview | **Note:** `scripts/devos up` currently invokes `docker compose up -d` (all 5 services), which collides with host `scripts/devos api` (`8100`) and `web` (`3100`). See D12. |
| `AGENTS.md` | Not present in repo root | Rules live in `.cursor/rules/devos.mdc`. |

---

## 2. Existing DevOS Baseline (Source-Verified)

### 2.1 Backend (`apps/api`)
- **Stack:** FastAPI `>=0.115`, Pydantic v2, SQLAlchemy 2 async, asyncpg, Alembic, Redis `>=5.2`, `httpx`, `cryptography`, `openai`, `structlog`. (`psutil` is **not** installed yet; zero MCP references exist.)
- **Migrations (`001`–`013`):** `001_phase1_initial` through `013_phase9_m4_budgets` (additive; head `013_phase9_m4`).
- **API Routers (`/api/v1`):** `health`, `auth_routes`, `projects`, `intelligence`, `tasks`, `agents`, `memory`, `overview`, `ai`, `executions`, `tools`, `jarvis`, `sandbox`, `integrations`, `voice`, `proactive`, `assistant`.
- **Auth & Security (`app/core/auth.py`):** Bearer token auth (`DEVOS_AUTH_REQUIRED`, default `false`), `operator`/`viewer` roles, `assert_project_access`, encrypted secret vault (`secret_box.py`).
- **AI / Model Routing (`app/ai/`):**
  - `ModelRouter` (`router.py`) — single router; currently registers `openai` and `anthropic` only. No `openjarvis` or `ollama` provider yet.
  - `ModelRegistry` (`registry.py`) — configurable catalog (`AI_MODEL_REGISTRY_JSON`), task classes (`intent`, `extract`, `summarize`, `chat`, `plan`, `code`, `architecture`, `review`, `embedding`, `stt`, `tts`), default tiers (`economy`, `standard`, `strong`).
  - `budget.py` — DB-backed atomic reservations (`SELECT FOR UPDATE`), `ai_budget_limits`, `ai_budget_reservations`, extended `usage_events`, `client_request_id` idempotency, `metered_embedding`, `metered_audio`.
- **Orchestration & Agents:**
  - `Orchestrator` + `AgentRuntime` + `worker_jobs` + Redis notify + DAG validation + worktrees + `LocalProcessSandbox` / `DockerSandbox` + `review.py`.
  - Static specialist catalog (`app/services/agents.py`, 13 developer agents).
- **Tools (`app/tools/registry.py`):** Static `TOOL_CATALOG` with `ToolRisk` (`low|medium|high|critical`), `permissions_required`, `requires_approval`, `adapter`. Unrestricted `shell` is permanently `enabled=False`. No MCP client/server yet.
- **Assistant & Context (`app/services/`):**
  - `AssistantService` (`assistant.py`) — conversations, messages, SSE streaming (`status`, `message`, `done`, `error`), idempotency, inbox (`pending_messages`, `awaiting_executions`, `recommendations`, `notifications`).
  - `HybridIntentRouter` (`intent.py`) — LLM JSON classification + `DeveloperIntentRouter` heuristic fallback + safety overrides (`intent_catalog.py`).
  - `ContextAssembler` (`context_assembler.py`) — conversation + approved memory (hybrid semantic/keyword via `memory_embeddings` JSONB) + Project Intelligence chunks, wrapped as untrusted data, secret-scrubbed.
- **Voice (`app/voice/`, `app/services/voice.py`, `app/api/v1/voice.py`):**
  - Push-to-talk REST endpoints (`/status`, `/sessions`, `/transcribe`, `/turns`, `/speak`, `/interrupt`, `/cancel`).
  - Providers: `openai` (Whisper/TTS), `fake`, `disabled`. No local Whisper/Piper/Chatterbox or wake-word/VAD yet.
  - Dual-writes voice turns into unified `conversations` / `conversation_messages`.
- **Real-time & Events:**
  - `system_events` (`event_bus.py`) — persisted cross-subsystem audit log.
  - `agent_events` — sequenced SSE stream (`GET /api/v1/executions/{id}/stream?after=`).
  - Assistant SSE on `POST /api/v1/assistant/conversations/{id}/messages` (`stream=true`).
  - **No unified WebSocket or global SSE stream** for live voice state, runtime health, or agent telemetry yet.
- **Note on `/health/ready`:** Mounted at `/api/v1/health/ready`? Wait — in `router.py`, `health.router` has no prefix and is mounted at root (`GET /health`, `GET /health/ready`), while `api.ts` calls `api.healthReady()`. Verified `health.py` defines `/health` and `/health/ready` on `router = APIRouter(tags=["health"])`.
- **Tests (`apps/api/tests/`):** 21 test modules; last verified baseline `169 passed, 1 skipped` on `devos_test`.

### 2.2 Frontend (`apps/web`)
- **Stack:** Next.js `16.4.6` (App Router, Turbopack), React `19.3.0`, TypeScript 5, Tailwind CSS `4.3.3`, `lucide-react`, `class-variance-authority`, `clsx`, `tailwind-merge`.
- **Routes (16):** `/`, `/assistant`, `/projects`, `/tasks`, `/agents`, `/execution`, `/execution/[id]`, `/history`, `/memory`, `/integrations`, `/voice`, `/proactive`, `/git`, `/tests`, `/usage`, `/settings`.
- **Current visual state:** Warm paper/stone light theme (reverted after earlier HUD attempt). Needs the new **dark cinematic ReactBits** command center.
- **Config:** `NEXT_PUBLIC_API_URL=http://localhost:8100`, port `3100`.
- **Note:** `apps/web/src/components/layout/hud-frame.tsx` was deleted previously. `/usage`, `/git`, `/tests` remain light placeholders.

---

## 3. Upstream Repository Audits (Source-Verified)

### 3.1 `open-jarvis/OpenJarvis` (Stanford SAIL — Apache-2.0)
- **Latest release tag observed:** `desktop-v1.0.5` (2026-11-11).
- **Python requirement:** `>=3.11,<3.14` (incompatible with host Python 3.14).
- **CLI collision:** `[project.scripts] jarvis = "openjarvis.cli:main"` → **must** wrap as `openjarvis` in an isolated venv.
- **Relevant extras:** `server` (`fastapi`, `uvicorn`, `pydantic`), `inference-mlx`, `inference-cloud`, `energy-apple`, `speech`, `voice`.
- **Server (`openjarvis.cli.serve` / `openjarvis.server.app`):**
  - Default bind: `127.0.0.1:8000` (`ServerConfig`).
  - Auth: `AuthMiddleware` checks `Authorization: Bearer <OPENJARVIS_API_KEY>` on `/v1/*` and `/api/*` (`/health` and webhooks exempt). WebSocket uses subprotocol `openjarvis.auth.v1` + `openjarvis.key.b64url.<key>`.
  - **OpenAI-compatible & core endpoints (`server/routes.py`):**
    - `POST /v1/chat/completions` (`model`, `messages`, `temperature`, `max_tokens`, `stream`, `tools`) — supports streaming and tool calls; returns `ComplexityInfo` (`score`, `tier`, `suggested_max_tokens`) in `server/models.py`.
    - `GET /v1/models`, `POST /v1/models/pull`, `DELETE /v1/models/{model_name:path}`
    - `GET /health`, `GET /v1/info`, `GET /v1/savings`, `GET /v1/security/scan`
  - **Platform API routes (`server/api_routes.py` & `agent_manager_routes.py`):**
    - `/v1/agents` (`GET`, `POST`, `DELETE /{id}`, `POST /{id}/message`)
    - `/v1/managed-agents`, `/v1/templates`, `/v1/tools`
    - `/v1/traces` (`GET`, `GET /{trace_id}`)
    - `/v1/telemetry/stats`, `/v1/telemetry/energy`, `/v1/metrics`
    - `/v1/sessions`, `/v1/skills`, `/v1/budget`, `/v1/memory`, `/v1/speech` (`/transcribe`, `/synthesize`, `/health`, `/tts/health`)
    - WebSocket: `WS /v1/agents/events` (`server/ws_bridge.py`) streaming `EventBus` `EventType`s (`inference_start/end`, `tool_call_start/end`, `agent_turn_start/end`, `trace_step/complete`, `tool_timeout`, `capability_denied`, `security_block`, etc.).
- **Agent extension API (`openjarvis.core.registry.AgentRegistry`, `openjarvis.agents._stubs`):**
  - Subclass `BaseAgent` or `ToolUsingAgent`; register via `@AgentRegistry.register("name")`.
  - Uses `AgentContext(conversation, tools, memory_results, metadata)` and returns `AgentResult(content, tool_results, turns, metadata)`.
  - Built-in agents: `simple`, `orchestrator`, `native_react`, `native_openhands`, `deep_research`, `morning_digest`, `monitor_operative`, `operative`.
- **MCP ownership (`openjarvis.mcp.loader`):**
  - `MCPConfig(enabled=True, servers="")` in `config.toml` — `servers` is inline JSON or path to a JSON file resolved inside `config_dir`.
  - `load_mcp_tools_from_config` returns `(tools, clients)` (callers must keep `clients` referenced so transports stay alive).
- **Ollama integration (`openjarvis.core.ollama_host`):**
  - Reads `OLLAMA_HOST`, normalizes via `normalize_ollama_host` (defaults to `http://localhost:11434`).
- **Important nuance:** In `routes.py`, if `config.agent.context_from_memory` is `True`, OpenJarvis injects its own memory into `/v1/chat/completions`. When DevOS owns memory (`ContextAssembler`), we must set `context_from_memory = false` in OpenJarvis's config to avoid double/conflicting memory injection!

### 3.2 `isair/jarvis` (Desktop Voice Layer — Non-Commercial License)
- **License:** **Custom Non-Commercial License** (free for personal, educational, research use; commercial use requires separate license from Baris Sencan).
- **Structure:** Python `src/jarvis/` + `src/desktop_app/` (PyQt6 + PyQt6-WebEngine), Flask, `faster-whisper==1.2.1`, `mlx-whisper>=0.4.0` (Apple Silicon), `webrtcvad==2.0.10`, `sounddevice==0.4.7`, `piper-tts>=1.3.0`, `chatterbox-tts==0.1.2`, `mcp==1.13.1`, `faiss-cpu>=1.7.4`.
- **Dependency conflicts:** Pins `numpy<2.0.0`, `pydantic>=2.11,<2.14`, `av>=11,<13`, `setuptools<81` — strictly incompatible with both DevOS and OpenJarvis venvs. Must run in its own isolated venv (`voicejarvis`).
- **Config:** `~/.config/jarvis/config.json` (overridable via `JARVIS_CONFIG_PATH`).
  - Supports `"llm_provider": "openai_compatible"`, `"llm_base_url": "..."`, `"llm_api_key": "..."`, `"llm_chat_model": "..."`, `"fast_model": "..."`.
  - To disable its duplicate features: `"mcps": {}`, `"web_search_enabled": false`, `"wikipedia_fallback_enabled": false`, `"location_auto_detect": false`, `"location_enabled": false`.
  - Memory stored under `~/.local/share/jarvis` — should NOT be treated as DevOS's source of truth.
- **Listening state machine (`src/jarvis/listening/state_manager.py`):** `WAKE_WORD`, `COLLECTING`, `HOT_WINDOW` with echo tolerance & silence timeouts.
- **OS limitation:** Dictation is **unavailable on macOS 26+** (#172). Spoken "stop" can be mistaken for echo while speaking (#24).

### 3.3 ReactBits (`https://reactbits.dev/`)
- **Distribution:** Copy-paste / `npx shadcn@latest add @react-bits/<Name>-TS-TW` (no monolithic runtime package).
- **License:** MIT + Commons Clause (free for personal/commercial apps; cannot resell/redistribute the components themselves).
- **Verified free catalog matches:**
  - `Aurora`, `Beams`, `SoftAurora` (backgrounds)
  - `SignalOrb` (micro — voice orb that glows while listening, rolls wave while thinking, ripples with speech, supports live audio level!) and `Orb` (background)
  - `SpotlightCard`, `TiltedCard`, `Dock` (components)
  - `BlurText`, `DecryptedText`, `CountUp` (text animations)
  - `AnimatedContent`, `Magnet` (animations)
  - `Hyperspeed` (optional boot/activation — lazy-loaded)

---

## 4. Target Service Boundaries & Data Flow

| Service | Default Port | Env Var | Role | Isolation |
|---|---|---|---|---|
| DevOS Frontend | `127.0.0.1:3100` | `WEB_PORT` / `PORT` | Jarvis Command Center UI (Next.js + ReactBits) | `apps/web` (host) |
| DevOS FastAPI | `127.0.0.1:8100` | `API_HOST`, `API_PORT` | Control plane, auth, Postgres, gateway, SSE, approvals, budgets | `apps/api/.venv` (Python 3.14 or 3.12, host) |
| DevOS Worker | *(no port)* | `WORKER_CONCURRENCY` | Async DAG/sandbox execution worker (`app.workers.runner`) | `apps/api/.venv` or Docker |
| OpenJarvis | `127.0.0.1:8000` | `OPENJARVIS_HOST`, `OPENJARVIS_PORT` | Intelligence plane: agents, MCP owner, reasoning, traces | `.envs/openjarvis` (Python 3.12) via `scripts/openjarvis` |
| Ollama | `127.0.0.1:11434` | `OLLAMA_HOST` | Single shared inference runtime (`OLLAMA_MAX_LOADED_MODELS=1`) | Host daemon |
| `isair/jarvis` | Desktop process *(audit Flask port; avoid `:5000`)* | `VOICE_DAEMON_ENABLED` | Wake-word, VAD, Whisper/MLX-Whisper, Piper (defer Chatterbox), mic/audio | `.envs/voicejarvis` (Python 3.12) via `scripts/voicejarvis` |
| PostgreSQL 16 | `127.0.0.1:5432` | `POSTGRES_PORT` | Authoritative DevOS state | Docker Compose (infra-only default) |
| Redis 7 | `127.0.0.1:6379` | `REDIS_PORT`, `REDIS_URL` | Worker notifications, cross-process SSE pub/sub, cancel flags | Docker Compose (infra-only default) |

```text
Browser (http://localhost:3100 or http://127.0.0.1:3100)
   │  REST + SSE (never directly to :8000 or :11434)
   ▼
DevOS FastAPI (127.0.0.1:8100)  ◄──── Voice Adapter / Bridge ◄── isair/jarvis (desktop)
   │  ├── Auth / RBAC / Approvals / Budgets / Postgres / ContextAssembler
   │  ├── OpenAI-compat (/api/v1/compat/v1 → AssistantService) + Native Adapter (Bearer OPENJARVIS_API_KEY)
   │  ├── Redis Pub/Sub (worker + multi-worker SSE + devos:cancel:<id>)
   │  └── WS relay (WS /v1/agents/events → DevOS SSE /api/v1/jarvis/stream)
   ▼
OpenJarvis (127.0.0.1:8000, OPENJARVIS_API_KEY required when enabled)
   │  ├── AgentRegistry (custom devos-agents + built-in agents; scoped callback tools to DevOS)
   │  ├── Central MCP Loader (config/openjarvis/mcp_servers.json)
   │  └── OpenJarvis → Ollama (OLLAMA_HOST)
   ▼
Ollama (127.0.0.1:11434) — single daemon, single model store (OLLAMA_MODELS on external drive)
```

> **Topology note (D12):** Because Ollama (Metal) and OpenJarvis run natively on the macOS host, the default local topology runs **only** `postgres` and `redis` in Docker (`docker compose up -d postgres redis`) and runs `api`, `web`, `worker`, `openjarvis`, and `ollama` on host loopback. If `api` is run inside Docker, it **must** target `http://host.docker.internal:8000` and `http://host.docker.internal:11434` and mount `./config:/config:ro` with an explicit `OPENJARVIS_MCP_CONFIG_PATH`.

---

## 5. Duplication & Conflict Matrix

| Capability | DevOS | OpenJarvis | `isair/jarvis` | Resolution (Single Owner) |
|---|---|---|---|---|
| Auth & permissions | `app/core/auth.py` | `AuthMiddleware` (single key) | None | **DevOS** owns user auth/RBAC/approvals; OpenJarvis uses shared internal `OPENJARVIS_API_KEY` on loopback. |
| Conversations | Postgres `conversations` | `/v1/sessions` | Local files | **DevOS** owns canonical history; OpenJarvis receives session/context per turn. |
| Long-term memory | Postgres `memory_entries` + `memory_embeddings` | `/v1/memory` (FAISS/BM25) | `~/.local/share/jarvis` | **DevOS** owns user/project memory (`ContextAssembler`); disable OpenJarvis `context_from_memory` and `isair` memory writes. |
| Orchestration | `Orchestrator` (DAG + worktrees + sandbox) | `orchestrator` agent / workflows | Background tasks | **DevOS** keeps repo DAG/worktree/sandbox execution; **OpenJarvis** owns interactive multi-agent reasoning & tool loops. |
| Model routing | `ModelRouter` + DB budgets | Complexity router + engine | `fast_model` / `chat_model` | **DevOS** `ModelRouter` enforces budgets & tier selection; forwards to **OpenJarvis** as a provider backend (`openjarvis`), letting OpenJarvis call **Ollama**. |
| MCP servers | None | `openjarvis.mcp.loader` | `mcps` in `config.json` | **OpenJarvis** is sole MCP owner. `isair/jarvis` `mcps: {}`. DevOS exposes controlled read/write APIs and reads tool list from OpenJarvis. |
| Voice STT/TTS | OpenAI Whisper/TTS (PTT) | `faster-whisper` / Kokoro | `mlx-whisper` / Piper / Chatterbox | **Voice bridge** (`isair/jarvis` or pluggable local provider) emits voice events to **DevOS**; DevOS forwards through its assistant pipeline. Keep behind `VOICE_DAEMON_ENABLED=false` until validated. |
| Desktop actions | `ComputerAdapter` (disabled) | `claude_code` / file tools | Screenshot OCR / files / dictation | **Disabled by default** behind `DESKTOP_ACTIONS_ENABLED=false` and DevOS approval policy. |
| CLI name | `devos` (none installed) | `jarvis` | `jarvis` (`main.py`) | Explicit wrapper scripts in `scripts/`: `devos`, `openjarvis`, `voicejarvis`. |
| Budgets / telemetry | Postgres `usage_events` + reservations | `/v1/budget`, `/v1/telemetry`, `/v1/traces` | Memory budget UI | **DevOS** owns authoritative budgets & usage; **OpenJarvis** owns agent execution traces & hardware energy telemetry, surfaced through DevOS APIs. |

---

## 6. Dependency & Integration Map

1. **DevOS → OpenJarvis:** New `OpenJarvisClient` (`app/integrations/openjarvis.py`) + `OpenJarvisProvider` (`app/ai/openjarvis_provider.py`) registered inside existing `ModelRouter`.
2. **DevOS → Ollama (read-only health/discovery):** Probes `GET /api/tags` and `GET /api/ps` only for health/status and model discovery (no direct chat generation bypass — generation flows `DevOS → OpenJarvis → Ollama`).
3. **OpenJarvis → Custom Agents:** New package `packages/devos-agents/` (or `services/openjarvis_agents/`) using `BaseAgent` / `ToolUsingAgent` + `@AgentRegistry.register(...)`.
4. **OpenJarvis → MCP:** Single config file `config/openjarvis/mcp_servers.json` referenced by `config/openjarvis/config.toml`.
5. **`isair/jarvis` → DevOS:** Point `isair/jarvis` `llm_base_url` to a DevOS OpenAI-compatible shim endpoint (`http://127.0.0.1:8100/api/v1/compat/v1`) **or** dedicated voice bridge webhook (`POST /api/v1/voice/events`) so **all** voice commands enter the DevOS assistant pipeline (auth + conversation persistence + approvals) before reaching OpenJarvis.
   - *Note:* If a voice client connects directly to OpenJarvis `http://127.0.0.1:8000/v1`, it would bypass DevOS conversation persistence and auth. Therefore, providing `/api/v1/compat/v1/chat/completions` and `/api/v1/compat/v1/models` on DevOS (proxying to `AssistantService` → `OpenJarvis`) satisfies both `isair/jarvis`'s OpenAI-compatible contract **and** the "Voice → DevOS → OpenJarvis → Ollama" invariant!
6. **Frontend → DevOS:** Unified real-time SSE stream (`GET /api/v1/jarvis/stream`) multiplexing assistant state, voice events, execution updates, OpenJarvis agent events, and runtime health — extending DevOS's existing SSE pattern rather than adding a competing real-time protocol.

---

## 7. Rev 2 Critical Audit Findings (Summary)

The principal-architect review of the Phase 0 audit against `feat/jarvis-integration` @ `de0c270` identified the following concrete defects that must be closed before enabling live OpenJarvis / voice execution (tracked with acceptance criteria in [JARVIS_INTEGRATION_PLAN.md](JARVIS_INTEGRATION_PLAN.md)):

- **Paper-only / unwired contracts:** `compat.py` calls `ModelRouter` directly (bypassing `AssistantService`, `conversations` persistence, and `ContextAssembler`, and silently dropping `payload.tools`); `can_execute_tool()` is never called; `register_cancel_token()` is never called; `build_local_model_spec()` is never called; `DESKTOP_ACTIONS_ENABLED` and `AUTONOMOUS_EXECUTION_ENABLED` are never checked; `WS /v1/agents/events` relay does not exist; `devos-agents` is never imported/registered by `scripts/openjarvis`; `services/voice_bridge/bridge.py` has no caller/entrypoint.
- **Security gaps:** `API_HOST=0.0.0.0` with `DEVOS_AUTH_REQUIRED=false` grants unauthenticated `operator` access; `docker-compose.yml` publishes `5432`/`6379`/`8100`/`3100` on `0.0.0.0` with default `devos:devos`; `DEVOS_SECRET_KEY` has no non-dev weak-secret guard; `?access_token=` is accepted on all routes (not just `/stream`); `OPENJARVIS_API_KEY` is optional/blank; `/api/v1/jarvis/stream` broadcasts all voice transcripts to every connected subscriber (including `viewer`) and `api.jarvis.streamUrl()` sends no auth token/cookie; tool classification relies on regex over tool names (`fetch` marked `READ_ONLY` + `viewer`, SSRF vector).
- **Duplicate services & flags:** Two voice routers under `/api/v1/voice` (`voice.py` vs `jarvis_voice.py`); two routing tiers (`ModelRegistry` `economy|standard|strong` vs `model_routing.py` `fast|standard|reasoning`); three agent catalogs; two tool risk models (`ToolRisk` vs `ActionRiskClass`); duplicate flags (`DESKTOP_ACTIONS_ENABLED` vs `COMPUTER_INTEGRATION_ENABLED`, `AUTONOMOUS_EXECUTION_ENABLED=false` vs `AUTONOMOUS_APPLY_WRITES=true`); `JarvisEventHub` in-memory vs Redis/DB-backed execution SSE.
- **Port & topology collisions:** `scripts/devos up` runs all 5 Compose services, colliding with host `scripts/devos api` (`8100`) and `web` (`3100`); `docker-compose.yml` hardcodes `6379:6379` and `3100:3100`; `tool_policy.py` resolves `mcp_servers.json` via `parents[4]` (breaks inside Docker `/app`); `API_CORS_ORIGINS` omits `http://127.0.0.1:3100`; `OPENJARVIS_PORT` and `OPENJARVIS_BASE_URL` can drift; `isair/jarvis` Flask port is unaudited (default `5000` collides with macOS AirPlay Receiver).
- **Memory, disk & inference bottlenecks:** 16 GB unified memory sits at ~6.1–6.2 GiB used before Docker/Ollama/OpenJarvis/voice; `OLLAMA_MAX_LOADED_MODELS=1` / `OLLAMA_NUM_PARALLEL=1` / `OLLAMA_KEEP_ALIVE` are unset; `JARVIS_LLM_INTENT=true` + multi-tier routing can thrash model loads on every turn; `compat.py` and `jarvis_models.py` call `resolve_tier_model(tier, [])` (never passing discovered models); `discover_models()` has no TTL cache; `collect_runtime_health()` awaits probes sequentially; `OpenJarvisClient`/`OllamaHealthClient` instantiate a fresh `httpx.AsyncClient` per request; `build_local_model_spec` hardcodes `context_window=32_768` and `is_local` unsafely trusts `owned_by in (None, "", "openjarvis")`; `OpenJarvisProvider` ignores per-request `max_output_tokens`; no local Ollama embedding provider is wired (`EMBEDDING_PROVIDER=auto` is OpenAI-only); `OpenJarvis` `/v1/memory` writes and `isair/jarvis` `~/.local/share/jarvis` writes are not explicitly disabled.
