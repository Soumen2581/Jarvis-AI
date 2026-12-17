# DevOS JARVIS — Phased Integration Plan (Rev 2)

**Date:** 2026-12-17 (Rev 2 — Principal Architect Audit)  
**Companion:** [JARVIS_ARCHITECTURE.md](JARVIS_ARCHITECTURE.md) · [JARVIS_DECISIONS.md](JARVIS_DECISIONS.md)

> **Rev 2 note:** Original Phases 0–7 were implemented/scaffolded on `feat/jarvis-integration` through commit `de0c270`. The **Prioritized Remediation & Implementation Checklist (P0–P3)** and **Required Integration Contracts** appended below supersede any conflicting prose in Phases 1–7 and must be completed before enabling live OpenJarvis, MCP write tools, or `isair/jarvis` voice execution.

---

## Pre-Flight (Before Phase 1)

1. **Git safety checkpoint:** Commit or branch the uncommitted Phase 4.5–9 M4 changes currently on `master` (e.g. `git checkout -b feat/jarvis-integration`).
2. **Start Docker Desktop:** Required for Postgres 16 (`devos`, `devos_test`) and Redis 7.
3. **Disk space check:** Currently `13 GiB` free on `/System/Volumes/Data`. For a minimal local stack (Ollama + 1–2 small models like `qwen3.5:0.8b` ~0.8 GB + `gemma4:e2b` ~3 GB + `OpenJarvis` venv ~1.5 GB), at least **15–20 GiB free** is recommended; for `isair/jarvis` + Whisper + Piper/Chatterbox + PyTorch, **25–35 GiB free** is recommended.
4. **Confirm Phase 0 decisions** in `JARVIS_DECISIONS.md` (notably `isair/jarvis` non-commercial license and model tier sizing for 16 GB M4).

---

## Phase 1 — Architecture Foundation (No New Migrations)

**Goal:** Add DevOS-side contracts, configuration, OpenJarvis/Ollama adapters, health probes, and isolated CLI wrappers without breaking any existing DevOS service.

### Files to add / update
- `apps/api/app/core/config.py` & `.env.example`:
  - `OPENJARVIS_ENABLED=false`, `OPENJARVIS_BASE_URL=http://127.0.0.1:8000`, `OPENJARVIS_API_KEY=` (optional loopback secret), `OPENJARVIS_TIMEOUT_SECONDS=120`
  - `OLLAMA_HOST=http://127.0.0.1:11434`
  - `JARVIS_TIER_FAST_MODEL=`, `JARVIS_TIER_STANDARD_MODEL=`, `JARVIS_TIER_REASONING_MODEL=` (empty until discovered/configured)
  - Feature flags (all `false` by default): `VOICE_DAEMON_ENABLED=false`, `WAKE_WORD_ENABLED=false`, `DESKTOP_ACTIONS_ENABLED=false`, `AUTONOMOUS_EXECUTION_ENABLED=false`
- `apps/api/app/schemas/jarvis_platform.py`:
  - Pydantic contracts: `RuntimeHealthResponse`, `ServiceStatus`, `SystemTelemetry`, `AssistantOrbState`, `VoiceEvent`, `OpenJarvisModel`, `OpenJarvisAgent`, `OpenJarvisTool`, `OpenJarvisTrace`, `RoutingTier`.
- `apps/api/app/integrations/openjarvis.py`:
  - Async `httpx` client wrapping `/health`, `/v1/info`, `/v1/models`, `/v1/chat/completions` (sync + streaming SSE + cancellation via closed stream/context), `/v1/agents`, `/v1/managed-agents`, `/v1/tools`, `/v1/traces`, `/v1/telemetry/stats`, `/v1/telemetry/energy`.
  - Clean structured error types (`OpenJarvisUnavailableError`, `OpenJarvisAuthError`, `OpenJarvisError`).
- `apps/api/app/ai/openjarvis_provider.py`:
  - `LLMProvider` implementation delegating to `OpenJarvisClient`; registered in existing `ModelRouter` when `OPENJARVIS_ENABLED=true`.
- `apps/api/app/services/system_health.py`:
  - Aggregates real health for DevOS API, Postgres, Redis, OpenJarvis, Ollama (`GET /api/tags`, `GET /api/ps`), and Voice daemon status.
  - Real host CPU/memory telemetry via `psutil` (add `psutil>=5.9` to `pyproject.toml`) or explicit `null`/unavailable — never fabricated.
- `apps/api/app/api/v1/jarvis_system.py` (or extend `health.py` / `jarvis.py`):
  - `GET /api/v1/jarvis/health` (aggregated service health + telemetry, auth-gated if `DEVOS_AUTH_REQUIRED`).
  - `GET /api/v1/jarvis/flags` (current feature flags).
- `scripts/devos`, `scripts/openjarvis`, `scripts/voicejarvis`:
  - Executable wrappers invoking each isolated venv by absolute path so `jarvis` CLI binaries never collide.
- `config/openjarvis/config.toml.example` & `config/openjarvis/mcp_servers.json.example`:
  - Sets `context_from_memory = false`, `OLLAMA_HOST`, host `127.0.0.1`, port `8000`, CORS restricted.
- `apps/api/tests/test_jarvis_phase1_foundation.py`:
  - Mocked HTTP tests for OpenJarvis client, Ollama health, provider registration, error handling, and feature flags.

### Verification gate
- `pytest tests/test_jarvis_phase1_foundation.py` + full existing `devos_test` suite green.

---

## Phase 2 — Shared Inference & Complexity-Based Routing

**Goal:** Connect DevOS → OpenJarvis → Ollama, discover installed models, implement 3-tier complexity routing (`fast`, `standard`, `reasoning`), validate streaming & cancellation, and expose OpenAI-compatible shim for voice.

### Deliverables
- Upgrade `ModelRouter` (`app/ai/router.py`) + `ModelRegistry` (`app/ai/registry.py`):
  - Map 3 logical tiers: `fast` (`economy`), `standard`, `reasoning` (`strong`).
  - Deterministic complexity classifier (`app/services/complexity.py`): evaluates message length, code/planning keywords, tool requirement, conversation context length, latency sensitivity; falls back to fast model only when ambiguous and configured.
  - Dynamic model discovery via `OpenJarvisClient.list_models()` (never hardcode unavailable model names; cache briefly; avoid gratuitous model switching on 16 GB unified memory).
  - Support streaming completions (`complete_stream`) with `asyncio.CancelledError` / Abort propagation and budget reservation reconciliation on cancel/error.
  - Model switching & tier preference endpoints: `GET /api/v1/jarvis/models`, `PUT /api/v1/jarvis/models/routing`.
- OpenAI-compatible gateway shim (`apps/api/app/api/v1/compat.py`):
  - `GET /api/v1/compat/v1/models`
  - `POST /api/v1/compat/v1/chat/completions` (routes through DevOS `AssistantService` → `OpenJarvis` so `isair/jarvis` cannot bypass auth, persistence, or budgets).
- Tests (`test_jarvis_phase2_routing.py`):
  - Deterministic tier selection, unavailable model fallback, streaming chunks, cancellation releases budget reservation, compat endpoint auth & persistence.

### Live validation (once Ollama + OpenJarvis are installed)
- Validate `/v1/models`, `/v1/chat/completions`, streaming, tool calling, cancellation, model identification against `http://127.0.0.1:8000/v1` backed by single Ollama `http://127.0.0.1:11434`.

---

## Phase 3 — Custom Agents & Centralized MCP

**Goal:** Register custom DevOS agents inside OpenJarvis via `AgentRegistry`, centralize MCP in OpenJarvis, enforce DevOS permission tiers/approvals, and surface traces.

### Deliverables
- New isolated package `packages/devos-agents/` (installed editable into `.envs/openjarvis`):
  - Shared `DevOSAgentBase(ToolUsingAgent)` with trace IDs, cancellation checks, structured outputs, and OpenJarvis `EventBus` emission.
  - `assistant_agent`, `reasoning_agent`, `research_agent`, `coding_agent`, `system_agent`, `memory_agent`, `orchestrator_agent` — each adding distinct prompts, allowed tool sets, and output contracts (no trivial wrappers; reuse OpenJarvis's built-in `orchestrator` / `deep_research` primitives where appropriate).
  - Entry-point registration module imported by `scripts/openjarvis`.
- Central MCP configuration (`config/openjarvis/mcp_servers.json`):
  - Tool permission overlay (`apps/api/app/services/tool_policy.py`) mapping every discovered OpenJarvis/MCP tool to risk (`read_only`, `reversible`, `external_side_effect`, `destructive`), required permission, `requires_approval`, and timeout.
  - API routes (`GET /api/v1/jarvis/agents`, `POST /api/v1/jarvis/agents/{agent_id}/message`, `GET /api/v1/jarvis/mcp`, `GET /api/v1/jarvis/traces`, `GET /api/v1/jarvis/traces/{id}`).
  - DevOS exposes a controlled tool adapter endpoint (so OpenJarvis `memory_agent` / `system_agent` can query DevOS memory/health with scoped read/write permissions — never direct DB access).
- Unified real-time SSE endpoint (`GET /api/v1/jarvis/stream`):
  - Relays OpenJarvis `WS /v1/agents/events` + DevOS `system_events` + voice events with heartbeats, event IDs, ordering, and reconnection.
- Tests (`test_jarvis_phase3_agents_mcp.py`):
  - Agent registration & contract tests, MCP discovery, permission enforcement, approval-required block, trace retrieval.

---

## Phase 4 — Voice Integration (`isair/jarvis` Bridge)

**Goal:** Connect desktop wake-word/VAD/Whisper/Piper/Chatterbox through DevOS without duplicating conversations or agents. Keep feature flags disabled by default.

### Deliverables
- Voice event contract (`app/schemas/jarvis_platform.py` + `app/services/voice_bridge.py`):
  - Events: `voice.listening`, `voice.wake_detected`, `voice.transcription_started`, `voice.transcription_completed`, `assistant.thinking`, `assistant.speaking`, `assistant.interrupted`, `voice.error`.
  - `POST /api/v1/voice/events` (authenticated, gated by `VOICE_DAEMON_ENABLED`) — records session state, publishes to `system_events` & SSE stream, forwards `transcription_completed` into `AssistantService` (same pipeline as text), cancels active stream on `assistant.interrupted`.
- `config/voicejarvis/config.json.example`:
  - Points `isair/jarvis` to `http://127.0.0.1:8100/api/v1/compat/v1` with `mcps: {}`, web search off, memory sync disabled.
- Optional lightweight local bridge daemon (`services/voice_bridge/`) translating `isair/jarvis` state transitions into DevOS `POST /api/v1/voice/events`.
- Setup guide for isolated `.envs/voicejarvis` (Python 3.12) via `scripts/voicejarvis`.
- Note macOS 26+/27 dictation limitation and keep `DESKTOP_ACTIONS_ENABLED=false`.
- Tests (`test_jarvis_phase4_voice.py`):
  - Voice event contract validation, flag-disabled rejection, transcription → conversation persistence, interruption cancels active generation, no hardware required.

---

## Phase 5 — Jarvis Frontend (ReactBits Evolution)

**Goal:** Evolve `apps/web` into a dark cinematic Jarvis command center while preserving all existing DevOS routes and backend contracts. Performant on MacBook Air M4 16 GB; honors `prefers-reduced-motion`.

### ReactBits components (installed as TS-TW into `apps/web/src/components/reactbits/`)
- `Aurora` (single subtle atmospheric background, lazy-loaded, disabled on reduced motion)
- `SignalOrb` (central state-driven intelligence orb)
- `SpotlightCard` (system, agent, model, MCP cards)
- `BlurText` (assistant response reveal)
- `DecryptedText` (boot/diagnostics readout)
- `CountUp` (live CPU/RAM/spend/token counters)
- `Magnet` (key controls: PTT, send, interrupt)
- `TiltedCard` (selected agent panels, reduced-motion safe)
- `AnimatedContent` (view transitions)
- `Dock` (primary floating navigation, replacing/complementing flat 15-item sidebar)
- `Hyperspeed` (optional lazy-loaded boot/activation sequence, toggleable/off on reduced motion)

### Views (all connected to real APIs; zero fake telemetry)
- **Central Assistant (`/assistant` & promoted `/` landing option):** `SignalOrb` bound to real backend state (`offline`, `initializing`, `idle`, `listening`, `processing`, `reasoning`, `executing_tool`, `speaking`, `interrupted`, `error`), live waveform (only when mic active), streaming input, PTT, stop/interrupt, voice toggle, approval inbox drawer.
- **System Overview (`/`):** Real CPU/RAM (`psutil`), GPU/Apple Silicon note, Ollama status, active model, OpenJarvis/DevOS/Voice health, active tasks.
- **Agent Center (`/agents`):** Built-in + custom OpenJarvis agents, status, active executions, progress, traces, errors/retries.
- **Conversation Center (`/assistant`):** Persistent threads, streaming markdown + code blocks (copy), regenerate, tool traces, model/routing metadata, voice playback.
- **MCP Control Center (`/integrations` or `/mcp`):** Configured servers, connection status, discovered tools, permission tiers, recent executions, failure diagnostics.
- **Model Center (`/usage` upgraded → Models & Usage):** Installed Ollama/OpenJarvis models, active loaded model, fast/standard/reasoning tier selector, context limits, latency, DB budgets.
- **Settings (`/settings`):** Voice, audio devices, wake word, TTS engine, model routing, MCP status, privacy, permissions, theme, feature flags — wired to real backend settings.

### Verification
- `npm run build` clean, `npm run lint` clean, browser inspection across all pages, reduced-motion check.

---

## Phase 6 — Reliability, Security & Profiling

- End-to-end mocked integration tests covering service outages (OpenJarvis down, Ollama down, voice down), SSE reconnection, cancellation, auth/RBAC, approval gates, secret redaction, rate limits, timeouts.
- Optional live smoke script (`scripts/verify_live_jarvis.sh`) gated behind `DEVOS_LIVE=1`.
- Memory & latency check on M4 16 GB (verify single Ollama process, no duplicate loaded models).
- Run full backend suite (`devos_test`) + frontend production build.

---

## Phase 7 — Documentation & Delivery

- Update `README.md`, `docs/ARCHITECTURE.md`, `docs/ASSISTANT.md`, `docs/JARVIS_ROADMAP.md`, `.env.example`.
- Document startup/shutdown (`scripts/devos up|down|status`), isolated venv creation, Ollama model recommendations for 16 GB M4, and troubleshooting.
- Produce `docs/JARVIS_IMPLEMENTATION_REPORT.md` with exact test counts, clearly distinguishing mocked tests from live runtime validation.

---

## Migration Strategy

- **Phases 1–4:** **Zero** destructive migrations. Reuse existing `conversations`, `conversation_messages`, `memory_entries`, `usage_events`, `system_events`, `ai_budget_limits`, `ai_budget_reservations`, `voice_sessions`, `voice_turns`.
- **Optional additive migration (`014_jarvis_settings`)** only if Phase 2/5 requires persisted user-level feature flags/routing preferences beyond `extra_data` / `ai_budget_limits`.

---

## Rev 2 — Missing Integration Contracts (Must Be Specified Before Enabling Live Services)

| ID | Contract | Parties | Required Specification |
|---|---|---|---|
| **C1** | Tool approval & callback | DevOS ↔ OpenJarvis | How OpenJarvis pauses an agent turn on a `requires_approval` tool, requests DevOS approval (with `trace_id`, `tool_name`, `arguments`, `risk`), and resumes or denies; remove `tools: ["*"]` wildcard on `orchestrator_agent`. |
| **C2** | Scoped DevOS internal tools | OpenJarvis → DevOS | Internal HTTP or MCP adapter endpoints for `devos_health`, `devos_memory_search`, `devos_memory_propose`, `devos_telemetry`, `devos_models` using a dedicated scoped service token (never direct Postgres access). |
| **C3** | OpenJarvis WS → SSE relay | OpenJarvis → DevOS | Background task subscribing to `WS /v1/agents/events` using subprotocols `openjarvis.auth.v1` + `openjarvis.key.b64url.<key>`, exponential backoff, event-type mapping, and correlation IDs into `/api/v1/jarvis/stream`. |
| **C4** | Model registry & pricing sync | Ollama / OpenJarvis → DevOS | TTL-cached discovery (`~15–30s`) syncing Ollama `/api/tags` + `/api/show` (`context_window`) into `ModelRegistry` via `build_local_model_spec()` **only** for exact Ollama-confirmed IDs (D15). |
| **C5** | Voice single-entry & session binding | `isair/jarvis` ↔ DevOS | Canonical single execution path (D14), automatic `conversation_id` lookup/creation per `session_id`, `client_request_id` idempotency, and explicit lifecycle/hook for `services/voice_bridge/bridge.py`. |
| **C6** | Cancellation propagation | UI / Voice → DevOS → OpenJarvis → Ollama | Register cancel tokens (`JarvisEventHub` + Redis `devos:cancel:<id>`) on every active stream/agent call; abort upstream HTTP stream and agent run on `POST /api/v1/voice/interrupt` or client disconnect. |
| **C7** | SSE auth & replay | Frontend → DevOS | Authenticated `EventSource` (`HttpOnly; SameSite=Lax` cookie or short-lived SSE ticket, never global `?access_token=`); pass `Last-Event-ID` / `?after=` on manual reconnect to avoid missed events. |
| **C8** | Custom agent manifest & loading | `packages/devos-agents` ↔ OpenJarvis & DevOS | Shared declarative manifest (JSON/YAML) read by both DevOS UI and `devos-agents`; explicit `scripts/openjarvis` bootstrap calling `register_all_agents()` without relying on unpinned private `_stubs`. |
| **C9** | Cross-process event bus | Worker / API replicas ↔ DevOS SSE | Redis Pub/Sub channel bridging `app.workers.runner` and `JarvisEventHub` so execution and assistant events stay consistent across processes. |
| **C10** | Upstream config schema verification | `config/openjarvis/*`, `config/voicejarvis/*` | Validate `config.toml` (resolve conflicting `[server] agent` vs `[agent] default_agent`), `mcp_servers.json` (`{"servers": [...]}` vs `{"mcpServers": {...}}`), OpenJarvis `/v1/memory` write-disable, and `isair/jarvis` memory-write-disable + Flask port against installed pinned versions. |
| **C11** | Persisted runtime routing overrides | DevOS API ↔ Postgres | Persist `TierRoutingConfig` in DB (additive migration `014` or settings table) instead of module-level `_runtime_tier_overrides` so overrides survive restarts and multi-worker deployments. |

---

## Rev 2 — Prioritized Remediation & Implementation Checklist

### P0 — Security, Safety & Correctness Blockers (Must Complete Before Enabling Live Runtimes)

- [x] **P0-1. Lock down network bindings & auth defaults (D11)**
  - Change default `API_HOST` to `127.0.0.1` in `config.py` and `.env.example`; bind `docker-compose.yml` ports to `127.0.0.1:`.
  - Add startup guard rejecting default `DEVOS_SECRET_KEY` when `DEVOS_ENV != "development"` or `DEVOS_AUTH_REQUIRED=true`.
  - Require non-empty `OPENJARVIS_API_KEY` when `OPENJARVIS_ENABLED=true`.
  - Reject `?access_token=` on all non-`/stream` paths in `auth.py`.
  - Add `http://127.0.0.1:3100` to default `API_CORS_ORIGINS`.
  - *Acceptance criteria:* Unit tests confirm (a) startup raises on default secret with `DEVOS_AUTH_REQUIRED=true`, (b) `OPENJARVIS_ENABLED=true` without key fails validation, (c) `GET /api/v1/projects?access_token=...` returns `401`, (d) `docker-compose.yml` has zero bare `0.0.0.0` port mappings.

- [x] **P0-2. Fix `scripts/devos up` port collision & Docker topology (D12)**
  - Change `scripts/devos up` to start `postgres redis` only; add `up-all` for full stack.
  - Parameterize `REDIS_PORT` and `WEB_PORT` in `docker-compose.yml`; derive `OPENJARVIS_BASE_URL` from `OPENJARVIS_HOST`/`OPENJARVIS_PORT` unless explicitly set.
  - Replace `parents[4]` in `tool_policy.py` with configurable `OPENJARVIS_MCP_CONFIG_PATH` (defaulting to repo-relative path).
  - *Acceptance criteria:* Running `scripts/devos up && scripts/devos api && scripts/devos web` succeeds with zero port conflicts on `8100`/`3100`; `read_mcp_server_config()` works from inside `/app` with `OPENJARVIS_MCP_CONFIG_PATH` set.

- [x] **P0-3. Wire `/api/v1/compat/v1/chat/completions` through `AssistantService` (D4, D14, C5)**
  - Route completions through `AssistantService` (with `ContextAssembler`, `HybridIntentRouter`, and `conversations` persistence) instead of calling `ModelRouter` directly.
  - Bound request/message sizes (`max_length`), sanitize upstream error strings (no raw `str(exc)` leakage), and handle or explicitly reject `payload.tools` with `422` until tool-calling passthrough is supported.
  - *Acceptance criteria:* Integration test sends a non-streaming and streaming request to `/api/v1/compat/v1/chat/completions` and verifies rows are persisted in `conversations`/`conversation_messages`, oversized payloads return `422`, and upstream errors return generic safe messages.

- [x] **P0-4. Enforce feature flags & eliminate false-safety defaults (D16)**
  - Enforce `DESKTOP_ACTIONS_ENABLED` (gating/aliasing `COMPUTER_INTEGRATION_ENABLED`) and `AUTONOMOUS_EXECUTION_ENABLED` (gating `AUTONOMOUS_APPLY_WRITES` and autonomous execution routes).
  - *Acceptance criteria:* Tests prove autonomous write/execution and desktop actions are rejected with `403`/`503` when their flags are `false`, regardless of legacy `AUTONOMOUS_APPLY_WRITES`.

- [x] **P0-5. Enforce tool permissions & remove wildcard/regex bypass (C1, D16)**
  - Replace name-regex-only `tool_policy.py` with an explicit allow-list/manifest mapped to DevOS `ToolRisk`; reclassify `fetch` as `external_side_effect` (operator + approval).
  - Call `can_execute_tool()` on every tool/agent execution path; remove `tools: ["*"]` from `orchestrator_agent`.
  - Keep OpenJarvis MCP write/external tools disabled until the pause/approve/resume callback (C1) is implemented.
  - *Acceptance criteria:* Unit tests confirm `viewer` cannot execute `fetch` or unknown tools, unknown tools default to approval-required, `shell`/`bash`/`exec` are unconditionally blocked, and `can_execute_tool()` is covered by an execution-path test.

- [x] **P0-6. Scope SSE stream visibility & fix frontend SSE auth/replay (C7, D16)**
  - Do not broadcast raw `voice.transcription_completed` or operator-private payloads to `viewer` or cross-user subscribers on `/api/v1/jarvis/stream`.
  - Support authenticated `EventSource` (`HttpOnly; SameSite=Lax` cookie or short-lived SSE ticket) in `api.jarvis.streamUrl()` and `useJarvisStream`.
  - Track `lastEventId` in `useJarvisStream` and pass `?after=<id>` on reconnect.
  - *Acceptance criteria:* With `DEVOS_AUTH_REQUIRED=true`, authenticated browser connects to `/api/v1/jarvis/stream` with `200`, reconnect replays missed events without duplicates, and a `viewer` subscriber does not receive an operator's transcript event.

- [x] **P0-7. Fail-closed `is_local` pricing & wire `build_local_model_spec()` (D10, D15, C4)**
  - Set `is_local=True` **only** when the exact model ID is present in Ollama `GET /api/tags` (not on `owned_by in (None, "", "openjarvis")`).
  - Register confirmed local models into `ModelRegistry` with `build_local_model_spec()` and real `context_window` (from `/api/show`, capped for 16 GB RAM).
  - *Acceptance criteria:* Test with a mocked OpenJarvis cloud model (`owned_by="openjarvis"`, absent from Ollama `/api/tags`) confirms `pricing_unknown=True` (conservative cap applied); test with an Ollama-confirmed model confirms `pricing_source="local_ollama_zero_marginal"` (`$0.00`).

### P1 — Core Runtime Contracts & Performance (Required for Reliable Local Inference)

- [ ] **P1-1. Wire cancellation propagation end-to-end (C6)**
  - Call `register_cancel_token()` / `clear_cancel_token()` (and check Redis `devos:cancel:<id>`) in `compat.py`, `assistant.py` streaming, and `jarvis_agents.py` `message_jarvis_agent`.
  - Ensure `voice_bridge.py` resets orb state on `dispatch_transcript` exceptions (`try/finally` → `ERROR`/`IDLE`).
  - *Acceptance criteria:* Calling `POST /api/v1/voice/interrupt` during an in-flight mocked stream returns `cancelled_count >= 1`, cancels the upstream coroutine, releases the budget reservation, and never leaves the orb stuck in `REASONING`.

- [ ] **P1-2. Wire TTL-cached dynamic model discovery & unify tier aliases (C4)**
  - Add a short TTL cache (e.g. 15–30s) to `discover_models()` and pass the discovered catalog into `resolve_tier_model()` in both `compat.py` and `jarvis_models.py` (replacing `[]`).
  - Apply `fast→economy` / `reasoning→strong` tier aliasing in `ModelRouter.complete()` (matching `complete_stream()`), and forward `max_output_tokens` and `temperature` to `OpenJarvisProvider`.
  - *Acceptance criteria:* Routing with blank `JARVIS_TIER_*_MODEL` selects an actual discovered Ollama model; repeated `/models` calls within TTL issue only 1 upstream discovery batch; `max_output_tokens` reaches `OpenJarvisClient.chat_completions*`.

- [ ] **P1-3. Single-model residency & streaming accounting (D13)**
  - Document and set `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_KEEP_ALIVE=10m`, and `OLLAMA_MODELS=/Volumes/<drive>/ollama-models`.
  - Default `JARVIS_LLM_INTENT=false` (or use the same single active model) for local-only 16 GB setups to avoid load/unload thrashing.
  - Request `stream_options: {"include_usage": true}` on streaming completions when supported, falling back to char estimate; commit reservations in a fresh/safe session on `CancelledError`.
  - *Acceptance criteria:* Live check on Ollama with `ollama ps` shows at most 1 loaded model across consecutive intent + chat turns; cancelled stream cleanly reconciles `ai_budget_reservations`.

- [ ] **P1-4. Parallel health probes & pooled HTTP clients**
  - Reuse a shared `httpx.AsyncClient` lifecycle (initialized/closed in FastAPI `lifespan`) inside `OpenJarvisClient` and `OllamaHealthClient`.
  - Run DB, Redis, OpenJarvis, and Ollama probes concurrently via `asyncio.gather()` in `collect_runtime_health()`; prime `psutil.cpu_percent(interval=None)` once at startup so the first call doesn't report `0.0%`.
  - *Acceptance criteria:* Simulated 2s timeout on all 4 probes finishes in `~2.2s` (not `~8s`); no `httpx.AsyncClient` is constructed per request.

- [ ] **P1-5. Voice single-entry contract & session binding (D14, C5)**
  - Auto-bind/create a `conversation_id` per `session_id` when `/api/v1/voice/events` dispatches transcripts, or run `/voice/events` in telemetry-only mode when paired with `/compat/v1`. Add `client_request_id` deduplication.
  - *Acceptance criteria:* Posting `voice.transcription_completed` without `conversation_id` (in dispatch mode) creates a conversation and persists the turn; replaying the same `client_request_id` is idempotent.

- [ ] **P1-6. Rate limiting on compat/agent/voice endpoints**
  - Add per-principal/IP rate limiting on `/api/v1/compat/v1/*`, `/api/v1/jarvis/agents/*/message`, and `/api/v1/voice/events`.
  - *Acceptance criteria:* Exceeding the configured threshold returns `429 Too Many Requests` in mocked tests.

### P2 — OpenJarvis Live Integration & Multi-Process Hardening

- [ ] **P2-1. Pin upstream versions & validate config schemas (C10)**
  - Pin exact `openjarvis==<ver>` tag in `scripts/openjarvis` and commit/tag SHA for `isair/jarvis` in `scripts/voicejarvis`.
  - Verify `config.toml.example` (reconcile `[server] agent` vs `[agent] default_agent`) and `mcp_servers.json.example` against installed OpenJarvis; verify OpenJarvis `/v1/memory` and `isair/jarvis` local memory write-disable flags; audit `isair/jarvis` Flask port (must not bind `:5000`).
  - *Acceptance criteria:* `scripts/openjarvis serve` starts cleanly against the pinned version with zero config warnings; `lsof` confirms no `:5000` conflict.

- [ ] **P2-2. Register `devos-agents` via shared manifest (C8)**
  - Extract a single agent manifest JSON shared between `packages/devos-agents` and `apps/api` (replacing duplicated `CUSTOM_AGENT_BLUEPRINTS`).
  - Import and invoke `register_all_agents()` in `scripts/openjarvis` (or via OpenJarvis plugin entry point); replace private `openjarvis.agents._stubs` import if a public base exists in the pinned release; constrain `packages/devos-agents` `requires-python = ">=3.11,<3.14"`.
  - *Acceptance criteria:* `GET /api/v1/jarvis/agents` reports all 7 custom agents with `live: true` against a running OpenJarvis instance.

- [ ] **P2-3. Implement scoped DevOS internal tool adapter (C2)**
  - Expose minimal, scoped endpoints (or a local stdio/HTTP MCP server) for `devos_health`, `devos_memory_search`, `devos_memory_propose`, `devos_telemetry`, `devos_models` using a scoped service token.
  - *Acceptance criteria:* `memory_agent` can search approved memory and submit a *pending* (unapproved) memory proposal, and cannot read another user's private project memory or directly query Postgres.

- [ ] **P2-4. Implement OpenJarvis `WS /v1/agents/events` relay & Redis Pub/Sub hub (C3, C9)**
  - Add `websockets` explicitly to `apps/api/pyproject.toml`.
  - Start a supervised `lifespan` task relaying OpenJarvis `WS /v1/agents/events` into `JarvisEventHub` (with subprotocol auth + backoff) and bridging Redis Pub/Sub for `app.workers.runner` and multi-worker API deployments.
  - *Acceptance criteria:* Mocked OpenJarvis WebSocket event arrives at `/api/v1/jarvis/stream` within `<250ms` and survives a simulated upstream restart.

- [ ] **P2-5. Persist `TierRoutingConfig` & consolidate duplicate catalogs (C11, D16)**
  - Persist tier overrides in Postgres (migration `014_jarvis_settings` or existing settings store) instead of in-memory `_runtime_tier_overrides`.
  - Unify `GET /api/v1/ai/routing*` and `/api/v1/jarvis/models/routing` so one source of truth governs routing; avoid storing plaintext `llm_api_key` in `config/voicejarvis/config.json` (inject via env var or keychain in `scripts/voicejarvis`).
  - *Acceptance criteria:* `PUT /api/v1/jarvis/models/routing` survives an API restart.

### P3 — Consolidation, Local Embeddings & Polish

- [ ] **P3-1. Local Ollama embedding provider**
  - Add an Ollama/OpenJarvis embedding adapter when `OPENAI_API_KEY` is unset so semantic memory works offline instead of silently falling back to keyword-only search.
  - *Acceptance criteria:* Memory search returns semantic matches with `OPENAI_API_KEY` unset and a small local embedding model (e.g. `nomic-embed-text`) available.

- [ ] **P3-2. Consolidate overlapping voice & health endpoints**
  - Document clear ownership between `/api/v1/voice/sessions/*` (PTT) and `/api/v1/voice/{heartbeat,events,interrupt}` (desktop bridge), sharing one interruption/cancellation service.
  - Have `GET /api/v1/jarvis/health` reuse `health.py`'s DB/Redis probe helpers and keep `/health/ready` as the canonical lightweight probe.
  - *Acceptance criteria:* Single shared cancellation helper used by both PTT and desktop bridge; zero duplicate DB/Redis probe logic.

- [ ] **P3-3. Clean up `scripts/devos status` & CI hygiene**
  - Parse ports dynamically from `OLLAMA_HOST` and `REDIS_URL` in `scripts/devos status`.
  - Update `docs/JARVIS_IMPLEMENTATION_REPORT.md` to reflect Rev 2, Ollama `0.40.21` status, and final test counts after Docker-backed `devos_test` runs.
  - Add a CI check ensuring `isair/jarvis` (non-commercial) is never imported or packaged inside `apps/` or `packages/`.
  - *Acceptance criteria:* `scripts/devos status` reflects custom `OLLAMA_HOST`/`REDIS_URL` ports; CI check passes cleanly.

---

## Runtime Rollout Gate (External Drive + Live Verification)

1. Mount external drive, start Docker (`scripts/devos up` → `postgres` + `redis` only once P0-2 lands), run `scripts/devos migrate && scripts/devos test` (verify full `169+` DB-backed suite + new P0/P1 tests pass).
2. Configure `OLLAMA_MODELS=/Volumes/<drive>/ollama-models`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_KEEP_ALIVE=10m`, restart Ollama, and pull 1 small fast model + 1 standard model.
3. Install pinned OpenJarvis into `.envs/openjarvis` (Python 3.12), set `OPENJARVIS_API_KEY` and `OPENJARVIS_ENABLED=true`, and run `DEVOS_LIVE=1 scripts/verify_live_jarvis.sh`.
4. Only after P0–P2 pass, optionally enable `isair/jarvis` (`VOICE_DAEMON_ENABLED=true`, personal/non-commercial use only, `mlx-whisper` + `piper-tts`, `DESKTOP_ACTIONS_ENABLED=false`).
