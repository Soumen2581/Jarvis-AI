# DEVOS → J.A.R.V.I.S. — Phase 2 Integration Audit

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Audited Commit:** `a486c19` (clean working tree prior to audit)
- **Host Hardware:** Apple MacBook Air M4, 16 GB unified memory, macOS (`Darwin arm64`), 228 GiB NVMe (`15 GiB` free / `93%` used on `/System/Volumes/Data`)

---

## 1. Executive Summary

> **Direct answer:** You have a **polished, genuinely wired, honest interface and a solid, test-verified backend integration architecture** — **not** yet a turnkey, usable personal AI assistant on this machine. The code plumbing is real (zero mock telemetry, zero fake agent execution), and the Next.js UI, FastAPI control plane, SSE stream, and Ollama daemon are running cleanly. However, **five external runtime dependencies are currently absent or stopped**, blocking end-to-end conversations, orchestration, MCP tools, persistence, and voice:
>
> 1. **PostgreSQL (`:5432`) & Redis (`:6379`) are offline** (Docker images live on an unmounted external drive) → conversations, overview stats, memory, and `/api/v1/compat/v1/chat/completions` return `HTTP 503`.
> 2. **OpenJarvis (`:8000`) is not installed** (`.envs/openjarvis` absent, `openjarvis` not in `PATH`, `OPENJARVIS_ENABLED=false`, Python 3.12 not yet installed while API venv uses Python `3.14.0`).
> 3. **Zero Ollama models are pulled** (`ollama list` is empty; daemon is healthy on `127.0.0.1:11434`, disk is `93%` full with `15 GiB` free).
> 4. **MCP is unconfigured** (`config/openjarvis/mcp_servers.json` and `config.toml` do not exist; only `.example` templates exist).
> 5. **Voice STT/TTS & desktop daemon are disabled** (`stt_provider: "disabled"`, `tts_provider: "disabled"`, `.envs/voicejarvis` absent, `VOICE_DAEMON_ENABLED=false`).

### Classification Key

- **VERIFIED** — demonstrated by working code, live probes, and/or passing tests.
- **PARTIAL** — implemented in code, but incomplete or blocked by missing runtime/configuration.
- **PLACEHOLDER** — UI or code exists without real underlying functionality.
- **BROKEN** — implementation exists and fails under current execution.
- **MISSING** — not implemented.

---

## 2. Architecture Actually Present (Verified Live)

| Service | Expected Port | Live Status (`lsof`) | Process / Runtime |
| --- | --- | --- | --- |
| **Next.js Web (`apps/web`)** | `3100` | **LISTENING** (`*:3100`) | `next-server v16.4.6`, PID `55696`, `99.5 MB` RSS, `0.0%` CPU |
| **DevOS FastAPI (`apps/api`)** | `8100` | **LISTENING** (`127.0.0.1:8100`) | `uvicorn` (Python `3.14.0`), PID `53067`, `69.2 MB` RSS, `0.1%` CPU |
| **Ollama** | `11434` | **LISTENING** (`127.0.0.1:11434`) | Homebrew `ollama`, PID `42416`, `12.6 MB` RSS, `0.0%` CPU, `0` models |
| **OpenJarvis** | `8000` | **NOT LISTENING** | Not installed (`.envs/` does not exist; `OPENJARVIS_ENABLED=false`) |
| **PostgreSQL** | `5432` | **NOT LISTENING** | Docker offline (external drive unmounted) |
| **Redis** | `6379` | **NOT LISTENING** | Docker offline (external drive unmounted) |
| **`isair/jarvis` Voice Daemon** | local process | **NOT RUNNING** | Not installed (`.envs/voicejarvis` absent; `VOICE_DAEMON_ENABLED=false`) |

**Boundary check:**
- Browser communicates strictly with `http://127.0.0.1:8100` (DevOS API) and never directly with OpenJarvis (`:8000`) or Ollama (`:11434`). **VERIFIED**
- Single Ollama daemon, zero duplicate inference runtimes, zero duplicate MCP connections. **VERIFIED**

---

## 3. End-to-End User Journey Audit

| # | Stage | Status | Source Code / Endpoint / Evidence |
| --- | --- | --- | --- |
| 1 | Landing page (`/`) → Initialize JARVIS | **VERIFIED** | `apps/web/src/app/page.tsx`, `components/jarvis-landing.tsx`. Fetches `api.jarvis.health()` + `api.jarvis.models()` server-side; hero button links to `/app?boot=1`. |
| 2 | Boot sequence → real service diagnostics | **VERIFIED** | `components/jarvis-boot-sequence.tsx` (portaled to `document.body`). Runs real `Promise.allSettled([health, agents, mcp])`, renders `[OK]`/`[--]`/`[ER]` honestly, persists `jarvis.boot.completed` in `localStorage`. |
| 3 | Command Center (`/app`) → send a message | **PARTIAL** | `components/command-overview.tsx` routes to `/assistant?prompt=...`. `AssistantConsole` renders and submits via `api.assistant.*`, but returns `HTTP 503` while Postgres/Redis are offline. |
| 4 | Message → DevOS API → OpenJarvis | **PARTIAL** | Code is wired (`apps/api/app/ai/router.py` → `OpenJarvisProvider` → `OpenJarvisClient`; `apps/api/app/api/v1/compat.py` → `AssistantService`), verified in unit/integration tests. Blocked live because OpenJarvis is disabled/uninstalled and Postgres is offline. |
| 5 | OpenJarvis → agent selection & orchestration | **PARTIAL** | `packages/devos-agents/src/devos_agents/{agents.py,base.py,registry.py,manifest.json}` defines 7 real custom agents (`AssistantAgent`, `ReasoningAgent`, etc.) with `scripts/openjarvis serve` auto-registering them. `GET /api/v1/jarvis/agents` returns all 7 as `registered_blueprint` (`live: false`). Live invocation/handoff is untested because OpenJarvis is not installed. |
| 6 | Agent → MCP tool discovery & execution | **PARTIAL** | `GET /api/v1/jarvis/mcp` and `apps/api/app/services/tool_policy.py` (4-level fail-closed allow-list) are implemented and unit-tested. `config/openjarvis/mcp_servers.json` does not exist; `0` servers and `0` tools live. |
| 7 | Model routing → Ollama / provider | **PARTIAL** | `POST /api/v1/jarvis/models/classify` works live (`"Refactor the auth middleware..."` → `standard`, score `0.5`, `resolved_model: null`). `GET /api/v1/jarvis/models` probes Ollama live (`2.75 ms`). Cannot execute inference because `0` models are installed. |
| 8 | Response → streaming UI | **PARTIAL** | `OpenJarvisProvider` streaming + `stream_options.include_usage` + `compat.py` SSE + `AssistantConsole` streaming are implemented and covered by unit tests. Blocked end-to-end without DB + OpenJarvis/model. |
| 9 | Runtime events → orbital core & topology | **PARTIAL** | `GET /api/v1/jarvis/stream` streams SSE with CORS `allow-credentials: true` and `Last-Event-ID` replay (`apps/web/src/lib/use-jarvis-stream.ts`). OpenJarvis WS relay (`openjarvis_ws_relay.py`) maps events to `agent.*` SSE events and `AgentNetwork`. **Gaps:** see Section 4 below (snapshot mismatch & missing chat emissions). |
| 10 | Conversation → persistence & retrieval | **PARTIAL** | SQLAlchemy models, migrations, and `/api/v1/assistant/conversations` exist and return graceful `HTTP 503` when DB is down. Cannot persist live until PostgreSQL & Redis are started. |

---

## 4. Orbital Core State Audit (All 10 States)

Inspected across `apps/api/app/` (`system_health.py`, `realtime_hub.py`, `jarvis_agents.py`, `jarvis_voice.py`, `voice_bridge.py`, `openjarvis_ws_relay.py`) and `apps/web/src/components/jarvis-orb.tsx`.

| State | Backend Emitter | Frontend Rendering | Status |
| --- | --- | --- | --- |
| `offline` | `system_health.py:303,309` | `JarvisOrb` (paused) | **VERIFIED** (computed on `/health`, not pushed by `realtime_hub` snapshot — see defect below) |
| `initializing` | **None** (never emitted by backend) | Used only as frontend default, hero, and boot dialog | **PARTIAL** (frontend-only state) |
| `idle` | `realtime_hub.py:60` (default), `jarvis_agents.py:257`, `openjarvis_ws_relay.py:22,24`, `voice_bridge.py` | `Standby` | **VERIFIED** |
| `listening` | `voice_bridge.py:31,32` (`voice.listening`, `voice.wake_detected`) | `Listening` + `AudioWaveform` | **PARTIAL** (requires `VOICE_DAEMON_ENABLED=true`; browser `VoiceConsole` does not emit it) |
| `processing` | `voice_bridge.py:33,34` (`voice.transcription_*`) | `Processing` | **PARTIAL** (voice bridge only; ordinary chat does not emit it) |
| `reasoning` | `jarvis_agents.py:227`, `openjarvis_ws_relay.py:17,20,21`, `voice_bridge.py:35,126` | `Reasoning` | **PARTIAL** (agent/WS/voice only; ordinary chat does not emit it) |
| `executing_tool` | `openjarvis_ws_relay.py:19` (`tool_call_start`) | `Executing` | **PARTIAL** (requires live OpenJarvis WS relay) |
| `speaking` | `voice_bridge.py:36` (`assistant.speaking`) | `Speaking` + `AudioWaveform` | **PARTIAL** (voice bridge only; browser `<audio>` playback does not emit it) |
| `interrupted` | `jarvis_agents.py:250`, `jarvis_voice.py:124`, `voice_bridge.py:37` | `Interrupted` | **VERIFIED** (code + tests) |
| `error` | `system_health.py:306`, `jarvis_agents.py:261`, `openjarvis_ws_relay.py:25-27`, `voice_bridge.py:38,130` | `Error` | **VERIFIED** (code + tests) |

### Key Orbital Core Findings
1. **SSE snapshot vs `/health` mismatch (`PARTIAL` / minor UX defect):** `RealtimeHub.__init__` (`apps/api/app/services/realtime_hub.py:60`) initializes `self.orb_state = AssistantOrbState.IDLE`. When `GET /api/v1/jarvis/stream` connects while Postgres/Redis are offline and OpenJarvis is disabled, its first frame is `{"state": "idle", "snapshot": true}` even though `GET /api/v1/jarvis/health` reports `"orb_state": "offline"`. As a result, the main orb on `/app` (which cross-checks `health.orb_state`) shows `OFFLINE`, while the right-hand `Live Context` panel (which reads only `useJarvisStream()`) displays `Standby`.
2. **Ordinary chat does not drive the orb (`MISSING`):** `AssistantService` does not call `get_event_hub().set_orb_state(...)` during text chat turns or streaming.
3. **`INITIALIZING` is never emitted by the backend (`PARTIAL`):** `main.py` lifespan never sets `INITIALIZING` before startup completes.

---

## 5. OpenJarvis & MCP Audit

- **OpenJarvis binary/service:** **MISSING** on host (`.envs/openjarvis` absent; `openjarvis` not on `PATH`). Note that `apps/api/.venv` runs **Python `3.14.0`**, while OpenJarvis and `packages/devos-agents` require `>=3.11,<3.14` (`python3.12` is not currently installed; `uv` is installed at `/Users/brainwavez/.local/bin/uv` and can install Python 3.12 via `uv venv --python 3.12 .envs/openjarvis`).
- **Config files:** **MISSING** (`config/openjarvis/config.toml` and `mcp_servers.json` are absent; only `.example` files exist).
- **Adapter & client code (`apps/api/app/integrations/openjarvis.py`):** **VERIFIED** (unit/integration tested for chat completions, streaming with `include_usage`, cancellation, pooled `httpx.AsyncClient`, WS relay mapping).
- **MCP policy (`apps/api/app/services/tool_policy.py`):** **VERIFIED** (fail-closed 4-level risk classification, `requested_tools`/`approved_tools` enforcement).
- **Live tool invocation, handoffs, retries, timeouts:** **PARTIAL** — implemented in code and mocked tests, unverified against a live OpenJarvis server.

---

## 6. Voice Functionality Audit

Inspected `GET /api/v1/voice/status`, `apps/web/src/components/voice-console.tsx`, `apps/api/app/api/v1/jarvis_voice.py`, `apps/api/app/services/voice_bridge.py`, and `scripts/voicejarvis`.

Live `/api/v1/voice/status`: `voice_enabled: true`, `stt_provider: "disabled"`, `stt_configured: false`, `tts_provider: "disabled"`, `tts_configured: false`, `always_on_listening: false`, `voice_identity_auth: false`.

| Capability | Status | Evidence |
| --- | --- | --- |
| Browser microphone access (push-to-talk) | **VERIFIED** (code) | `voice-console.tsx:97` (`navigator.mediaDevices.getUserMedia` + `MediaRecorder`). |
| Wake-word detection | **MISSING** (browser) / **PARTIAL** (daemon) | Always-on is disabled; `wake_word_enabled=false`; `isair/jarvis` not installed. |
| Voice activity detection (VAD) | **MISSING** (browser) / **PARTIAL** (daemon) | Browser is manual start/stop push-to-talk. |
| Whisper / STT transcription | **PARTIAL** | Endpoint `/api/v1/voice/sessions/{id}/transcribe` exists, but `stt_provider` is `"disabled"`. |
| User interruption | **VERIFIED** | `voice-console.tsx:170` calls `api.voice.interrupt(s.id)`; `POST /api/v1/voice/interrupt` wired to `cancel_event`. |
| TTS response generation | **PARTIAL** | Backend hooks exist, but `tts_provider` is `"disabled"`. |
| Audio playback | **VERIFIED** (code) | `voice-console.tsx:188` plays base64 `audio/wav` or `audio/mpeg` via `new Audio(...)`. |
| Audio input/output device selection | **MISSING** | No `enumerateDevices()` or `deviceId` selector in `voice-console.tsx`. |
| Real-time mic waveform (`AnalyserNode`) | **MISSING** | `VoiceConsole` does not measure mic RMS or publish `audio_level` to `useJarvisStream`. |
| Error handling & track cleanup | **VERIFIED** | `stopTracks()` stops all `MediaStreamTrack`s on stop/cancel/error. |
| Desktop daemon (`isair/jarvis`) | **MISSING** (not installed) | `.envs/voicejarvis` absent; `VOICE_DAEMON_ENABLED=false`; non-commercial license; macOS 26+ dictation caveat documented. |

*(Fixed during audit: replaced 2 remaining light-mode classes `bg-rose-50 text-rose-800` and `bg-amber-50 text-amber-950` in `voice-console.tsx` with dark-mode equivalents.)*

---

## 7. Security Audit

| Control | Status | Evidence |
| --- | --- | --- |
| Auth & Authorization | **PARTIAL** | `DEVOS_AUTH_REQUIRED` defaults to `False` (`apps/api/app/core/config.py:34`). Live probe confirmed `GET /api/v1/jarvis/internal/health` returned **`HTTP 200`** unauthenticated (dev fallback operator) and `POST /api/v1/jarvis/agents/assistant_agent/message` passed auth to reach `HTTP 503`. `validate_security_settings()` enforces secrets when `DEVOS_AUTH_REQUIRED=true` or non-dev env. |
| Localhost / network exposure | **PARTIAL (HIGH)** | Root `.env` contains **`API_HOST=0.0.0.0`** (overriding the P0 `127.0.0.1` default in `config.py`), and `API_CORS_ORIGINS=http://localhost:3100` (omits `http://127.0.0.1:3100`). Currently safe *only* because `uvicorn` was launched with `--host 127.0.0.1`. `next-server` listens on `*:3100`. |
| MCP tool permissions & approvals | **VERIFIED** | Fail-closed allow-list (`tool_policy.py`), 4-level risk classes, `requested_tools`/`approved_tools` checks, chat text never authorizes execution. |
| Destructive / autonomous / desktop flags | **VERIFIED** | Live `/api/v1/jarvis/flags`: `desktop_actions_enabled: false`, `autonomous_execution_enabled: false`, `wake_word_enabled: false`, `voice_daemon_enabled: false`. |
| Secret redaction & storage | **VERIFIED** | Secrets stored via `.env` / env vars; zero secrets hardcoded in frontend or API responses. |
| SSE scoping & replay | **VERIFIED** | `realtime_hub.py` restricts `voice.transcription_*` and `voice.error` to `operator` role; `POST /api/v1/auth/sse-ticket` exists. *(Note: `use-jarvis-stream.ts` relies on `withCredentials: true` cookies rather than exchanging an SSE ticket yet — acceptable for same-site cookies, worth enabling when `DEVOS_AUTH_REQUIRED=true` with bearer tokens.)* |
| Rate limiting | **VERIFIED** | `apps/api/app/core/rate_limit.py` wired to compat, agent message, and voice events (`429` + `Retry-After`). |
| Conversation & memory isolation | **VERIFIED** (code) | Internal memory search returns strictly `APPROVED`; propose creates strictly unapproved/pending. |
| Audit logging | **PARTIAL** | Backend structured logging and execution history exist; end-to-end DB audit trail inactive while Postgres is offline. |

**Immediate security action (not auto-edited because `.env` is user-owned):**
- Change `API_HOST=127.0.0.1` in `.env` (and bind `next start -H 127.0.0.1` when exposing on untrusted Wi-Fi).
- Add `http://127.0.0.1:3100` alongside `http://localhost:3100` in `API_CORS_ORIGINS`.
- Set `DEVOS_AUTH_REQUIRED=true` (with strong `JWT_SECRET` / `DEVOS_INTERNAL_TOOL_TOKEN`) before running on any shared network.

---

## 8. Performance Audit (MacBook Air M4, 16 GB Unified Memory)

Measured at idle with API (`8100`), Web (`3100`), and Ollama (`11434`) running (no model loaded):

| Metric | Measured Value | Notes |
| --- | --- | --- |
| **Ollama idle RSS / CPU** | `12.6 MB` / `0.0%` | `ollama` PID `42416`, 0 models loaded |
| **DevOS API idle RSS / CPU** | `69.2 MB` / `0.1%` | `uvicorn` PID `53067` |
| **Next.js Web idle RSS / CPU** | `99.5 MB` / `0.0%` | `next-server` PID `55696` |
| **Total stack idle RSS** | **`~181 MB`** | `1.1%` of 16 GB unified memory |
| **API latency (`/health`)** | `2.1 ms` | `HTTP 200` |
| **API latency (`/jarvis/flags`)** | `1.1 ms` | `HTTP 200` |
| **API latency (`/jarvis/models`)** | `2.8 ms` | `HTTP 200` (cached 20s TTL) |
| **API latency (`/jarvis/mcp`)** | `1.2 ms` | `HTTP 200` |
| **API latency (`/jarvis/traces`)** | `1.0 ms` | `HTTP 200` |
| **Canvas / WebGL count (`/`)** | **`2` canvases** | `1` `Aurora` (`dpr=1`) + `1` `SignalOrb` (rings/grid/CTA are pure SVG/CSS) |
| **Tab-hidden pausing** | **VERIFIED** | `usePageVisible()` pauses `Aurora`, `SignalOrb`, orbital rings, and 30s polling |
| **Memory during inference / TTFT / full latency** | **Not measurable yet** | `0` Ollama models installed; disk is `93%` full (`15 GiB` free) |
| **Residency strategy** | **VERIFIED** (config) | `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_KEEP_ALIVE=10m`, `context_window` capped at `16_384` (default `8_192`) |

---

## 9. Defects Fixed During This Audit

1. **Multi-loop `close_shared_http_clients()` crash (`apps/api/app/integrations/openjarvis.py`):**
   - `test_p1_4_parallel_health_probes_and_shared_pool` failed with `RuntimeError: Event loop is closed` when run after another test file created a pooled client on a closed loop. Guarded `await client.aclose()` against `Event loop is closed` and always clear `_shared_clients`.
2. **Ollama model count pill key mismatch (`apps/web/src/components/command-overview.tsx`):**
   - Backend emits `ollama.metadata.installed_count`, whereas `CommandOverview` checked `installed_models` / `model_count`. Updated to read `installed_count` first.
3. **VoiceConsole dark-mode contrast (`apps/web/src/components/voice-console.tsx`):**
   - Replaced remaining light-mode classes (`bg-rose-50 text-rose-800` and `bg-amber-50 text-amber-950`) on recording and pending-confirmation banners with dark-mode translucent styles.

---

## 10. Test Commands & Actual Results

### Initial Audit Run (Before Fixes)
```bash
cd apps/api && .venv/bin/pytest -q tests/test_jarvis_*.py tests/test_dag.py
```
- Result: `1 failed, 68 passed, 5 errors in 1.58s`
  - `1 failed`: `tests/test_jarvis_p1_p2_integration.py::test_p1_4_parallel_health_probes_and_shared_pool` (`RuntimeError: Event loop is closed` in `close_shared_http_clients()`).
  - `5 errors`: `tests/test_jarvis_extensibility.py` (5 DB-backed tests failing with `OSError: Connect call failed ('127.0.0.1', 5432)` because Postgres is offline).

### Ruff Lint
- JARVIS backend modules (`openjarvis.py`, `openjarvis_provider.py`, `system_health.py`, `realtime_hub.py`, `voice_bridge.py`, `model_routing.py`, `openjarvis_ws_relay.py`, `tool_policy.py`, `rate_limit.py`, `jarvis*.py`, `compat.py`): **`All checks passed!`**
- Full `app/` directory: `93 errors` (all in pre-existing non-JARVIS legacy modules).

### Post-Fix Verification
- Re-run recorded in the accompanying commit/turn output (see `pytest` unit suite excluding offline Postgres, `ruff`, `npm run build`, and `eslint`).

---

## 11. Prioritized Remediation Plan (To Become Fully Usable)

### P0 — Unblock Live End-to-End Operation
1. **Mount external drive & start Postgres/Redis:** `scripts/devos up` (starts only `postgres` and `redis`).
2. **Harden `.env`:** Set `API_HOST=127.0.0.1`, `API_CORS_ORIGINS=http://localhost:3100,http://127.0.0.1:3100`, and `DEVOS_AUTH_REQUIRED=true` (with strong secrets) if using on shared Wi-Fi.
3. **Pull at least one compact Ollama model** (once comfortable with the `15 GiB` free disk headroom): e.g. `ollama pull qwen3.5:0.8b` (~0.6 GB) or `ollama pull gemma4:e2b` (~2–3 GB) to unlock fast/standard local inference and TTFT benchmarking.
4. **Install OpenJarvis into Python 3.12 venv:**
   ```bash
   uv venv --python 3.12 .envs/openjarvis
   uv pip install --python .envs/openjarvis/bin/python "openjarvis[server]"
   uv pip install --python .envs/openjarvis/bin/python -e packages/devos-agents
   cp config/openjarvis/config.toml.example config/openjarvis/config.toml
   cp config/openjarvis/mcp_servers.json.example config/openjarvis/mcp_servers.json
   ```
   Set `OPENJARVIS_ENABLED=true` and `OPENJARVIS_API_KEY=<strong-random>` in `.env`, then run `scripts/openjarvis serve`.

### P1 — Close Real-Time & UX Integration Gaps
5. **Sync `RealtimeHub` initial orb state with `/health`:** Avoid `Live Context` showing `Standby` while `/health` reports `offline` (either have `system_health.py` or `main.py` update `hub.orb_state` / emit `offline` when dependencies are down, or initialize `JarvisStreamProvider` from `health.orb_state`).
6. **Emit `assistant.state` from `AssistantService`:** Publish `processing` → `reasoning` → `idle` / `error` during ordinary text chat turns so the orbital core responds to typed conversations as well as agent/voice turns.
7. **Wire browser `VoiceConsole` telemetry & `AnalyserNode`:** Emit `voice.listening` / `assistant.speaking` with real mic RMS (`dispatch: false` on a browser-safe endpoint) so the orbital core & `AudioWaveform` react during browser push-to-talk; add `enumerateDevices()` audio input selector.
8. **Configure STT/TTS provider** (or optionally install `isair/jarvis` into `.envs/voicejarvis` for personal non-commercial use and set `VOICE_DAEMON_ENABLED=true` after testing).

### P2 — Live QA & Performance Benchmarking
9. Run `scripts/verify_live_jarvis.sh` and the full DB-backed pytest suite (`tests/test_jarvis_extensibility.py` + `tests/test_phase9_*.py`).
10. Measure real TTFT, tokens/sec, peak unified memory during inference, and model swap latency on M4 16 GB; record results in `docs/JARVIS_IMPLEMENTATION_REPORT.md`.
