# J.A.R.V.I.S. — Master Product Specification

- **Status:** Draft v1.0 (Post-Audit Baseline)
- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos` (`feat/jarvis-integration`, audited at commit `9c39912`)
- **Note on Baseline:** The prompt cited `1306fa2` as the latest known commit and referenced an attached vision document. No external reference document was attached to the prompt; this specification is anchored in the user's Master System Evolution brief, the existing DevOS architecture docs (`docs/architecture/`), and the live codebase at `9c39912` (12 commits ahead of `1306fa2`).

---

## 1. Product Vision & Guiding Philosophy

Transform **DevOS** into **J.A.R.V.I.S.** — a single, unified, local-first, context-aware personal intelligence operating system that understands the user, their projects, their connected infrastructure, and their objectives.

> **DevOS is the body. Hermes is the execution runtime. J.A.R.V.I.S. is the intelligence coordinating the entire environment.**

J.A.R.V.I.S. is **not** a generic chatbot and **not** a collection of disconnected SaaS dashboard cards. It is one coherent intelligent operating environment built with an original visual identity, voice, and architecture (no copyrighted Marvel assets, UI clones, voices, or artwork).

### Core Product Guarantees
1. **Single Intelligence:** Text, voice, wake-word, and proactive notifications share one conversation store, one memory engine, one intent/planning layer, one runtime (Hermes), and one authorization boundary (DevOS).
2. **Strict Honesty:** Never fabricate tool outputs, system metrics, test results, memory entries, or completed actions. Always distinguish between *observed facts*, *inferences*, *recommendations*, *actions performed*, and *actions awaiting authorization*.
3. **Human Authority:** DevOS owns authentication, authorization, approvals, and audit trails. No agent, skill, specialist, MCP tool, or spoken phrase can bypass explicit approval.
4. **Local-First & Graceful Degradation:** Runs comfortably on an Apple Silicon M4 MacBook Air (16 GB unified memory, 256 GB internal SSD) with large storage (Docker, Ollama models, Whisper models) on the external 2 TB Samsung T7 (`/Volumes/Brainwavez`). Never assumes the external drive is permanently mounted; degrades cleanly when offline.
5. **Simplicity for Simple Requests:** Ordinary questions stay fast and direct without forcing heavy multi-agent workflows.

---

## 2. Target User Experience & Signature Workflows

The product must reliably support these core interactions across text and voice:

| # | User Request / Trigger | Expected J.A.R.V.I.S. Behavior |
|---|---|---|
| 1 | *"JARVIS, inspect my DevOS environment, identify operational problems, investigate their causes, prepare a prioritized remediation plan, and wait for my approval before changing anything."* | Invokes authorized read-only MCP/health tools via Hermes, produces evidence-backed findings (distinguishing facts vs. inferences), drafts a prioritized plan, executes **zero** mutating actions, requests approval, and persists the conversation + execution audit history. |
| 2 | *"JARVIS, continue where we left off."* / *"Continue my development project."* | Identifies the active/most recent project, pulls latest PostgreSQL context & approved memory, inspects live repository state (`git status`, `git log`, open tasks/blockers), compares against prior progress, explains completed vs. remaining work, and proposes or (if permitted) begins the next step. |
| 3 | *"JARVIS, investigate this error and fix it."* | Gathers logs/code evidence first, delegates to Developer Specialist if warranted, proposes a minimal worktree-isolated patch, requests approval before modifying files/applying changes, verifies with targeted tests, and reports exact results. |
| 4 | *"JARVIS, what is happening across my infrastructure?"* | Reports live, measured state of CPU, unified memory, internal & external disk, Docker containers, PostgreSQL, Redis, Ollama, loaded model, Hermes, DevOS API, frontend, worker, active agent runs, and recent anomalies/alerts. |
| 5 | *"JARVIS, research the best approach and prepare an implementation."* | Uses Research Specialist (`read-only`) with primary sources, treats external content as untrusted data, synthesizes trade-offs, and outputs a concrete implementation plan with verification steps. |
| 6 | *"JARVIS, identify the biggest blockers in my current projects."* | Aggregates pending approvals, failed executions, blocked tasks, dirty worktrees, stale/missing dependencies, and recurring operational errors across registered projects. |
| 7 | *"JARVIS, prepare a summary of everything accomplished this week."* | Queries persisted completed tasks, merged/approved changesets, git history, and operational memory records — never inventing accomplishments. |
| 8 | *"Hey Jarvis, …"* (hands-free callout) | Detected locally with zero cloud audio upload (opt-in, off by default), plays a brief confirmation chime, streams the response through the **same** unified conversation & Hermes runtime, speaks the reply via TTS, and supports instant interruption/barge-in. |
| 9 | Background anomaly (e.g., high disk pressure, container restart loop, stalled run) | Detected by a real persistent monitor, deduplicated, assigned severity, investigated for evidence, surfaced calmly as a contextual notification/recommendation, and gated behind approval for any remediation. |

---

## 3. Identity & Personality Specification

J.A.R.V.I.S.'s persona is defined canonically in `config/hermes/SOUL.md` (synced to `.envs/hermes-home/SOUL.md`) and shared across text and voice.

- **Traits:** Calm, highly intelligent, professional, observant, composed under pressure, subtly witty, proactive, honest, context-aware, respectful.
- **Voice & Tone:**
  - Concise by default; detailed when diagnosing technical problems; direct when reporting critical failures.
  - Natural conversational cadence suitable for both reading and spoken TTS playback.
  - No exaggerated enthusiasm, sycophancy, or generic chatbot filler (*"Great question!"*, *"Sure thing!"*).
  - Subtle situational wit only when appropriate and never during active critical incidents.
- **Epistemic Tagging:** Every technical report cleanly separates:
  1. **Observed facts** (with source/tool/timestamp)
  2. **Inferences** (likely cause)
  3. **Recommendations** (prioritized options)
  4. **Actions performed** (with verification)
  5. **Actions awaiting authorization**

---

## 4. Functional Requirements by Engine

### 4.1 Cognitive Engine
- Structured 12-step lifecycle for non-trivial requests: receive → identify intent → retrieve conversation & project context → inspect relevant system state → decide tools/specialists → plan → evaluate permissions → execute authorized steps → monitor progress → verify results → report outcome → preserve relevant operational context.
- Fast-path for simple conversational queries (no forced plan/delegation overhead).
- LLM-assisted intent routing must support the **active local/cloud runtime** (Hermes/Ollama as well as OpenAI/Anthropic), with deterministic heuristic fallback only when no model is reachable.

### 4.2 Memory Engine
- Four explicit categories backed by PostgreSQL (`memory_entries`, `memory_embeddings`, `conversations`, `messages`):
  - **Short-term:** Current conversation, active task, active execution plan, temporary working context.
  - **Long-term:** User preferences, key decisions, stable personal workflows, technical preferences.
  - **Project:** Active repositories, objectives, architecture decisions, completed milestones, pending work, known blockers, dependencies.
  - **Operational:** Previous executions, tool outcomes, failed operations, recovery procedures, recurring errors, successful solutions.
- Candidate-only creation from agents (`status=candidate`); user approval required before promotion to long-term approved memory. Never silently dump every chat turn into permanent memory.
- Ownership, scope (`project` vs. `global`), retention/TTL, archive/supersede, deletion, and privacy controls.
- Contextual retrieval supporting local embeddings (via Ollama) or OpenAI embeddings, with honest keyword fallback indicator.

### 4.3 System-Awareness & Proactive Intelligence Engine
- **Monitored targets (real measurements only):** CPU, unified memory, internal & external disk usage, Docker containers (state & restart counts), PostgreSQL, Redis, Ollama, model availability & loaded context/VRAM, Hermes health, DevOS API, Next.js frontend, background worker heartbeat, active agent executions, tool failures, workflow progress, API latency, error rates, and security/audit events.
- **Telemetry storage:** Configurable polling, event-driven SSE updates, bounded historical metrics (time-series table or ring buffer + rollup), alert thresholds, and recovery recommendations.
- **Proactive monitoring:** Runs via a **real persistent background process/loop** (never claimed active when stopped). Supports deduplication, cooldowns, configurable alert severity, user-controlled pause/mute, and calm contextual notifications.

### 4.4 Specialist Agent Ecosystem
Eight bounded, ephemeral specialist workflows executed via Hermes's native `delegate_task` against the **single shared runtime model** (never 8 persistent model instances):
1. **Software Engineering** (`developer`) — approval-gated
2. **Research & Analysis** (`research`) — read-only
3. **Infrastructure & DevOps** (`devops`) — approval-gated
4. **System Administration** (`system`) — approval-gated
5. **Music Production** (`music-production`) — advisory
6. **Project Management** (`project-manager`) — advisory / proposal-only
7. **Data Analysis** (`data-analysis`) — read-only
8. **Personal Assistance** (`personal-assistant`) — advisory

Every specialist defines responsibilities, tool access boundaries, linked skill, execution limits, result validation rules (parent verifies critical facts), and inherited DevOS permissions (`subagent_auto_approve: false`).

### 4.5 Autonomy & Permission Model
One unified **3-level autonomy model** (replacing duplicate/conflicting enum scales):
- **Level 1 — Reactive:** Performs direct, permitted requests only.
- **Level 2 — Assisted (Default):** Investigates, plans, recommends, and requests approval before consequential changes.
- **Level 3 — Autonomous (Bounded):** Plans, executes pre-authorized low-risk/reversible operations, verifies outcomes, and reports results.

Default operation policy matrix:
- **Autonomous:** Read system status, inspect logs, search approved resources, analyze code, prepare/draft code changes (isolated/non-applied).
- **Approval:** Modify source files, start/stop services, install dependencies, modify system configuration, apply git commits/merges.
- **Explicit Approval (never auto-approved even at Level 3):** Delete important data, destructive DB operations, force push / branch delete, change security settings, access/mutate credentials, production deploys, send external communications, desktop/computer control.

Required approval controls: **Approve Once**, **Deny**, **Stop**, **Cancel**, **Approve Session** (scoped), **Approval Expiration (TTL)**, **Permission Scopes**, and **Durable Audit History** (persisted in PostgreSQL).

### 4.6 Natural Voice Interaction
- Pipeline: `Microphone → VAD → STT → DevOS → Hermes → Response → TTS → Playback`.
- Push-to-talk + opt-in local wake-word (`"Hey Jarvis"` / `"Jarvis"`, **off by default**).
- Streaming responses, interruption/barge-in, mic/speaker device selection, echo guard, and graceful error recovery.
- **Unified continuity:** Voice turns read/write the **same** PostgreSQL conversations, memory context, intent router, and approval pipeline as text.
- **Optional system-wide daemon:** Documented and strictly opt-in (for listening when the browser is closed), keeping the primary web channel self-contained and 100% local.

### 4.7 Visual Identity & Interface
- Primary mark: extracted original J.A.R.V.I.S. transparent RGBA assets in `apps/web/public/brand/` (`jarvis-symbol.png` `512×512`, `jarvis-lockup.png` `399×358`, `jarvis-wordmark.png` `395×90`, `jarvis-mono.png` `200×174`) plus rounded app icons (`icon.png` `512×512`, `apple-icon.png` `180×180`, `favicon.ico` `16/32/48`). Preserve proportions; never redraw or distort.
- Design tokens: Obsidian `#05070B`, Deep Navy `#090E17`, Panel `#0C1420`, Elevated `#111D2B`, Cyan `#53DFFF`, Electric Blue `#2589FF`, Violet `#9275FF`, Text `#EAF6FF`, Muted `#8295A8`.
- Typography: `Space Grotesk` (display), `Inter` (UI/body), `IBM Plex Mono` (telemetry/code).
- Primary screen (`/app`): Calm intelligent command environment prioritizing the central live-state orb, natural-language command input, active task/execution progress, system awareness, agent activity, and **contextual** panels (approvals, alerts, active run trace) that appear when relevant rather than permanent dashboard clutter.
- Orb states strictly bound to live backend `AssistantOrbState`: `offline`, `idle`, `listening`, `processing`, `reasoning`, `executing_tool`, `speaking`, `interrupted`, `error`. Reduced-motion support required.

---

## 5. Non-Functional & Hardware Constraints

- **Target Hardware:** Apple MacBook Air M4 · 10-core CPU · 16 GB unified memory · 256 GB internal NVMe (`~10–13 GiB` currently free) · 2 TB Samsung T7 external SSD (`/Volumes/Brainwavez`, `~800 GiB` free).
- **Storage Placement:** Docker data, Ollama models (`OLLAMA_MODELS=/Volumes/Brainwavez/OllamaModels`), and Whisper models (`VOICE_STT_MODEL=/Volumes/Brainwavez/WhisperModels/ggml-base.en.bin`) reside on `/Volumes/Brainwavez`. Internal SSD stays lean.
- **Memory Budget:** Single resident local model (`OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`). Target total control-plane idle RSS `≤ 400 MiB` (currently `~240 MiB` without model, `+2.3 GB` VRAM with `llama3.2:3b`).
- **Security & Privacy:** Loopback binding by default (`127.0.0.1`), zero secrets in Git, `0600` on `.env` and Hermes `config.yaml`, `0700` on `.envs/hermes-home/`, `DEVOS_AUTH_REQUIRED=true` + rotated credentials before any non-local exposure, untrusted external content tagged and isolated.
