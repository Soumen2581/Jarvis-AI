# J.A.R.V.I.S. — Capability Gap Analysis

- **Date:** 2026-12-17
- **Audited Commit:** `9c39912` on `feat/jarvis-integration` (12 commits ahead of the `1306fa2` baseline mentioned in the prompt)
- **Method:** Direct inspection of backend modules (`apps/api/app/`), frontend routes/components (`apps/web/src/`), MCP server (`packages/devos-mcp/`), Hermes config (`config/hermes/`), Docker/scripts, and live runtime state.

---

## 1. Executive Summary

DevOS already has a **strong, working foundation** — significantly further along than `1306fa2`:
- Hermes Agent `v1.0.6` is live (`127.0.0.1:8642`), verified, and wired as the primary runtime with 6 curated skills, 6 specialist profiles, bounded native delegation, and a hardened 5-tool DevOS MCP bridge.
- PostgreSQL 16 + Redis 7 (Alembic `013_phase9_m4`) run in Docker on `/Volumes/Brainwavez`; the backend suite stands at `241 passed, 4 skipped` (237 baseline + 4 regressions fixed in `6898078`).
- Local inference (`llama3.2:3b`, 128K context, `2.3 GB` VRAM, `100% GPU`) and local Metal STT (`whisper-cli` 1.9.6 + `ggml-base.en.bin`, `361 ms` warm) both run from `/Volumes/Brainwavez` with zero model weights on the internal NVMe, paired with built-in `macos_say` TTS and opt-in browser `"Hey Jarvis"` wake-word mode.
- The original J.A.R.V.I.S. brand logo set, app icons, favicon, orbital UI, SSE event hub, and 6/6 green boot diagnostics are live (`17/17` routes `HTTP 200`).

However, **six high-impact architectural gaps** separate the current system from a true unified personal intelligence OS:
1. **Voice and text do not share conversations or memory** (`POST /api/v1/voice/stream` bypasses PostgreSQL, `ContextAssembler`, and `IntentRouter`).
2. **`ModelRouter` / `IntentRouter` / `Orchestrator` cannot see local Ollama/Hermes models** (still require `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or disabled `OpenJarvis`).
3. **Proactive monitoring has no running background loop in host-dev mode**, and `system_health.py` lacks historical metrics, Docker container inspection, frontend/worker probes, and API latency/error tracking.
4. **Hermes execution audit log is in-memory only** (`deque(maxlen=200)`), and **approval expiration + unified 3-level autonomy** are missing/fragmented.
5. **No automated `"Continue where we left off"` / operational-memory feedback loop**, and only 6 of 8 target specialist profiles exist (missing DevOps/Infra and Project Management).
6. **Local model quality/context tuning:** `llama3.2:3b` (3.2B) handles chat smoothly (`7.26s`), but emits raw `tool_call(...)` text on complex multi-tool Hermes runs and currently loads at `4096` context in `ollama ps` unless `OLLAMA_CONTEXT_LENGTH` is raised.

---

## 2. Detailed Domain-by-Domain Audit

| Domain | Status | Evidence (Actual Code) | Specific Gap |
|---|---|---|---|
| **DevOS Control Plane** | **Implemented** | `apps/api/app/main.py`, 24 routers in `apps/api/app/api/v1/`, Alembic `013_phase9_m4`, Postgres + Redis in `docker-compose.yml`. | `main.py` title/description still says `"Phase 1 control plane"`. `DELETE` not exposed on assistant conversations. |
| **Hermes Runtime Integration** | **Implemented** | `apps/api/app/integrations/hermes/`, `scripts/hermes`, `apps/api/app/api/v1/jarvis_hermes.py`, live `v1.0.6` on `:8642`. | Hermes Python 3.14 links SQLite `3.50.4` (disables WAL, uses `journal_mode=DELETE`). |
| **Personality (`SOUL.md`)** | **Partial** | `config/hermes/SOUL.md` defines honesty, approval rules, and 7-step orchestration loop; synced to `.envs/hermes-home/SOUL.md`. | Missing explicit J.A.R.V.I.S. conversational warmth, subtle situational wit, and 5-part epistemic output structure (facts / inferences / recommendations / performed / awaiting approval). |
| **Cognitive Engine / Intent Routing** | **Partial (Disconnected)** | `apps/api/app/services/intent.py` (727 lines), `intent_catalog.py`, `assistant.py` (1,250 lines), `complexity.py`. | `IntentRouter` (`intent.py:566–697`) checks `ModelRouter.status().any_configured`, which excludes Ollama & Hermes — forcing heuristic fallback (`routing_source: "heuristic"`). No dedicated `project_continue` workflow or automatic live-state injection. |
| **Model Routing & Providers** | **Partial (Disconnected)** | `apps/api/app/ai/router.py`, `registry.py`, `openai_provider.py`, `anthropic_provider.py`, `openjarvis_provider.py`, `services/model_routing.py`. | Missing `OllamaProvider` / local Hermes adapter in `app/ai/`. No `model_routing` integration with live latency/capability switching or 64K-context gating. `llama3.2:3b` loads at `4096` ctx in `ollama ps` (needs `OLLAMA_CONTEXT_LENGTH` or stronger model for heavy tool loops). |
| **Memory Engine** | **Partial** | `apps/api/app/models/memory.py`, `embedding.py`, `services/memory.py` (684 lines), `context_assembler.py` (248 lines), `embeddings_store.py`, 17 `MemoryCategory` values, candidate/approved workflow. | No automated operational-memory ingestion from Hermes run outcomes; no retention/TTL archival job; embeddings require `OPENAI_API_KEY` (no local Ollama embedding provider, so falls back to keyword search). |
| **System-Awareness & Telemetry** | **Partial** | `apps/api/app/services/system_health.py` (369 lines): live probes for `devos_api`, `postgres`, `redis`, `hermes`, `openjarvis`, `ollama`, `voice_daemon`, CPU, RAM, root disk. | Point-in-time only — **no historical metrics table**, no `/api/v1/jarvis/telemetry/history`, no external SSD (`/Volumes/Brainwavez`) probe, no Docker container/restart inspection, no frontend probe, no worker heartbeat probe, no API latency/error-rate middleware. |
| **Proactive Intelligence** | **Disconnected** | `apps/api/app/services/proactive/{autonomy,decision,engine,monitor,scheduler}.py`, `models/proactive.py`, `api/v1/proactive.py`, `ProactiveCenter` UI. | **No scheduler/monitor loop is started** in `main.py` lifespan, and `app.workers.runner` is not running on host. `monitor.py` only inspects internal executions/tasks + optional GitHub — not system metrics, Docker restarts, stalled Hermes runs, or recurring errors. |
| **Specialist Agent Ecosystem** | **Partial (Duplicated)** | `apps/api/app/integrations/hermes/specialists.py` (6 profiles), 6 curated skills (`v0.2.0`) + 42 Hermes built-ins, bounded `delegation:` in `config.yaml`. | **6 of 8** requested specialists exist (missing dedicated **Infrastructure & DevOps** and **Project Management**). Two legacy catalogs coexist in `/agents` (7 OpenJarvis blueprints + 13 DevOS engineering agents). |
| **MCP Execution Layer** | **Implemented (Expandable)** | `packages/devos-mcp/server.py` (5 tools: `devos_health`, `devos_telemetry`, `devos_models`, `devos_memory_search`, `devos_memory_propose`), `X-DevOS-Internal-Token`, `read_hermes_mcp_config()` + AST discovery in `tool_policy.py`. | Missing read-only MCP tools for project/git state, Docker containers, telemetry history/alerts, and redacted log tailing. |
| **Autonomy & Approvals** | **Partial (Duplicated)** | `apps/api/app/services/approvals.py` (21 `ApprovalAction`s), `proactive/autonomy.py`, `jarvis_hermes.py` (`once`/`session`/`always`/`deny` + `confirm_permanent=true`), `19/21` `always_required=true`. | **Two conflicting autonomy enums** (`AutonomyLevel` 1–4 vs `ProactiveAutonomyLevel`). `requires_approval()` ignores `autonomy_override_min`. **No approval expiration (TTL)** or persisted pending-approval table for Hermes requests. |
| **Audit Logging** | **Partial** | `command_audit.py` (DB), `system_event.py` (DB), structured logging, `_AUDIT_LOG` in `jarvis_hermes.py:50`. | Hermes execution audit log is an **in-memory `deque(maxlen=200)`** — wiped on API restart. |
| **Voice & Wake Word** | **Partial (Disconnected)** | `apps/api/app/voice/local_audio.py` (`whisper-cli` Metal + `macos_say`), `jarvis_voice.py`, `services/voice.py`, `voice-console.tsx` (PTT, VAD, device pickers, streaming, opt-in `"Hey Jarvis"` wake word, `quiet=true` probes). | **`POST /api/v1/voice/stream` is disconnected** from PostgreSQL `conversations`, `ContextAssembler`, and `IntentRouter` (passes `history=""`, `memory_note=""`). Wake-word stops when navigating away from `/voice`. No standalone system-wide daemon. |
| **Integrations** | **Partial / Disabled** | `github.py` (485 lines), `browser.py` (327 lines, HTTP fetch/extract with untrusted-content markers), `computer.py` (160 lines, `DisabledComputerEngine`). | `browser.py` has no Playwright/interactive automation. `computer.py` is a gated stub (`DisabledComputerEngine`, `DESKTOP_ACTIONS_ENABLED=false`). |
| **Frontend UI & Brand** | **Implemented (Polish Needed)** | Extracted RGBA logos in `apps/web/public/brand/`, app icons/favicon, tokens + fonts, `JarvisOrb`, `JarvisLanding`, `JarvisBootSequence` (6/6 OK), `CommandOverview`, `AgentCenter`, `MCPCenter`, `VoiceConsole`. | Two **placeholder pages** remain: `/tests` and `/git` (`PhasePlaceholder`). `/app` still shows static dashboard cards rather than strictly contextual panels. `/agents` retains large disabled OpenJarvis section. `next build` emits `metadataBase` warning. Unused default Next.js SVGs in `apps/web/public/`. |
| **Security & Auth** | **Hardened (Dev Caveats)** | Loopback-only listeners, `API_HOST=127.0.0.1`, dual CORS, `.env` & `config.yaml` `0600`, Bearer auth on Hermes, `X-DevOS-Internal-Token`, zero secrets in Git. | `DEVOS_AUTH_REQUIRED` unset and default Postgres password (`devos`) in local `.env`. Must be enabled/rotated before any non-local use. |
| **Testing & E2E** | **Partial** | 30 pytest files (`241 passed, 4 skipped`), `scripts/verify_live_jarvis.sh`, `tsc --noEmit` + `next build`. | No automated frontend Playwright/Vitest suite. No automated E2E test script executing the Section 16 real-world prompt against live Hermes + MCP + Postgres persistence. |

---

## 3. Classification Summary

### Duplicated
- **Autonomy enums:** `AutonomyLevel` (1–4, `enums.py`) vs `ProactiveAutonomyLevel` (`proactive/autonomy.py`).
- **Agent catalogs:** 6 Hermes specialists + 48 skills vs 7 legacy OpenJarvis blueprints + 13 DevOS engineering agents (note: engineering agents are still used by `Orchestrator` / `TaskAgentRuntime`, whereas OpenJarvis blueprints are legacy).
- **Voice execution paths:** `VoiceConversationService` (DB-backed) vs `jarvis_voice.py` `/stream` (stateless streaming).
- **Legacy rollback code (kept intentionally, not active):** `openjarvis.py`, `openjarvis_provider.py`, `openjarvis_ws_relay.py`, `scripts/openjarvis`, `config/openjarvis/`, `scripts/voicejarvis`, `config/voicejarvis/`, `services/voice_bridge/bridge.py`.

### Mocked / Stubbed / Placeholder
- `apps/api/app/integrations/computer.py` → `DisabledComputerEngine()` (honestly gated `false`).
- `apps/api/app/voice/fake.py` → test-only `FakeSTTProvider`/`FakeTTSProvider` (never shown as live).
- `apps/web/src/app/tests/page.tsx` & `apps/web/src/app/git/page.tsx` → `PhasePlaceholder`.

### Currently Broken
- **None in core runtime or pytest** (the 4 failures discovered during the prior audit — `ModelRouter.status()` `KeyError`, overwritten `AgentRuntime` class, `AUTONOMOUS_EXECUTION_ENABLED` in `test_phase45_full_pipeline.py`, and iCloud-evicted repo in `test_phase4_realworld_repos.py` — plus `model_name: null`, boot diagnostics, and `whisper-cli` model-file check were all fixed in commits `6898078`, `fa0f5fb`, and `b06a395`).
- **One functional limitation under local 3B model:** Raw Hermes autonomous tool-calling runs with `llama3.2:3b` can output `tool_call(...)` as plain text instead of structured tool calls, and `ollama ps` allocates `4096` context until `OLLAMA_CONTEXT_LENGTH` is explicitly configured or a stronger model is selected.
