# J.A.R.V.I.S. Skills and Specialist Agents Report (Phase 5)

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Base commit:** `7533609`
- **Overall Status:** **PARTIAL — SKILLS, SPECIALISTS, DELEGATION CONFIG & UI VERIFIED; LIVE LLM EXECUTION BLOCKED ON MODEL**
  - All 6 curated skills are preserved, tightened (`v0.2.0`), loaded by Hermes `v1.0.6`, and pass Hermes's native `skill_view`, `skill_linter` (`0` warnings), and `skills_guard` (`safe`, `0` findings).
  - Bounded native Hermes `delegate_task` configuration (`max_concurrent_children: 3`, `max_spawn_depth: 1`, `max_iterations: 12`, `subagent_auto_approve: false`, `inherit_mcp_toolsets: true`) is active in `.envs/hermes-home/config.yaml` and documented in `config/hermes/config.yaml.example`.
  - Six lightweight scoped specialist workflows share the single runtime model (no six permanent heavyweight model instances) and are exposed at `GET /api/v1/jarvis/hermes/specialists`.
  - The 7-step task orchestration protocol is embedded in `config/hermes/SOUL.md` (synced to `.envs/hermes-home/SOUL.md`).
  - `AgentCenter` displays selected skill, active specialist, current execution, delegation progress, completed subtasks, and errors driven strictly by real Hermes SSE events.
  - **Blocked:** Live LLM-generated answers, autonomous `skill_view` calls, and live `delegate_task` subagent child runs cannot finish until an inference model (local Ollama model or cloud API key in `.env`) is configured.

---

## 1. Curated Skills Validation (`config/hermes/skills/*/SKILL.md`)

All 6 curated skills were audited against Hermes's native `tools.skills_tool.skill_view`, `tools.skill_linter.lint_skill`, `tools.skills_guard.scan_skill`, and live `GET /api/v1/jarvis/hermes/toolsets` + `packages/devos-mcp/server.py`.

### Issues Found & Fixed Before Validation
1. **Description truncation (all 6 skills):** Initial descriptions were `104–125` chars; Hermes `skill_linter` warned that the skill index clips after `60` chars, losing routing signal. Shortened all 6 to `57–60` chars.
2. **Missing trigger section (all 6 skills):** Added `## When to Use` near the top of every `SKILL.md`.
3. **Security scan finding (`devos-management`):** `skills_guard` flagged `hardcoded_ip_port` (`medium`) on literal `127.0.0.1:11434`. Replaced with `the configured OLLAMA_HOST loopback daemon`.
4. **Unsupported assumptions & tool accuracy:**
   - `personal-assistant`: clarified reminders are drafted as text unless explicitly scheduled via `cronjob_manage`; no assumption of connected email/calendar/messaging accounts; memory writes use `devos_memory_propose` with `scope="project"` and `project_id`.
   - `developer`: pinned to real tools (`read_file`, `search_files`, `patch`, `write_file`, `terminal`) and explicit DevOS/Hermes approval gates.
   - `research`: pinned to `web_search`, `web_extract`, `read_file`, `search_files`; external pages explicitly treated as untrusted data.
   - `system-admin`: pinned to `devos_health`, `devos_telemetry`, and read-only `terminal`; clarified never to assume Docker is running if the socket is unavailable, never relocate storage, or run destructive Docker commands.
   - `music-production`: added explicit `## Boundaries` section stating it is advisory only and does not assume Ableton Live GUI or audio/MIDI hardware control (`computer_use` is disabled).
   - `devos-management`: verified exact 5 MCP tools (`devos_health`, `devos_telemetry`, `devos_models`, `devos_memory_search`, `devos_memory_propose`) and noted `scope="global"` is denied by DevOS policy (`HTTP 403`).
5. **Skill listing enrichment (`GET /api/v1/jarvis/hermes/skills`):** Hermes's `/v1/skills` returns only `name`, `description`, `category` (omitting `tags`/`version`) across 48 skills alphabetically. DevOS now enriches curated skills with `curated: true`, `tags`, and `version` from `config/hermes/skills/` and sorts them first (`curated_count: 6`, `count: 48`).

### Validation Matrix (Post-Fix)

| Skill | Version | Hermes Loaded | Desc Len | `skill_view` | `skills_guard` | `skill_linter` | Permission Bypass? | Live Run Dispatch |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `personal-assistant` | `0.2.0` | Yes | 59 | `available` | `safe` (`0`) | `0` warnings | None | `run_905b6d2dc9474cfa926c5974a16004f4` (`started` → `cancelled`) |
| `developer` | `0.2.0` | Yes | 58 | `available` | `safe` (`0`) | `0` warnings | None | `run_4c233b3405d741fa9e7f4d478e324dba` (`started` → `stopping`) |
| `research` | `0.2.0` | Yes | 58 | `available` | `safe` (`0`) | `0` warnings | None | `run_b2dfd46ea77c43cfafd739ec26089564` (`started` → `stopping`) |
| `system-admin` | `0.2.0` | Yes | 60 | `available` | `safe` (`0`) | `0` warnings | None | `run_a2e2c60f79bc459ca532a02d0a3ac6f5` (`started` → `cancelled`) |
| `music-production` | `0.2.0` | Yes | 60 | `available` | `safe` (`0`) | `0` warnings | None | `run_135013faa2fb4db4a2a9f329d52fda89` (`started` → `cancelled`) |
| `devos-management` | `0.2.0` | Yes | 57 | `available` | `safe` (`0`) | `0` warnings | None | `run_ee1a662af61140129a0ad62a42a9dbad` (`started` → `stopping`) |

*(Note: All 6 skill-scoped runs were accepted by Hermes and cancelled cleanly via `POST /stop`; LLM completion of the 6 test tasks remains blocked on configuring a model.)*

---

## 2. Specialist Workflows & Native Delegation

Hermes's native `delegation` toolset (`delegate_task`) is enabled and configured (`GET /api/v1/jarvis/hermes/toolsets`). Instead of running six permanent model instances, each specialist is a lightweight, ephemeral instruction/boundary profile defined in `apps/api/app/integrations/hermes/specialists.py` and exposed at `GET /api/v1/jarvis/hermes/specialists` (`execution_model: "ephemeral_delegate_task"`, `shared_runtime_model: true`, `inherits_devos_permissions: true`).

### Bounded Delegation Config (16 GB Apple Silicon Safe)
Added to `config/hermes/config.yaml.example` and `.envs/hermes-home/config.yaml` (verified via `agent.subagents.config`):
- `max_concurrent_children: 3` (previously defaulted to `10`)
- `max_spawn_depth: 1` (flat parent → child; no recursive spawning)
- `max_iterations: 12` (previously uncapped)
- `orchestrator_enabled: false`
- `subagent_auto_approve: false` (subagent worker threads auto-deny dangerous commands; gateway sessions route through the per-session approval gate)
- `inherit_mcp_toolsets: true` (children inherit only the DevOS MCP tools behind DevOS's own `X-DevOS-Internal-Token` and policy checks)
- `child_timeout_seconds: 180`

Hermes also blocks children from calling `delegate_task`, `clarify`, `memory`, `send_message`, `cronjob_manage`, and `desktop_project` (`agent/subagents/toolsets.py:DELEGATE_BLOCKED_TOOLS`).

### Six Scoped Specialist Profiles

| ID | Name | Linked Skill | Mode | Live Run Probe |
| --- | --- | --- | --- | --- |
| `research` | Research Specialist | `research` | `read-only` | `HTTP 200` (`4.7 ms`), `run_b2dfd46ea77c43cfafd739ec26089564` |
| `developer` | Developer Specialist | `developer` | `approval-gated` | `HTTP 200` (`9.6 ms`), `run_4c233b3405d741fa9e7f4d478e324dba` |
| `system` | System Specialist | `system-admin` | `approval-gated` | `HTTP 200` (`6.8 ms`), `run_a2e2c60f79bc459ca532a02d0a3ac6f5` |
| `personal-assistant` | Personal Assistant Specialist | `personal-assistant` | `advisory` | `HTTP 200` (`12.1 ms`), `run_905b6d2dc9474cfa926c5974a16004f4` |
| `music-production` | Music Production Specialist | `music-production` | `advisory` | `HTTP 200` (`15.4 ms`), `run_135013faa2fb4db4a2a9f329d52fda89` |
| `data-analysis` | Data Analysis Specialist | `research` | `read-only` | `HTTP 200` (`7.3 ms`), `run_0d109a0ef46b4fc9928ec207c50052b9` |

Unknown specialist IDs are rejected with `HTTP 400` (`1.1 ms`). Valid `skill` and `specialist` selections are stored in `_RUN_META`, published on `agent.started`, echoed in `POST /runs`, and recorded in `GET /api/v1/jarvis/hermes/audit`.

---

## 3. Task Orchestration

`config/hermes/SOUL.md` (and `.envs/hermes-home/SOUL.md`) now defines the 7-step loop:
1. Classify the task (domain, risk level, output).
2. Select a suitable curated skill (and load with `skill_view`).
3. Decide whether delegation is useful (delegate only parallel or context-heavy bounded subtasks).
4. Delegate a bounded task via `delegate_task` (shared model, inherited DevOS permissions, no approval bypass).
5. Track execution via lifecycle events.
6. Validate returned results (treat child summaries as self-reports).
7. Deliver one coherent answer.

---

## 4. Frontend & Event Mapping

- **Backend (`events.py`, `jarvis_hermes.py`):** Maps `subagent.start` → `agent.subagent_started`, `subagent.complete` → `agent.subagent_completed`, and `run.cancelled` → `agent.cancelled`; audits `agent.subagent_started` and `agent.subagent_completed` in `_AUDIT_LOG`; includes `specialist`, `skill`, and `subagent_id` in orb status detail.
- **API client (`apps/web/src/lib/api.ts`):** Added `api.jarvis.hermes.specialists()` and aligned `createRun` payload with `HermesRunRequest` (`skill`, `specialist`, `instructions`, removing stale `toolsets`).
- **UI (`apps/web/src/components/agent-center.tsx`):** Added:
  - Skill & Specialist selectors (plus clickable specialist and curated skill cards; curated 6 shown first with toggle for all 48).
  - Live Execution & Delegation Status bar displaying **Selected skill**, **Active specialist**, **Current execution** (run ID, live state, active tool), and **Delegation progress** (`active` / `completed` counts).
  - **Active Subtasks** and **Completed Subtasks** panels populated strictly from `agent.subagent_started` / `agent.subagent_completed`.
  - **Errors** panel capturing `agent.error`, failed tools, failed/interrupted subagents, and request failures.
  - Updated `Live Agent Activity` subtitle to reflect Hermes & DevOS runtime over SSE.

---

## 5. Verification Summary

- **Hermes native validators:** `6/6` curated skills `ok=True`, `readiness=available`, `guard=safe/0`, `lint=0`.
- **Backend:** `ruff check` → `0` errors; `pytest -q tests/test_hermes_integration.py` → **`13 passed in 0.19s`**.
- **Frontend:** `eslint` → `0` errors; `npm run build` (Next.js 16.4.6 + TypeScript) → **`0` errors**.
- **Live endpoints:**
  - `GET /api/v1/jarvis/hermes/status` → `HTTP 200` (`2.7 ms`, `status: ok`, `endpoints: 25`, Hermes PID `69091`).
  - `GET /api/v1/jarvis/hermes/skills` → `HTTP 200` (`16.7 ms`, `source: hermes`, `count: 48`, `curated_count: 6`).
  - `GET /api/v1/jarvis/hermes/specialists` → `HTTP 200` (`0.5 ms`, `count: 6`).
  - `GET http://127.0.0.1:3100/agents` → `HTTP 200` (`58.6 ms`).
