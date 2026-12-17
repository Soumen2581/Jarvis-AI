# Hermes Agent Integration Architecture (DevOS → J.A.R.V.I.S.)

## Overview

Nous Research **Hermes Agent** (`v1.0.6`, commit `facb9eb4`, MIT) is integrated as the primary autonomous intelligence and agent execution engine inside DevOS → J.A.R.V.I.S.

This is a strict control-plane / execution-plane integration:

```text
USER
  ↓
J.A.R.V.I.S. FRONTEND (Next.js 16, apps/web)
  ↓  HTTP / SSE only (/api/v1/jarvis/*)
DEVOS CONTROL PLANE (FastAPI, apps/api)
  ├── Auth, operator gating, rate limiting, CORS, audit
  ├── PostgreSQL (conversations, user identity, long-term memory)
  ├── Redis (broker / realtime state)
  ├── Approval queue & tool risk policy
  └── AgentRuntime (HermesRuntime primary | OpenJarvisRuntime legacy | UnavailableRuntime)
         ↓  loopback HTTP/SSE + Bearer HERMES_API_KEY (127.0.0.1:8642)
HERMES AGENT RUNTIME (isolated .envs/hermes, gateway/platforms/api_server.py)
  ├── Reasoning loop, multi-step planning, retries, context management
  ├── Native skills (48 total; 6 curated J.A.R.V.I.S. skills via external_dirs)
  ├── Native MCP client (stdio/HTTP)
  │      └── packages/devos-mcp/server.py → /api/v1/jarvis/internal/*
  └── Model Provider
         ├── Single shared Ollama daemon (http://127.0.0.1:11434/v1)
         └── Optional cloud provider (OpenRouter / OpenAI / Anthropic, via env key)
```

The browser **never** connects directly to Hermes, Ollama, or MCP servers.

## Ownership Boundaries

| Concern | Owner | Notes |
| --- | --- | --- |
| Auth, identity, permissions | **DevOS** | Source of truth; operator-gated routes in `apps/api/app/api/v1/jarvis_hermes.py` |
| Conversations & durable app memory | **DevOS** (PostgreSQL) | Hermes SQLite does **not** replace PostgreSQL |
| Approval authority & risk policy | **DevOS** | Model cannot self-approve; approvals forwarded via DevOS |
| Frontend UI & voice I/O | **DevOS** | Browser → DevOS voice API → Hermes → DevOS SSE → TTS |
| Agent loop, planning, tool execution | **Hermes** | Via official `api_server.py` (aiohttp) |
| MCP client & tool connections | **Hermes** | Single MCP owner; DevOS exposes policy-checked tools via `packages/devos-mcp` |
| Reusable skills | **Hermes** | Curated in `config/hermes/skills/` |
| Local model inference | **Ollama** | Single shared Homebrew daemon on `127.0.0.1:11434` |

## Runtime Selection (`AgentRuntime`)

Implemented in `apps/api/app/services/agent_runtime.py`:

- `JARVIS_AGENT_RUNTIME=auto` (default): selects `hermes` when `hermes_configured` is true, else `openjarvis` when `openjarvis_configured` is true, else `unavailable`.
- `JARVIS_AGENT_RUNTIME=hermes`: selects `hermes` only (never silently switches to OpenJarvis).
- `JARVIS_AGENT_RUNTIME=openjarvis`: legacy rollback mode.
- `OpenJarvisWSRelay` in `apps/api/app/main.py` only starts when `resolve_active_runtime_name(cfg) == "openjarvis"`, preventing two competing orchestrators from running simultaneously.

## DevOS Adapter & API Contract

- **Adapter:** `apps/api/app/integrations/hermes/` (`client.py`, `events.py`, `models.py`, `exceptions.py`).
- **Session mapping:** `session_key_for_conversation(conv_id)` → `devos-conv-{conv_id}` passed via `X-Hermes-Session-Key` (requires `API_SERVER_KEY`).
- **Event mapping:** `map_hermes_event` translates Hermes SSE events (`run.*`, `tool.*`, `subagent.*`, `approval.*`, `message.delta`) into stable DevOS SSE events (`agent.*`) and `AssistantOrbState` transitions. Per-token `message.delta` updates orb state without flooding the global `JarvisEventHub` ring.
- **DevOS routes (`/api/v1/jarvis/hermes/*`):** `GET /status`, `GET /skills`, `GET /toolsets`, `POST /runs`, `GET /runs/{id}`, `GET /runs/{id}/events`, `POST /runs/{id}/approval`, `POST /runs/{id}/steer`, `POST /runs/{id}/stop`.

## Specialist Delegation & Memory Ownership

- **Specialists:** Use Hermes's native subagent/delegation capabilities against shared model infrastructure — **not** 6 separate heavyweight model processes.
- **Memory:** `config/hermes/config.yaml.example` sets `memory_enabled: true` (agent scratchpad/session continuity) and `user_profile_enabled: false` (so DevOS remains the sole owner of user profile and long-term preferences). Hermes proposes durable memory writes through `devos_memory_propose`, which DevOS controls and approves.
