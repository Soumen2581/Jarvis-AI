# J.A.R.V.I.S. Runtime Activation Report (Phase 1)

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Base commit:** `1306fa2`
- **Overall activation status:** **PARTIAL** — DevOS API, Next.js frontend, Hermes Agent (`v1.0.6`), Hermes API authentication, curated skills, and DevOS MCP connectivity are all **VERIFIED** live on loopback. Full end-to-end execution and persistence remain **BLOCKED** by two external prerequisites: (1) unmounted external drive (Docker / PostgreSQL / Redis offline), and (2) no configured inference model or cloud provider API key.

> No secret values were printed, logged, or committed. All newly generated keys (`HERMES_API_KEY`, `DEVOS_INTERNAL_TOOL_TOKEN`, 64 hex chars each) were written exclusively to gitignored `.env` (`chmod 600`).

---

## 1. Dependency Classification Matrix

| Dependency | Status | Evidence / Live Probe |
| --- | --- | --- |
| Git repo & branch | **VERIFIED** | Clean `feat/jarvis-integration` at `1306fa2` before Phase 1 edits. |
| Hermes Agent runtime (`127.0.0.1:8642`) | **VERIFIED** | Running via isolated `.envs/hermes/bin/hermes gateway run` (PID `61877`, `~406 MB` RSS). `GET /health` → `200 ok`. `scripts/hermes start` duplicate guard confirmed (`Hermes is already running`). |
| Hermes API authentication | **VERIFIED** | Unauthenticated `GET /v1/models` → `HTTP 401`; Bearer-authenticated `GET /v1/models` → `HTTP 200` (`jarvis-hermes`). `GET /health/detailed` → `HTTP 200`. |
| Hermes isolated Python environment | **VERIFIED** | `.envs/hermes/bin/python` (Python `3.14.0`, 87 packages); `apps/api/.venv` untouched. |
| Hermes curated skills | **VERIFIED** | `GET /api/v1/jarvis/hermes/skills` → `HTTP 200`, `source: "hermes"`, `48` total skills, including all 6 curated J.A.R.V.I.S. skills (`personal-assistant`, `developer`, `research`, `system-admin`, `music-production`, `devos-management`). |
| Active runtime selection | **VERIFIED** | `JARVIS_AGENT_RUNTIME=hermes`, `HERMES_ENABLED=true`. `/api/v1/jarvis/health` reports `active_runtime: "hermes"`, `flags.hermes_enabled: true`, `flags.openjarvis_enabled: false`. No competing OpenJarvis runtime running. |
| DevOS API (`127.0.0.1:8100`) | **VERIFIED** | Restarted stale PID `53067` (pre-`1306fa2`, confirmed cwd `apps/api`). Fresh uvicorn PID `61778` (`~126 MB` RSS) on `127.0.0.1:8100`. |
| DevOS `/api/v1/jarvis/*` endpoints | **VERIFIED** | `/health` → `200` (`degraded` due to offline Postgres/Redis, `hermes: ok` in `1.55 ms`, `ollama: ok` in `2.01 ms`), `/flags` → `200`, `/models` → `200`, `/hermes/status` → `200` (`25` endpoints), `/hermes/skills` → `200`, `/hermes/toolsets` → `200` (`23` built-in entries), `/hermes/runs/does-not-exist` → `404` (clean Hermes error proxy). |
| DevOS internal tool token | **VERIFIED** | Configured `DEVOS_INTERNAL_TOOL_TOKEN` (note: fixed 3 doc typos that previously wrote `DEVOS_INTERNAL_TOKEN`). `GET /api/v1/jarvis/internal/telemetry` → `403` (no header), `403` (wrong token), `200` (`platform=Darwin`, valid `X-DevOS-Internal-Token`). |
| DevOS MCP server (`packages/devos-mcp/server.py`) | **VERIFIED** | Enabled in `.envs/hermes-home/config.yaml` using `${DEVOS_REPO_ROOT}` and `${DEVOS_INTERNAL_TOOL_TOKEN}` (no plaintext secrets). `hermes mcp list` shows `devos` enabled. `hermes mcp test devos` → `Connected (678ms)`, `5` tools discovered (`devos_health`, `devos_telemetry`, `devos_models`, `devos_memory_search`, `devos_memory_propose`). Live stdio MCP client calls to `devos_telemetry` and `devos_health` returned `HTTP 200` from DevOS API. *(Note: `/v1/toolsets` lists Hermes's 23 static toolsets; `devos` MCP tools are registered via `mcp_servers` and verified by `hermes mcp test devos`.)* |
| Next.js frontend (`127.0.0.1:3100`) | **VERIFIED** | Restarted stale PID `55696` (pre-`1306fa2`, confirmed cwd `apps/web`). Fresh production `next-server v16.4.6` PID `61829` (`~121 MB` RSS) bound to `127.0.0.1:3100`. `GET /`, `/app`, `/agents` all returned `HTTP 200`. |
| Ollama daemon (`127.0.0.1:11434`) | **VERIFIED** (daemon only) | Single shared Homebrew daemon (`ollama 0.40.21`, PID `42416`, `~17 MB` RSS). `GET /api/version` → `200`. No second Ollama started. |
| Model provider & available models | **BLOCKED** | Ollama `/api/tags` returns `{"models": []}`. In `.env`, `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` are empty; no `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `XAI_API_KEY`, or `GROQ_API_KEY` is set in the shell environment. Hermes `/health/detailed` reports `model: degraded`. No large Ollama model was downloaded automatically. |
| External drive & Docker daemon | **BLOCKED** | `/Volumes` contains only `MAC HD` and `Recovery`; `diskutil list external` returned empty. Docker socket `unix:///Users/brainwavez/.docker/run/docker.sock` does not exist (daemon not running). Did **not** relocate Docker storage or start Docker. |
| PostgreSQL (`postgres_data` volume) | **BLOCKED** | Port `5432` not listening; `/api/v1/jarvis/health` reports `postgres: offline` (`ConnectionRefusedError`). Existing volume untouched. Alembic migration check could not run without a live database. |
| Redis (`redis_data` volume) | **BLOCKED** | Port `6379` not listening; `/api/v1/jarvis/health` reports `redis: offline`. Existing volume untouched. |
| Local disk headroom | **PARTIAL** | `/System/Volumes/Data` is at `93%` (`15 GiB` free of `228 GiB`). Hermes `/health/detailed` flags `disk: degraded (93.6%, 15.58 GB free)`. |

---

## 2. Exact Changes Applied in Phase 1

1. **`.env` (gitignored, `chmod 600`):** Added without overwriting existing keys:
   - `JARVIS_AGENT_RUNTIME=hermes`
   - `HERMES_ENABLED=true`
   - `HERMES_HOST=127.0.0.1`
   - `HERMES_PORT=8642`
   - `HERMES_BASE_URL=http://127.0.0.1:8642`
   - `HERMES_TIMEOUT_SECONDS=180`
   - `HERMES_API_KEY` (generated via `secrets.token_hex(32)`)
   - `DEVOS_INTERNAL_TOOL_TOKEN` (generated via `secrets.token_hex(32)`)
2. **`.envs/hermes-home/config.yaml` (gitignored):** Uncommented `mcp_servers.devos` referencing `${DEVOS_REPO_ROOT}/.envs/hermes/bin/python`, `${DEVOS_REPO_ROOT}/packages/devos-mcp/server.py`, `DEVOS_API_URL=http://127.0.0.1:8100`, and `DEVOS_INTERNAL_TOOL_TOKEN=${DEVOS_INTERNAL_TOOL_TOKEN}`.
3. **Documentation typo fix:** Updated `DEVOS_INTERNAL_TOKEN` → `DEVOS_INTERNAL_TOOL_TOKEN` in:
   - `docs/architecture/HERMES_RUNTIME_SETUP.md`
   - `docs/architecture/HERMES_MCP_AND_SKILLS.md`
   - `docs/architecture/JARVIS_PHASE_3_IMPLEMENTATION_PLAN.md`
   so docs match `apps/api/app/core/config.py`, `packages/devos-mcp/server.py`, `.env.example`, and `config/hermes/config.yaml.example`.
4. **Services restarted / started (loopback-only):**
   - Stopped stale pre-`1306fa2` DevOS API (`53067`) and Next.js (`55677`/`55696`).
   - Started DevOS API on `127.0.0.1:8100` (PID `61778`).
   - Started Next.js production server on `127.0.0.1:3100` (PID `61829`).
   - Started Hermes Agent gateway on `127.0.0.1:8642` (PID `61877`) with `.envs/hermes-home/hermes.pid` tracking.
5. **Test isolation & loop-safe HTTP pool fix (discovered by re-running `pytest` against activated `.env`):**
   - Keyed `_shared_hermes_clients` in `apps/api/app/integrations/hermes/client.py` by `(base_url, id(loop))` so `httpx.AsyncClient` instances are never reused across closed event loops.
   - Passed `_env_file=None` (and `monkeypatch.delenv` for `HERMES_*` / `JARVIS_AGENT_RUNTIME`) in `apps/api/tests/test_hermes_integration.py` and `apps/api/tests/test_jarvis_p1_p2_integration.py` so unit tests stay isolated from live `.env` activation.
   - Re-ran `pytest` (`70 passed in 1.10s`) and `ruff check` (`0` errors).

---

## 3. Notable Findings During Verification

- **SQLite 3.50.4 WAL warning:** Hermes logged a warning that Python `3.14.0`'s bundled SQLite `3.50.4` is vulnerable to a WAL-reset corruption bug and skips WAL mode (`state.db` runs in rollback-journal mode). Non-fatal and worth tracking; canonical conversation persistence remains on PostgreSQL once restored.
- **CORS origin note:** `.env` has `API_CORS_ORIGINS=http://localhost:3100` (left untouched). Use `http://localhost:3100` in the browser (or append `,http://127.0.0.1:3100` if browsing by IP).
- **Docker Desktop settings file:** macOS TCC denied direct read of `~/Library/Group Containers/group.com.docker/settings-store.json` (`Operation not permitted`), so the exact configured external disk image path could not be read from disk.

---

## 4. Actions Required to Unblock Full End-to-End Execution

1. **Restore PostgreSQL & Redis (persistence):**
   - Connect and mount the external drive hosting Docker storage.
   - Start Docker Desktop and verify `docker info` reports your external `DockerRootDir` and existing `postgres_data` / `redis_data` volumes (`docker volume ls`).
   - Start the existing containers without recreating volumes:
     ```bash
     cd ~/Projects/devos
     ./scripts/devos up
     ./apps/api/.venv/bin/alembic -c apps/api/alembic.ini current
     ```
2. **Configure an inference model provider (cloud recommended first for 64K context):**
   - Add one valid provider key to `.env` (for example `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY`), and uncomment/set the matching `model:` block (`provider`, `base_url`, `default`) in `.envs/hermes-home/config.yaml`.
   - Restart Hermes (`./scripts/hermes restart` or restart the background `scripts/hermes run` process).
   - *(Alternative local mode: free disk space if needed, pull a small tool-calling Ollama model, set `model.default` in `.envs/hermes-home/config.yaml`, and benchmark KV-cache memory against 16 GB unified RAM.)*
