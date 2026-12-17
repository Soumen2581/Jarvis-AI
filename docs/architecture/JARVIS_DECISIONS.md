# DevOS JARVIS — Architectural Decisions (ADR-015 Series)

**Date:** 2026-12-17  
**Status:** Accepted (Phase 0 Pre-Flight Confirmed)

---

## D1. Control Plane vs Intelligence Plane Split
- **Decision:** DevOS FastAPI (`8100`) remains the sole application control plane (auth, Postgres, conversations, memory, approvals, budgets, API gateway). OpenJarvis (`8000`) is the intelligence plane (agents, MCP, reasoning, traces). The browser **never** calls OpenJarvis (`8000`) or Ollama (`11434`) directly.
- **Rationale:** Preserves DevOS's Phase 4.5–9 security boundaries, RBAC, approval workflows, and DB-backed budget accounting without duplicating them inside OpenJarvis.

## D2. Single Shared Ollama Runtime
- **Decision:** One host Ollama daemon at `http://127.0.0.1:11434`. All inference flows `DevOS → OpenJarvis → Ollama`. DevOS may call Ollama's read-only metadata endpoints (`/api/tags`, `/api/ps`) for health/discovery only.
- **Rationale:** Host has 16 GB unified memory and 13 GiB free disk. Multiple daemons or duplicate model stores would cause OOM/VRAM thrashing and disk exhaustion.

## D3. Memory Ownership (Prevent Double Injection)
- **Decision:** DevOS Postgres (`memory_entries` + `memory_embeddings` + `ContextAssembler`) is the canonical memory store. Set `agent.context_from_memory = false` in OpenJarvis's `config.toml` and disable `isair/jarvis` memory/diary writes as primary state.
- **Rationale:** Verified in `openjarvis/server/routes.py` that OpenJarvis injects its own memory into `/v1/chat/completions` when enabled. Dual memory systems create split-brain recall and bypass DevOS's approval/untrusted-data boundaries.

## D4. Voice Routing Through DevOS (OpenAI-Compatible Shim)
- **Decision:** Expose `/api/v1/compat/v1/{models,chat/completions}` and `POST /api/v1/voice/events` on DevOS (`8100`) and point `isair/jarvis` there instead of directly to OpenJarvis (`8000`).
- **Rationale:** `isair/jarvis` natively speaks OpenAI-compatible HTTP (`llm_provider: "openai_compatible"`). Routing it through DevOS's shim ensures voice turns enter `AssistantService`, persist in `conversations`, obey auth/approvals, and still let OpenJarvis handle inference and agents.
- **Rev 2 Implementation Gap:** `apps/api/app/api/v1/compat.py` currently calls `ModelRouter` directly (bypassing `AssistantService`, `conversations` persistence, and `ContextAssembler`) and drops `payload.tools`. See P0-3 in `JARVIS_INTEGRATION_PLAN.md` and D14 below.

## D5. Isolated Python Environments & CLI Wrappers
- **Decision:** Three separate Python environments + explicit wrappers in `scripts/`:
  1. `apps/api/.venv` → `scripts/devos` (existing DevOS API)
  2. `.envs/openjarvis` (Python 3.12 via `uv`) → `scripts/openjarvis`
  3. `.envs/voicejarvis` (Python 3.12 via `uv`) → `scripts/voicejarvis`
- **Rationale:** Verified hard incompatibilities:
  - Host default Python is `3.14.0`, while OpenJarvis requires `>=3.11,<3.14`.
  - `isair/jarvis` pins `numpy<2.0.0`, `pydantic>=2.11,<2.14`, `av>=11,<13`, `setuptools<81`.
  - Both OpenJarvis and `isair/jarvis` use the `jarvis` CLI name.

## D6. Centralized MCP Ownership
- **Decision:** OpenJarvis (`openjarvis.mcp.loader`) owns all MCP server connections and lifecycle via `config/openjarvis/mcp_servers.json`. `isair/jarvis` has `mcps: {}`. DevOS does not open separate MCP connections; it layers permission/approval metadata on top of tools discovered from OpenJarvis.
- **Rationale:** Eliminates duplicate MCP server processes, conflicting tool names, and inconsistent approval enforcement.

## D7. Real-Time Transport
- **Decision:** Extend DevOS's existing **SSE** pattern with a single multiplexed stream (`GET /api/v1/jarvis/stream`) carrying assistant state, voice events, execution updates, and relayed OpenJarvis `WS /v1/agents/events` events.
- **Rationale:** DevOS already uses SSE for executions and assistant turns. Reusing SSE avoids running a second competing real-time protocol in the browser while still consuming OpenJarvis's native WebSocket internally on the backend.

## D8. Feature Flags (Safe-by-Default)
- **Decision:** `OPENJARVIS_ENABLED`, `VOICE_DAEMON_ENABLED`, `WAKE_WORD_ENABLED`, `DESKTOP_ACTIONS_ENABLED`, and `AUTONOMOUS_EXECUTION_ENABLED` all default to `false`.
- **Rationale:** Existing DevOS behavior and tests stay 100% intact until each subsystem is installed, configured, and verified.

## D9. UI Component Library & Performance
- **Decision:** Use ReactBits **TS-TW** free components copied into `apps/web/src/components/reactbits/` via `npx shadcn@latest add @react-bits/<Name>-TS-TW`. Use `SignalOrb` for the state-driven orb and a single lazy-loaded `Aurora` background. Respect `prefers-reduced-motion`.
- **Rationale:** Zero vendor lock-in package, full TypeScript/Tailwind 4 compatibility, and verified free catalog availability. One animated background keeps M4 16 GB fanless/cool and readable.

## D10. OpenJarvis Model Costing in DevOS Budget Engine
- **Decision:** Local Ollama models served through OpenJarvis are explicitly tagged in `ModelRegistry` with `pricing_source = "local_ollama_zero_marginal"` and `input_price_per_1k = 0.0`, `output_price_per_1k = 0.0` (only when confirmed local — unknown/cloud models retain conservative `AI_UNKNOWN_TOKEN_COST_USD_PER_1K`).
- **Rationale:** Prevents DevOS's conservative unknown-pricing guard from falsely blocking free local Ollama inference while keeping token/latency telemetry and hard caps for cloud/unknown models.
- **Rev 2 Implementation Gap:** `build_local_model_spec()` is defined in `model_routing.py` but never called by `ModelRouter` or `discover_models()`. Amended by D15 to require exact Ollama `/api/tags` confirmation before marking `is_local=True`.

---

## Rev 2 Amendments (Principal Architect Audit, 2026-12-17)

## D11. Loopback-Only Binding & Fail-Closed Security Defaults
- **Decision:** Default `API_HOST=127.0.0.1` and bind `docker-compose.yml` ports to `127.0.0.1:` unless explicitly overridden. Refuse startup if `DEVOS_ENV != "development"` or `DEVOS_AUTH_REQUIRED=true` while `DEVOS_SECRET_KEY` is still the default placeholder. Require `OPENJARVIS_API_KEY` whenever `OPENJARVIS_ENABLED=true`. Reject `?access_token=` query parameters on all non-`/stream` endpoints (and prefer short-lived SSE tickets or `HttpOnly; SameSite=Lax` cookies for `/stream`).
- **Rationale:** Prevents unauthenticated LAN `operator` exposure, accidental token leakage in access logs/history, and local loopback access to unauthenticated OpenJarvis tool/model endpoints.

## D12. Infra-Only Docker Default Topology
- **Decision:** `scripts/devos up` starts `postgres` and `redis` only (`docker compose up -d postgres redis`); add `scripts/devos up-all` for full containerized runs. Host `api`/`web`/`worker` connect to `127.0.0.1`; containerized `api` (if used) must use `host.docker.internal` for Ollama/OpenJarvis and mount `./config:/config:ro` with an explicit `OPENJARVIS_MCP_CONFIG_PATH`. Parameterize `REDIS_PORT` and `WEB_PORT` in `docker-compose.yml`, and derive `OPENJARVIS_BASE_URL` from `OPENJARVIS_HOST`/`OPENJARVIS_PORT` unless explicitly set.
- **Rationale:** Eliminates immediate port `8100`/`3100` collision when following documented startup steps and fixes container-loopback unreachability to native macOS Metal Ollama and OpenJarvis.

## D13. Single-Model Residency & Disk Policy (16 GB M4 / 13 GiB Free)
- **Decision:** Configure Ollama with `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, and `OLLAMA_KEEP_ALIVE=10m` (tunable), and store weights on the external drive via `OLLAMA_MODELS=/Volumes/<drive>/ollama-models`. Default to heuristic intent routing (`JARVIS_LLM_INTENT=false`) when running local-only on 16 GB RAM unless a dedicated single model serves both intent and chat, preventing load/unload thrashing on every turn. Defer `chatterbox-tts` (PyTorch) in favor of `mlx-whisper` + `piper-tts` (or OpenJarvis/DevOS PTT) until disk/RAM headroom is confirmed.
- **Rationale:** With ~6.2 GiB already in use before Docker Desktop, only ~4–6 GiB remains for Ollama + voice. Multi-model swaps or PyTorch TTS alongside an 8B LLM will cause severe swap thrashing.

## D14. Single Canonical Voice Ingestion Path
- **Decision:** Do not execute the same user utterance through both `/api/v1/compat/v1/chat/completions` and `POST /api/v1/voice/events`. In the `isair/jarvis` integration, `/api/v1/compat/v1/chat/completions` (backed by `AssistantService`) is the sole execution/persistence path, while `/api/v1/voice/events` operates in telemetry-only mode (`dispatch=false`) unless an adapter explicitly uses `/voice/events` without `/compat/v1` (in which case a `conversation_id` is auto-created/bound per `session_id` and deduplicated via `client_request_id`).
- **Rationale:** Prevents duplicate LLM turns, duplicate conversation rows, and silent transcript drops when `conversation_id` is omitted.

## D15. Fail-Closed Local Pricing & Real Context Window
- **Decision:** Only mark `is_local=True` and attach `local_ollama_zero_marginal` (`$0.00/1k`) when a model's exact ID is verified in Ollama's `GET /api/tags` response (never when `owned_by` is `None`, `""`, or `"openjarvis"`). Populate `context_window` from Ollama `/api/show` metadata (or a conservative default such as `8192` capped by host memory policy), and forward per-request `max_output_tokens` and `temperature` from `ModelRouter` through `OpenJarvisProvider`.
- **Rationale:** Prevents paid cloud models proxied through OpenJarvis from bypassing DevOS budget caps as free local models, and prevents 32k KV-cache OOMs on 16 GB unified memory.

## D16. Consolidate Duplicate Flags, Policy Models & Real-Time Bus
- **Decision:**
  1. Enforce `DESKTOP_ACTIONS_ENABLED` (superseding/aliasing `COMPUTER_INTEGRATION_ENABLED`) and `AUTONOMOUS_EXECUTION_ENABLED` (superseding/gating `AUTONOMOUS_APPLY_WRITES`, defaulting safe-off).
  2. Replace name-regex-only tool classification with an explicit allow-list/manifest mapped to a single `ToolRisk` model (default-deny / `approval_required` for unknown tools; reclassify `fetch` as `external_side_effect`, not `read_only`).
  3. Back `JarvisEventHub` and cancellation tokens (`devos:cancel:<id>`) with Redis Pub/Sub when Redis is available, so multi-worker API and `app.workers.runner` share live state.
  4. Scope `GET /api/v1/jarvis/stream` events by principal/role (never broadcast raw operator voice transcripts to `viewer` subscribers).
  5. Maintain a single `devos-agents` manifest (consumed by both OpenJarvis and DevOS UI) instead of duplicating `CUSTOM_AGENT_BLUEPRINTS` in Python.
- **Rationale:** Eliminates split-brain behavior, false-safety flags, SSRF/privilege escalation, and cross-process state loss.

---

## Resolved Pre-Flight Decisions (Confirmed by User, 2026-12-17)

1. **Git checkpoint:** Create branch `feat/jarvis-integration` and commit existing Phase 4.5–9 M4 baseline work before modifying application code.
2. **`isair/jarvis` license:** Confirmed **personal/non-commercial use only**. Proceed with `isair/jarvis` behind `VOICE_DAEMON_ENABLED=false` (noting macOS 26+/27 dictation limitation).
3. **Local runtime / disk budget (13 GiB free):** Build Phases 1–5 with mocked/unit tests first; defer installing Ollama, local models, and upstream venvs until disk space is freed.
