# Hermes MCP Bridge & J.A.R.V.I.S. Skills

## MCP Architecture (Single Owner)

Hermes Agent's native MCP client (`mcp==2.3.0`) owns all MCP connections and tool execution. DevOS does **not** run a competing MCP client.

### DevOS MCP Server (`packages/devos-mcp/server.py`)

A lightweight stdio MCP server using `mcp.server.mcpserver.MCPServer` (the `mcp 2.x` successor to `FastMCP`) and `httpx`. It proxies exclusively to DevOS's authenticated internal control-plane endpoints (`http://127.0.0.1:8100/api/v1/jarvis/internal/*`) using `X-DevOS-Internal-Token`:

| MCP Tool | DevOS Endpoint | Risk Tier | Description |
| --- | --- | --- | --- |
| `devos_health` | `GET /api/v1/jarvis/internal/health` | Read-only | Aggregated DevOS runtime & service health |
| `devos_telemetry` | `GET /api/v1/jarvis/internal/telemetry` | Read-only | Host CPU, memory, and disk metrics |
| `devos_models` | `GET /api/v1/jarvis/internal/models` | Read-only | Available local Ollama / routed models |
| `devos_memory_search` | `POST /api/v1/jarvis/internal/memory/search` | Read-only | Search authorized DevOS memory |
| `devos_memory_propose` | `POST /api/v1/jarvis/internal/memory/propose` | Reversible | Propose a memory entry (subject to DevOS approval) |

No raw database access, no credential reads, and no destructive endpoints are exposed.

To enable it in Hermes, uncomment the `mcp_servers.devos` block in `.envs/hermes-home/config.yaml` and set `DEVOS_INTERNAL_TOOL_TOKEN` in both DevOS and Hermes environments.

## Curated J.A.R.V.I.S. Skills (`config/hermes/skills/`)

Loaded natively by Hermes via `external_dirs: ["${DEVOS_REPO_ROOT}/config/hermes/skills"]` (verified live: `48` total skills loaded, including all 6 curated skills below). When Hermes is offline or disabled, `GET /api/v1/jarvis/hermes/skills` returns these 6 local definitions so the UI remains accurate without faking live status.

1. `personal-assistant` — Daily planning, task management, reminders, meeting prep, general research.
2. `developer` — Repo analysis, code review, debugging, tests, docs, git workflows, architecture.
3. `research` — Web research, source comparison, technical synthesis, structured reports.
4. `system-admin` — Runtime diagnostics, service monitoring, log analysis, Docker/resource inspection.
5. `music-production` — Dark psytrance arrangement, BPM/key, sound design, Ableton workflow, feedback.
6. `devos-management` — DevOS runtime health, agent status, model management, MCP checks, config help.

### Safety Rules for Skills

- Skills are **instructions and workflows, never permission bypasses**.
- Hermes uses progressive disclosure so irrelevant skills do not consume the context window.
- Never auto-install unreviewed third-party skills; inspect every `SKILL.md` before enabling.
