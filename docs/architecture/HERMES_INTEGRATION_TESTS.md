# Hermes Integration Test Matrix & Results

All results below reflect commands **actually executed** on `feat/jarvis-integration`.

## Passed Automated & Verification Checks

| Check | Command | Result |
| --- | --- | --- |
| Hermes process manager syntax | `bash -n scripts/hermes` | Passed |
| Hermes live gateway smoke test | Ephemeral `API_SERVER_KEY` + `./scripts/hermes start` → `/health`, `/v1/models` (401 unauth / 200 auth), `/v1/capabilities` (25 endpoints), `/v1/skills` (48 skills incl. all 6 curated), `./scripts/hermes stop` | Passed (`386 MB` RSS at boot) |
| DevOS MCP server import (`mcp 2.3.0`) | `.envs/hermes/bin/python` loading `packages/devos-mcp/server.py` | Passed (`devos-control-plane`) |
| Backend Hermes + JARVIS unit/route tests | `.venv/bin/pytest -q tests/test_hermes_integration.py tests/test_jarvis_phase*.py tests/test_jarvis_p0_hardening.py tests/test_jarvis_p1_p2_integration.py tests/test_dag.py` | **70 passed** in `1.05s` |
| Backend lint | `.venv/bin/ruff check --ignore B008 ...` (all new/edited Hermes files) | Passed (`0` errors) |
| Frontend lint | `npx eslint` on all 6 edited `apps/web/src` files | Passed (`0` errors) |
| Frontend production build | `npm run build` (Next.js 16.4.6 + TypeScript) | Passed (`0` errors) |

### What `tests/test_hermes_integration.py` Covers

- Fail-closed `HERMES_API_KEY` validation when `HERMES_ENABLED=true`; derived `HERMES_BASE_URL`.
- `resolve_active_runtime_name` / `resolve_agent_runtime` (`auto` prefers `hermes`, prevents dual orchestration, respects explicit overrides).
- `session_key_for_conversation` mapping (`devos-conv-{id}`).
- `map_hermes_event` and `publish_hermes_event` (orb transitions, `message.delta` ring-buffer filtering).
- `HermesClient` lifecycle over `httpx.MockTransport` (`health`, `list_models`, `list_skills`, `create_run` headers, SSE `stream_run_events`, `submit_approval`, `steer_run`, `stop_run`, `401` auth error, malformed JSON, timeout, `close_shared_hermes_clients`).
- `collect_runtime_health` reporting `hermes` service status and `active_runtime`.
- FastAPI routes `/api/v1/jarvis/hermes/status`, `/skills` (all 6 curated skills when disabled), and `/runs` (`503` when disabled).

## Blocked End-to-End Tests (Not Yet Run)

The following live E2E steps are **blocked by environment state** (not skipped silently):

1. **PostgreSQL & Redis persistence:** External drive containing Docker images is unmounted; Docker daemon is offline.
2. **Live LLM reasoning, tool calling, streaming answer, and approval execution:** No Ollama model is installed (`0` models, `15 GiB` free disk), and no cloud provider API key is configured.
3. **Live Hermes ↔ DevOS authenticated run:** Root `.env` does not yet have `HERMES_ENABLED=true` / `HERMES_API_KEY` (and `API_CORS_ORIGINS` only lists `http://localhost:3100`, not `http://127.0.0.1:3100`).
