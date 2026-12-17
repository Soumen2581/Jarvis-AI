# J.A.R.V.I.S. Production-Readiness Audit (Phase 7)

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Audited commit:** `04aeff2` (preceded by `97d93b6`, `7533609`, `eb43a5e`, `d2a598f`, `c0a48ed`, `1306fa2`)
- **Host:** Apple Silicon M4 MacBook Air (10-core CPU, 16 GB unified memory, 228 GiB NVMe — `14 GiB` / `6.2%` free, `93.8%` used on `/System/Volumes/Data`)
- **No new features were added in Phase 7.**

## Final Verdict: **NOT PRODUCTION-READY YET**

Although builds compile cleanly, all 17 frontend routes serve `HTTP 200`, the non-DB unit test suite passes (`18 passed`), and the DevOS ↔ Hermes control-plane wiring is verified end-to-end, **J.A.R.V.I.S. cannot be labeled production-ready** because four hard operational gaps remain unverified/blocked on this host:

1. **No inference model is configured** (Ollama has `0` models installed; `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are unset). Every live LLM request fails immediately at Hermes with `HTTP 400: model is required`.
2. **PostgreSQL and Redis are offline** (external drive unmounted; Docker socket missing). Conversation persistence, approved memory storage, DB-backed voice sessions, and durable audit logging cannot run live.
3. **Voice STT & live mic/speaker loop are unverified** (no Whisper binary/package installed and no `OPENAI_API_KEY`; no live human microphone input + audible speaker playback test has been completed).
4. **Development auth/network defaults are still active in `.env`** (`DEVOS_ENV=development`, `DEVOS_AUTH_REQUIRED` unset, `API_HOST=0.0.0.0`, default dev Postgres password, `API_CORS_ORIGINS` only lists `http://localhost:3100`).

---

## 1. System-Wide 15-Domain Audit

| # | Domain | Status | Evidence & Notes |
| --- | --- | --- | --- |
| 1 | **DevOS control plane** | **VERIFIED** | `GET /api/v1/jarvis/health` → `200` (`12.3 ms`, `status: degraded` strictly due to offline Postgres/Redis). Single-runtime resolution prefers Hermes; OpenJarvis cleanly disabled. |
| 2 | **Hermes runtime** | **VERIFIED** | Hermes `v1.0.6` running isolated in `.envs/hermes` (`127.0.0.1:8642`, PID `69091`, `25` API endpoints). Loop-safe shared `httpx.AsyncClient` pooling. |
| 3 | **Model providers** | **BLOCKED** | Single shared Ollama daemon online (`127.0.0.1:11434`, PID `42416`) with `0` models (`{"models":[]}`). `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are unset. |
| 4 | **MCP tools** | **VERIFIED (read-only) / BLOCKED (DB)** | `packages/devos-mcp/server.py` proxies 5 tools behind `X-DevOS-Internal-Token`. Live internal tool latencies: `health` `9.1 ms`, `telemetry` `2.3 ms`, `models` `1.0 ms`. `devos_memory_propose` enforces `scope="project"` + `project_id` (`403` global, `422` missing `project_id`), but DB writes return `503` while Postgres is offline. |
| 5 | **Skills** | **VERIFIED** | All 6 curated skills (`personal-assistant`, `developer`, `research`, `system-admin`, `music-production`, `devos-management`, `v0.2.0`) loaded by Hermes (`6` curated of `48` total), sorted first with enriched `tags`/`version`. Native Hermes `skill_view`: `available`; `skills_guard`: `safe` (`0` findings); `skill_linter`: `0` warnings. |
| 6 | **Specialist agents** | **VERIFIED (config/routing) / BLOCKED (live LLM)** | 6 lightweight profiles (`research`, `developer`, `system`, `personal-assistant`, `music-production`, `data-analysis`) at `GET /api/v1/jarvis/hermes/specialists` (`1.1 ms`). Backed by native ephemeral `delegate_task` on the single shared model (no 6 heavyweight instances). Bounded in `config.yaml`: `max_concurrent_children=3`, `max_spawn_depth=1`, `max_iterations=12`, `subagent_auto_approve=false`, `inherit_mcp_toolsets=true`. |
| 7 | **Memory** | **BLOCKED (DB)** | Policy & candidate-only guardrails verified by unit tests (`approve_global=False`, `scope="global"` → `403`). Live Postgres persistence/retrieval blocked while Docker/Postgres is offline. |
| 8 | **Conversation persistence** | **BLOCKED (DB)** | `POST /api/v1/assistant/conversations` honestly returns `HTTP 503` (`27.4 ms`): *"Database or Redis is offline. Start Docker services (scripts/devos up) to enable persistence."* |
| 9 | **Approvals** | **PARTIAL** | `19/19` policies `always_required=true` (`GET /api/v1/jarvis/approvals`, `0.7 ms`). Unconfirmed `choice="always"` rejected with `HTTP 400` (`1.7 ms`). `request_id` contract fixed; `once`/`deny` & real `POST /stop` (`started` → `stopping` → `cancelled`) verified. Live LLM-triggered `approval.request` pause/resume blocked on model. |
| 10 | **Voice** | **PARTIAL (NOT COMPLETE)** | Connected to Hermes streaming without duplicate stacks (`POST /api/v1/voice/stream`, `GET /api/v1/voice/status` `1.2 ms`). Built-in `macos_say` TTS verified (`614.1 ms`, valid `RIFF` WAV). VAD, device selection, and orb sync implemented. Blocked on STT provider, LLM model, and live human mic + audible speaker test. |
| 11 | **SSE** | **VERIFIED** | `GET /api/v1/jarvis/stream` delivers initial `assistant.state` snapshot in `0.7 ms`. Run event stream (`GET /runs/{id}/events`) and voice stream (`POST /voice/stream`) deliver real-time frames and clean error/terminal recovery. |
| 12 | **Orb state synchronization** | **VERIFIED** | `JarvisEventHub` maps Hermes, tool, subagent, approval, voice, and interrupt events to `OFFLINE`/`IDLE`/`LISTENING`/`PROCESSING`/`REASONING`/`EXECUTING_TOOL`/`SPEAKING`/`INTERRUPTED`/`ERROR`. Confirmed snapshot transitioned to `error` (`hermes · run_7f368fb9f5df46cf977f500544fd3ecb`) after failed run; `system_health.py` honestly reports `offline` when core DB stores are down. |
| 13 | **Frontend performance** | **VERIFIED** | Next.js 16.4.6 production build compiles with `0` errors. All `17/17` routes return `HTTP 200` in `6.6 ms – 117.2 ms` (`43 KB – 99 KB` HTML) even while Postgres is offline. |
| 14 | **Security** | **HARDENED (DEV CAVEATS)** | Loopback-only listeners, Bearer auth on Hermes, `X-DevOS-Internal-Token` on internal tools, `VOICE_DAEMON_ENABLED=false`, `WAKE_WORD_ENABLED=false`, `subagent_auto_approve=false`, zero real secrets in git. See Section 4 for `.env` dev-default caveats. |
| 15 | **Resource consumption** | **HEALTHY (DISK TIGHT)** | Combined idle RSS of all 4 processes is **~240 MiB** (`1.5%` of 16 GB RAM). Peak observed during failed run dispatch: **~362 MiB**. Host NVMe disk is critically tight at **93.8% used (`14 GiB` free)**. |

*(Note: `GET /api/v1/jarvis/telemetry` returned `404` because telemetry is exposed inside `GET /api/v1/jarvis/health` for the UI and at `GET /api/v1/jarvis/internal/telemetry` for MCP tools — expected design.)*

---

## 2. Required Real-World Test

**Prompt submitted to `POST /api/v1/jarvis/hermes/runs` (`conversation_id: "phase7-audit-realworld"`):**
> *"JARVIS, inspect my DevOS environment, identify operational issues, research their causes, create a prioritized remediation plan, and wait for my approval before changing anything."*

**Observed live trace:**
- `POST /api/v1/jarvis/hermes/runs` → `HTTP 200` (`15.5 ms`), `run_id: "run_7f368fb9f5df46cf977f500544fd3ecb"`, `status: "started"`.
- `GET /runs/run_7f368fb9f5df46cf977f500544fd3ecb/events` → `event: agent.error` at `322.6 ms` (`hermes_event: "run.failed"`, `error: "HTTP 400: model is required"`).
- `GET /runs/run_7f368fb9f5df46cf977f500544fd3ecb` → `HTTP 200` (`2.0 ms`), `status: "failed"`, `pending_controls: []`.
- `GET /api/v1/jarvis/stream` snapshot → `state: "error"`, `detail: "hermes · run_7f368fb9f5df46cf977f500544fd3ecb"`.
- `GET /api/v1/jarvis/hermes/audit` → recorded both `run.created` (`allow` / `started`) and `agent.error` (`n/a` / `error` / `HTTP 400: model is required`) with all 8 required audit fields.

**Checklist:**
- Hermes reasons about the task: **BLOCKED** (no model configured)
- Relevant skills selected: **BLOCKED** (no model configured)
- Tools execute: **BLOCKED** (no model configured)
- Agent delegation occurs when justified: **BLOCKED** (no model configured)
- Real progress / error appears in UI: **VERIFIED** (error frame streamed over SSE in `322.6 ms` and orb updated to `error`)
- Remediation plan generated: **BLOCKED** (no model configured)
- No unapproved changes occur: **VERIFIED** (zero mutating tools ran; `pending_controls: []`)
- Conversation persists: **BLOCKED** (`POST /api/v1/assistant/conversations` → `HTTP 503`, Postgres offline)

---

## 3. Performance Report (M4 MacBook Air, 16 GB)

### Process Memory & CPU (Measured)

| Process | PID | Idle RSS | Post-Run RSS (Peak) | Idle CPU | Post-Run CPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ollama (`ollama`) | `42416` | `11.0 MiB` (`11,216 KB`) | `19.3 MiB` (`19,728 KB`) | `0.0%` | `5.9%` |
| Hermes Gateway (`Python 3.14`) | `69091` | `75.2 MiB` (`77,008 KB`) | `169.9 MiB` (`174,016 KB`) | `0.2%` | `35.6%` |
| DevOS API (`uvicorn`) | `75011` | `73.9 MiB` (`75,664 KB`) | `96.1 MiB` (`98,448 KB`) | `0.0%` | `8.7%` |
| Next.js Web (`next-server`) | `75046` | `80.0 MiB` (`81,936 KB`) | `76.5 MiB` (`78,320 KB`) | `0.0%` | `0.0%` |
| **Total Stack** | — | **`~240.1 MiB`** | **`~361.8 MiB`** | **`0.2%`** | **`50.2%`** |

*(Host-wide `psutil` snapshot during probe: CPU `55.6%`, load avg 1m `2.92`, memory `79.1%`, disk `93.8%` / `14.1 GiB` free.)*

### Latency & LLM Metrics

| Metric | Measured Value | Status / Note |
| --- | ---: | --- |
| Time to first token (TTFT) | — | **Unmeasurable** (no model configured) |
| Tokens per second | — | **Unmeasurable** (no model configured) |
| Model loading time | — | **Unmeasurable** (no model configured) |
| Total task duration (real-world prompt) | `322.6 ms` (to `run.failed`) | **Blocked** (no model configured; failure round-trip only) |
| Tool latency — `internal/health` | `9.1 ms` | Verified (loopback + token) |
| Tool latency — `internal/telemetry` | `2.3 ms` | Verified (loopback + token) |
| Tool latency — `internal/models` | `1.0 ms` | Verified (loopback + token) |
| SSE snapshot (`/api/v1/jarvis/stream`) | `0.7 ms` | Verified |
| `POST /api/v1/jarvis/hermes/runs` | `15.5 ms` | Verified |
| `GET /api/v1/jarvis/hermes/skills` | `20.9 ms` | Verified (`48` skills from Hermes) |
| `GET /api/v1/jarvis/hermes/specialists` | `1.1 ms` | Verified (`6` profiles) |
| TTS — `macos_say` (`POST /voice/speak`, short) | `614.1 ms` | Verified (`68,750 B` WAV; warm CLI `~627–635 ms` short, `798.1 ms` medium / `0.128×` RTF) |
| STT — Whisper | — | **Unmeasurable** (no Whisper provider configured) |
| Frontend SSR routes (17 routes) | `6.6 – 117.2 ms` | Verified (`17/17` `HTTP 200`; `/agents` `17.6 ms`, `/voice` `6.9 ms`, `/` `117.2 ms`) |

---

## 4. Security Findings

### Verified Controls
- **Loopback-only active listeners:** `127.0.0.1:3100`, `127.0.0.1:8100`, `127.0.0.1:8642`, `127.0.0.1:11434` (zero `0.0.0.0` listeners running).
- **Hermes auth enforced:** Unauthenticated `GET /v1/models` and `POST /v1/runs` → `HTTP 401`.
- **Internal MCP tool auth enforced:** Missing or invalid `X-DevOS-Internal-Token` on `/api/v1/jarvis/internal/health` → `HTTP 403`.
- **Approval guardrails:** Unconfirmed `choice="always"` → `HTTP 400`; `19/19` policies `always_required=true`; `delegation.subagent_auto_approve: false`.
- **Voice safety:** `POST /api/v1/voice/events` → `HTTP 503` (`VOICE_DAEMON_ENABLED=false`); `POST /api/v1/voice/state` with `voice.wake_detected` → `HTTP 422`; `always_on_listening: false`.
- **Secret hygiene:** `.env` is `0600` (`-rw-------`) and untracked; `.envs/` is untracked; `.envs/hermes-home/` is `0700` and `config.yaml` references `${DEVOS_INTERNAL_TOOL_TOKEN}` rather than a literal token; `git grep` across `apps/`, `config/`, `packages/`, `scripts/` found only 2 synthetic test strings (`sk-abcdefghijklmnopqrstuvwxyz123456`).

### Open Security Findings (Fix Before Production / Shared Use)
1. **[Medium] `.env` sets `API_HOST=0.0.0.0` and leaves `DEVOS_AUTH_REQUIRED` unset:** Although uvicorn is currently launched with `--host 127.0.0.1`, invoking it with `.env` defaults would expose an unauthenticated operator API on the LAN. Set `API_HOST=127.0.0.1` and `DEVOS_AUTH_REQUIRED=true` (with `DEVOS_ENV=production`) before any non-local deployment.
2. **[Medium] Default local Postgres password in `.env` `DATABASE_URL`:** Rotate `POSTGRES_PASSWORD` / `DATABASE_URL` before exposing or persisting sensitive data.
3. **[Low] CORS origin mismatch risk (`API_CORS_ORIGINS=http://localhost:3100`):** Opening the UI at `http://127.0.0.1:3100` against `http://localhost:8100` (or vice versa) will fail CORS/cookie checks. Include both `http://localhost:3100,http://127.0.0.1:3100` or standardize on one hostname.
4. **[Low] `.envs/hermes-home/config.yaml` mode is `0644`:** Protected by parent `0700` directory and contains no literal secrets, but `chmod 600` is cleaner defense-in-depth.
5. **[Low] SQLite 3.50.4 WAL warning in Hermes Python 3.14:** Hermes logs a warning that linked SQLite 3.50.4 disables WAL (`journal_mode=DELETE`) due to the WAL-reset corruption bug. Safe for single-user concurrency, but upgrade Python/SQLite (3.51.3+) when convenient.

---

## 5. Known Limitations & Remaining Blockers

1. **No inference model configured (Blocker — Phases 2, 4, 5, 6, 7):** Pull a compact local Ollama model (e.g., `qwen3.5:4b` or `llama3.2:3b` once disk space is freed) **or** configure `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / OpenRouter in `.env` and update `.envs/hermes-home/config.yaml`.
2. **External drive unmounted / Docker offline (Blocker — Phases 1–4, 7):** Reconnect external drive, start Docker, and run `scripts/devos up` to restore PostgreSQL and Redis (and unblock the 9 DB-backed tests in `test_phase7_voice.py`, conversation persistence, and durable memory).
3. **No Whisper STT configured & no live mic/speaker verification (Blocker — Phase 6):** Set `OPENAI_API_KEY` or install `whisper-cli` / `mlx_whisper` (after freeing disk), then complete a live human push-to-talk test at `http://localhost:3100/voice`.
4. **In-memory Hermes audit ring buffer (`maxlen=200`):** `GET /api/v1/jarvis/hermes/audit` resets on API restart (structured JSON logs are still emitted). Mirror into PostgreSQL `system_events` once DB is restored.
5. **Tight internal NVMe space (`14 GiB` free / `93.8%` used):** Free disk before installing local LLM weights or Whisper models.

---

## 6. Recommended Next Improvements (Prioritized)

1. **P0 — Reconnect external drive & start Postgres/Redis**, then re-run full `pytest` suite and verify conversation persistence + memory proposals live.
2. **P0 — Configure one inference model** (cloud API key for minimal local RAM/disk impact, or a small Ollama model after freeing disk) and re-run the Phase 7 real-world prompt + Phases 4/5/6 end-to-end checks to capture real TTFT, tokens/s, tool calls, and delegation traces.
3. **P0 — Harden `.env`:** Set `API_HOST=127.0.0.1`, align `API_CORS_ORIGINS` (`http://localhost:3100,http://127.0.0.1:3100`), enable `DEVOS_AUTH_REQUIRED=true` when leaving single-user dev, and rotate the default Postgres password.
4. **P1 — Enable STT & run manual voice verification** (mic input, VAD auto-stop, Whisper transcript, streaming Hermes reply, audible `macos_say` playback, and barge-in interruption).
5. **P1 — Mirror Hermes execution audit log into PostgreSQL `system_events`** for durable retention across API restarts.
6. **P2 — Clean up legacy OpenJarvis UI labels** on `/agents` once Hermes has completed a full live-LLM soak test and rollback is no longer needed.

---

## 7. Related Phase Reports

- Phase 1: `docs/architecture/JARVIS_RUNTIME_ACTIVATION_REPORT.md`
- Phase 2: `docs/architecture/JARVIS_FIRST_EXECUTION_REPORT.md`
- Phase 3: `docs/architecture/JARVIS_MCP_EXECUTION_REPORT.md`
- Phase 4: `docs/architecture/JARVIS_AUTONOMOUS_EXECUTION_REPORT.md`
- Phase 5: `docs/architecture/JARVIS_SKILLS_AND_AGENTS_REPORT.md`
- Phase 6: `docs/architecture/JARVIS_VOICE_INTEGRATION_REPORT.md`
