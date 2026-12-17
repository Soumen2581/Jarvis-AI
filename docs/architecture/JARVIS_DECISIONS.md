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

---

## Resolved Pre-Flight Decisions (Confirmed by User, 2026-12-17)

1. **Git checkpoint:** Create branch `feat/jarvis-integration` and commit existing Phase 4.5–9 M4 baseline work before modifying application code.
2. **`isair/jarvis` license:** Confirmed **personal/non-commercial use only**. Proceed with `isair/jarvis` behind `VOICE_DAEMON_ENABLED=false` (noting macOS 26+/27 dictation limitation).
3. **Local runtime / disk budget (13 GiB free):** Build Phases 1–5 with mocked/unit tests first; defer installing Ollama, local models, and upstream venvs until disk space is freed.
