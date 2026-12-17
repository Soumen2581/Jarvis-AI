# J.A.R.V.I.S. Phase 3 Implementation Plan & Go-Live Checklist

## Completed in This Milestone

- **Phase A (Audit):** Audited `NousResearch/hermes-agent@v1.0.6` (`facb9eb4`), `api_server.py` (25 endpoints), Python `3.11–3.14` compatibility, `mcp 2.3.0` (`MCPServer`), and M4 16 GB / 64K context constraints.
- **Phase B (Install & Process Mgmt):** Isolated `.envs/hermes` virtualenv + `.envs/hermes-src`, `scripts/hermes` PID-locked lifecycle manager, loopback-only `127.0.0.1:8642` config, verified live boot/stop.
- **Phase C (Provider Config):** Configured Ollama (`http://127.0.0.1:11434/v1`) and commented cloud fallback in `config/hermes/config.yaml.example`; documented 64K context caveat without downloading large models.
- **Phase D (DevOS Adapter):** `apps/api/app/integrations/hermes/`, `AgentRuntime` abstraction (`agent_runtime.py`), `/api/v1/jarvis/hermes/*` routes, `config.py` fail-closed settings, `system_health.py` probe, `main.py` shutdown cleanup + dual-orchestrator guard.
- **Phase E (MCP & Skills):** `packages/devos-mcp/server.py` (`mcp 2.3.0`), 6 curated skills in `config/hermes/skills/`, `config/hermes/SOUL.md`.
- **Phase F (Memory & Session Contract):** `devos-conv-{id}` session mapping, `user_profile_enabled: false`, `devos_memory_propose` boundary documented and wired.
- **Phase G (J.A.R.V.I.S. UI):** Added `api.jarvis.hermes` client, new SSE event subscriptions, `ContextPanel` runtime/tool/approval indicators, `AgentNetwork` runtime-aware topology, `CommandOverview` active runtime badge, and `AgentCenter` Hermes runtime + curated skills + run/stop/approval controls.
- **Phase H (Voice):** Preserved existing browser → DevOS voice API → SSE → TTS architecture; voice remains routed strictly through DevOS with always-on listening disabled by default.
- **Phase I (Automated Tests & Docs):** 70 passing backend tests, clean ruff/eslint/Next.js build, 6 architecture docs.

## Remaining Go-Live Steps (User-Gated)

1. Mount the external drive and start Docker, then bring up existing PostgreSQL & Redis via `docker compose up -d` (never recreate/delete volumes).
2. Add `HERMES_ENABLED=true`, `HERMES_API_KEY=$(openssl rand -hex 32)`, and `DEVOS_INTERNAL_TOOL_TOKEN=$(openssl rand -hex 32)` to root `.env` (and optionally add `http://127.0.0.1:3100` to `API_CORS_ORIGINS`).
3. Choose an inference provider:
   - **Local:** Free disk space if needed and pull a tool-calling Ollama model sized for 16 GB unified memory, then benchmark latency & KV-cache memory.
   - **Cloud (recommended for full 64K agentic context):** Set an API key (e.g., `OPENROUTER_API_KEY`) and uncomment the fallback block in `.envs/hermes-home/config.yaml`.
4. Uncomment `mcp_servers.devos` in `.envs/hermes-home/config.yaml`.
5. Run `./scripts/hermes start`, restart DevOS API (`8100`) and Next.js (`3100`), open `/app` and `/agents`, and run a live E2E task (message → stream → tool call → approval → stop → reload to verify PostgreSQL persistence).
