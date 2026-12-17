# DevOS JARVIS — Phased Integration Plan

**Date:** 2026-12-17  
**Companion:** [JARVIS_ARCHITECTURE.md](JARVIS_ARCHITECTURE.md) · [JARVIS_DECISIONS.md](JARVIS_DECISIONS.md)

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
  - API routes (`GET /api/v1/jarvis/agents`, `POST /api/v1/jarvis/agents/{id}/run`, `GET /api/v1/jarvis/mcp/tools`, `GET /api/v1/jarvis/traces`, `GET /api/v1/jarvis/traces/{id}`).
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
