# J.A.R.V.I.S. — Prioritized Implementation Roadmap

- **Status:** Draft v1.0 (Post-Audit Baseline)
- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos` (`feat/jarvis-integration`, audited at `9c39912`)
- **Strategy:** Small, incremental, reviewable milestones. Every milestone preserves existing working routes/APIs/schemas, keeps Hermes as the sole primary runtime, avoids adding unnecessary dependencies, and ships with automated tests + live runtime verification.

---

## Milestone Overview

| Milestone | Theme | Priority | Target Scope |
|---|---|---|---|
| **M1** | **Unified Intelligence** | **P0** | Local Ollama provider in `ModelRouter`, LLM-assisted `IntentRouter`, refined `SOUL.md`, unified voice ↔ text conversations + memory, `"Continue where we left off"`, operational memory candidates. |
| **M2** | **System Awareness & Proactive Intelligence** | **P0** | Expanded real probes (Docker, external SSD, frontend, worker), API latency/error middleware, historical metrics storage + API, persistent proactive monitor loop, alert dedupe/thresholds, live `/git` & `/tests` views. |
| **M3** | **Autonomous Operations & Governance** | **P1** | 8 specialist profiles (add DevOps & Project Manager), 4 new read-only MCP tools, unified 3-level autonomy model, approval TTL/expiration + DB persistence, durable Hermes audit log in PostgreSQL, Section 16 E2E test scenario. |
| **M4** | **Natural Interaction & Interface Polish** | **P1** | Shell-wide opt-in wake word (survives route navigation), contextual `/app` console panels, hide/collapse legacy OpenJarvis sections behind an explicit rollback toggle, `metadataBase` + public SVG cleanup, optional standalone desktop wake-word listener. |
| **M5** | **Advanced Intelligence** | **P2** | Local embeddings (`nomic-embed-text`), adaptive local/cloud model selection + benchmarking (e.g., `qwen3.5:4b` / `llama3.1:8b` / `OLLAMA_CONTEXT_LENGTH`), retention/TTL archival, multimodal inputs, gated Playwright browser & desktop control. |

---

## Milestone 1 — Unified Intelligence (P0)

### Deliverables
1. **Local `OllamaProvider` in `apps/api/app/ai/ollama_provider.py`** (wired into `ModelRouter`):
   - Queries the single shared Ollama daemon (`OLLAMA_HOST`, `127.0.0.1:11434`).
   - Marks `is_configured() = True` only when Ollama is reachable and has `>= 1` installed model (cached briefly).
   - Reports `$0.00` cost strictly when verified local.
2. **Unblock LLM-assisted `IntentRouter` & `Orchestrator`:**
   - `IntentRouter` uses `ModelRouter` (including Ollama) when available; keeps deterministic heuristic fallback when offline/no model.
   - Add `project_continue` intent route (`"continue where we left off"`).
3. **Refine J.A.R.V.I.S. Personality (`config/hermes/SOUL.md`):**
   - Add calm, composed, subtly witty J.A.R.V.I.S. tone guidance and explicit 5-part epistemic reporting (observed facts, inferences, recommendations, actions performed, actions awaiting authorization).
   - Sync to `.envs/hermes-home/SOUL.md` and keep `scripts/hermes` sync clean.
4. **Unify Voice ↔ Text Conversation & Memory Pipeline (`jarvis_voice.py` + `voice-console.tsx`):**
   - `POST /api/v1/voice/stream` accepts/resolves a PostgreSQL `conversation_id` (graceful stateless fallback only when DB is offline), loads history + approved memory via `ContextAssembler`, routes through `IntentRouter`, and persists both turns to `messages`.
   - `VoiceConsole` allows picking/continuing the active conversation (shared with `/assistant`).
5. **`"Continue where we left off"` Workflow:**
   - Resolves target project, gathers latest conversation + approved memory + live `git status` / `git log -n 5` / open tasks / pending approvals, and returns a crisp status + next step without running unapproved mutations.
6. **Operational Memory Candidates:**
   - Emit `status=candidate` memory entries (`failure` / `solution` / `known_issue`) when Hermes runs or worker executions fail repeatedly or recover.

### Acceptance Criteria (Measurable)
- [ ] With `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` unset and `llama3.2:3b` in Ollama, `GET /api/v1/ai/status` reports `any_configured: true` (`ollama`).
- [ ] Sending a message via `/api/v1/voice/stream` appears in `/api/v1/assistant/conversations/{id}` and is visible in `/assistant` after refresh.
- [ ] Saying or typing *"Continue where we left off"* inspects real git/task state and never fabricates commits or tasks.
- [ ] Unit + integration tests pass for `OllamaProvider`, `IntentRouter` local fallback, voice persistence, and operational memory candidate creation.

---

## Milestone 2 — System Awareness & Proactive Intelligence (P0)

### Deliverables
1. **Expanded Real Probes (`apps/api/app/services/system_health.py`):**
   - External SSD (`/Volumes/Brainwavez`) mount/free/percent probe.
   - Docker container list, status, and restart counts (gracefully `"unavailable"` when Docker is off).
   - Next.js frontend HTTP probe (`127.0.0.1:3100`).
   - Background worker heartbeat probe.
2. **API Latency & Error-Rate Middleware (`apps/api/app/main.py`):**
   - Lightweight rolling-window counters (p50/p95 latency, 4xx/5xx counts, request rate) with zero DB write per request.
3. **Historical Telemetry (`telemetry_samples` migration + `GET /api/v1/jarvis/telemetry/history`):**
   - Periodic snapshot (default every 60s), pruned automatically after 7 days (configurable).
4. **Persistent Proactive Monitor Loop:**
   - Start a real background loop (gated by `PROACTIVE_MONITOR_ENABLED`, default `true` outside `test`, exposed honestly via `monitor_running` + `last_tick_at`).
   - Extend `monitor.py` with threshold & anomaly checks: disk pressure (`>90%` / `>95%`), sustained RAM pressure (`>88%`), Docker restart loops, service down/flapping, stalled Hermes runs, unmounted external drive, and recurring error signatures.
   - Configurable alert severity, dedupe keys, cooldown windows, and mute/pause controls.
5. **Replace Remaining Placeholder Pages:**
   - Wire `/git` to real registered-project git branches/status/recent commits + GitHub PR links (when configured).
   - Wire `/tests` to real recent execution/sandbox verification runs (no fake test rows).

### Acceptance Criteria (Measurable)
- [ ] `GET /api/v1/jarvis/health` reports real Docker container statuses, `/Volumes/Brainwavez` free space, frontend status, worker status, and rolling API latency/error metrics.
- [ ] `GET /api/v1/jarvis/telemetry/history?window=1h` returns chronological real samples after `>= 2` monitor ticks.
- [ ] Unmounting/simulating a missing external drive or high disk threshold creates **one** deduplicated proactive alert (no spam on subsequent ticks) and triggers zero unapproved mutations.
- [ ] `/git` and `/tests` render real backend/DB data instead of `PhasePlaceholder`.

---

## Milestone 3 — Autonomous Operations & Governance (P1)

### Deliverables
1. **Complete the 8 Bounded Specialist Profiles (`apps/api/app/integrations/hermes/specialists.py`):**
   - Add **Infrastructure & DevOps Specialist** (`devops`, approval-gated) and **Project Management Specialist** (`project-manager`, advisory/proposal-only), plus matching validated skill guidance if needed.
   - Keep ephemeral `delegate_task` on the single shared model (`max_concurrent_children: 3`, `max_spawn_depth: 1`, `subagent_auto_approve: false`).
2. **Expand DevOS MCP Bridge (`packages/devos-mcp/server.py` + `jarvis_internal.py`):**
   - Add 4 read-only, token-authenticated tools: `devos_project_status`, `devos_docker_status`, `devos_telemetry_history`, `devos_logs_tail` (bounded + secret-redacted).
3. **Unified 3-Level Autonomy Model (`approvals.py` + `proactive/autonomy.py`):**
   - Consolidate onto Level 1 (`reactive`), Level 2 (`assisted`, default), Level 3 (`autonomous`, bounded).
   - Enforce `min_autonomy_for_auto` in `requires_approval()` while keeping destructive/security/external actions permanently requiring explicit approval.
4. **Approval Expiration & Persistence:**
   - Persist pending Hermes/execution approvals in PostgreSQL with `expires_at` (auto-transition expired approvals to `expired`).
   - Expose **Approve Once**, **Approve Session**, **Deny**, **Stop**, and **Cancel** consistently in `/app`, `/assistant`, and `/agents`.
5. **Durable Hermes Execution Audit Log:**
   - Write all 8-field audit records to PostgreSQL (`system_events` / `audit_logs` migration) so `GET /api/v1/jarvis/hermes/audit` survives API restarts.
6. **Section 16 End-to-End Verification Scenario:**
   - Automated integration script + pytest harness running: *"JARVIS, inspect my DevOS environment, identify operational problems, investigate their causes, prepare a prioritized remediation plan, and wait for my approval before changing anything."*

### Acceptance Criteria (Measurable)
- [ ] `GET /api/v1/jarvis/hermes/specialists` returns all 8 profiles; `GET /api/v1/jarvis/mcp` reports `devos` server with 9 tools.
- [ ] Expired pending approval is rejected with HTTP `409`/`410` and logged as `expired`.
- [ ] Restarting `uvicorn` preserves prior `GET /api/v1/jarvis/hermes/audit` entries.
- [ ] Authorization tests verify Level 3 cannot auto-approve `db.destructive`, `git.force_push`, `deploy.production`, `credential.access`, or `computer.control`.
- [ ] Section 16 E2E test passes: uses Hermes, calls authorized MCP tools, produces evidence-based plan, makes zero unapproved modifications, and persists conversation + audit trail.

---

## Milestone 4 — Natural Interaction & Interface Polish (P1)

### Deliverables
1. **Shell-Wide Opt-In Wake Word:**
   - Hoist the local `"Hey Jarvis"` wake-word listener state from `VoiceConsole` into a lightweight shared context inside `apps/web/src/components/layout/shell.tsx` so toggling it on persists across `/app`, `/assistant`, `/agents`, and `/voice` (still off by default on reload, still 100% local, still stops immediately on click or tab close).
2. **Contextual `/app` Command Center:**
   - Keep the central live orb, natural-language command bar, and compact status strip prominent; render pending approvals, active run progress, and proactive alerts contextually when present.
   - Surface compact inline approval & alert controls inside the contextual right panel.
3. **Clean Up Legacy UI Clutter & Build Warnings:**
   - Collapse or hide legacy OpenJarvis blueprint/invoke/traces sections on `/agents` behind an expandable `"Legacy OpenJarvis Rollback"` disclosure when `openjarvis_status === "disabled"`.
   - Set `metadataBase` in `apps/web/src/app/layout.tsx` and remove unused default Next.js starter SVGs in `apps/web/public/`.
   - Ensure consistent `JarvisLogo` placement across loading, offline, boot, navigation, and login/settings states.
4. **Optional System-Wide Voice Listener (Strict Opt-In):**
   - Provide a tiny standalone host script (e.g., `scripts/jarvis-listener` using `sounddevice` + `whisper-cli` → `POST /api/v1/voice/events`) for users who explicitly want browser-closed wake-word listening — disabled by default and documented with macOS mic permission instructions.

### Acceptance Criteria (Measurable)
- [ ] Enabling `"Hey Jarvis"` on `/voice` and navigating to `/app` or `/assistant` continues listening without duplicate mic streams; clicking stop releases the mic track immediately.
- [ ] `npm run build` compiles with **0** warnings (`metadataBase` resolved) and `17/17` routes return `HTTP 200`.
- [ ] Orb state transitions accurately reflect live SSE events (`idle`, `listening`, `processing`, `reasoning`, `executing_tool`, `speaking`, `interrupted`, `error`) and honor `prefers-reduced-motion`.

---

## Milestone 5 — Advanced Intelligence (P2)

### Deliverables
1. **Local Semantic Embeddings:**
   - Add `OllamaEmbeddingProvider` (e.g., `nomic-embed-text`, `~274 MB` on `/Volumes/Brainwavez/OllamaModels`) so `ContextAssembler` performs real vector similarity search without `OPENAI_API_KEY`.
2. **Adaptive Model Selection & M4 Benchmarking:**
   - Benchmark `llama3.2:3b`, `qwen3.5:4b`, and `llama3.1:8b` (or configured cloud fallback) for TTFT, tokens/s, VRAM usage, and structured tool-calling reliability on M4 16 GB.
   - Support routing simple chat to a fast compact local model while escalating complex multi-tool/coding runs to a stronger tool-capable model (local 64K-context or optional cloud).
3. **Memory Retention, TTL & Privacy Controls:**
   - Scheduled archival/pruning of expired operational/short-term memories, plus UI export/delete controls in `/memory`.
4. **Multimodal & Gated Automation (Strictly Opt-In):**
   - Image/screenshot attachment support in `/assistant` when a vision-capable model is configured.
   - Optional Playwright backend for `integrations/browser.py` and gated macOS Accessibility backend for `integrations/computer.py` behind `DESKTOP_ACTIONS_ENABLED` + per-action explicit approval.
5. **Production Security Hardening Checklist:**
   - Guided setup to enable `DEVOS_AUTH_REQUIRED=true`, rotate `POSTGRES_PASSWORD`, `DEVOS_SECRET_KEY`, and upgrade Hermes Python/SQLite to `>= 3.51.3` for WAL support.

### Acceptance Criteria (Measurable)
- [ ] Recorded M4 benchmark table in `docs/architecture/` with measured TTFT, tokens/s, peak VRAM, and structured tool-call pass rate.
- [ ] Semantic memory search returns `memory_retrieval_mode: "semantic"` using local Ollama embeddings with `OPENAI_API_KEY` unset.
- [ ] All destructive, browser-mutating, and desktop-control actions remain fail-closed without explicit operator approval.
