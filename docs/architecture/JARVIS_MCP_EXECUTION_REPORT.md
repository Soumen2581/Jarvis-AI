# J.A.R.V.I.S. MCP & DevOS Tools Execution Report (Phase 3)

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Base commit:** `d2a598f`
- **MCP Server:** `packages/devos-mcp/server.py` (`devos-control-plane`, `mcp==2.3.0`, protocol `2025-11-25`, stdio transport)
- **Hermes Config:** `.envs/hermes-home/config.yaml` (`mcp_servers.devos`, referencing `${DEVOS_REPO_ROOT}` and `${DEVOS_INTERNAL_TOOL_TOKEN}`)
- **Overall Status:** **PARTIAL / VERIFIED AT MCP & CONTROL-PLANE LAYER**
  - MCP initialization, Hermes native probe (`hermes mcp test devos` → `648 ms`, `5` tools), input schemas, internal authentication, structured audit logging, timeouts, unreachable-upstream handling, and all security/malformed-input rejections are **VERIFIED** live.
  - All 3 non-DB tools (`devos_health`, `devos_telemetry`, `devos_models`) executed live and returned real data (`HTTP 200`).
  - Both DB-backed tools (`devos_memory_search`, `devos_memory_propose`) enforce auth, schema, and policy cleanly, and return **`HTTP 503`** (`Database or Redis is offline`) while the external drive / Docker is unavailable.
  - **Natural-language LLM-driven tool calling** (Tests 1–4 asked via chat) remains **BLOCKED** because no inference model / cloud API key is configured yet.

---

## 1. MCP Initialization & Discovery

- **Hermes native CLI probe (`hermes mcp test devos`):**
  - `exit=0`, `Connected (648ms)`, `Tools discovered: 5`.
- **Direct stdio client (`mcp.client.stdio`):**
  - `server_info.name`: `devos-control-plane`, `protocol_version`: `2025-11-25`.
  - Discovered schemas (exact 5 tools — no extra tools invented):
    1. `devos_health` — `props=[]`, `required=[]`
    2. `devos_telemetry` — `props=[]`, `required=[]`
    3. `devos_models` — `props=[]`, `required=[]`
    4. `devos_memory_search` — `props=['query', 'limit']`, `required=['query']`
    5. `devos_memory_propose` — `props=['title', 'content', 'category', 'project_id', 'scope']`, `required=['title', 'content']`

---

## 2. Live Tool Execution Results (All 5 Tools)

| # | Tool | Latency | Status | Real Observed Result |
| --- | --- | --- | --- | --- |
| 1 | `devos_health` | `41.8 ms` | **VERIFIED** (`HTTP 200`) | `status: "degraded"`, `active_runtime: "hermes"`, `services: {devos_api: ok, postgres: offline, redis: offline, hermes: ok, openjarvis: disabled, ollama: ok, voice_daemon: disabled}` |
| 2 | `devos_telemetry` | `11.4 ms` | **VERIFIED** (`HTTP 200`) | `platform: "Darwin"`, `machine: "arm64"`, `cpu_count: 10`, `memory_percent: 76.5`, `disk_percent: 93.7` |
| 3 | `devos_models` | `12.1 ms` | **VERIFIED** (`HTTP 200`) | `ollama_status: "ok"`, `openjarvis_status: "disabled"`, `active_model: null`, `models: []`, `running_models: []` |
| 4 | `devos_memory_search` (`query="relevant project context"`) | `13.5 ms` | **BLOCKED (DB offline)** (`HTTP 503`) | Returns structured `{"ok": false, "status_code": 503, "error": "Database or Redis is offline..."}`. Server strictly passes `statuses=[MemoryStatus.APPROVED]`. |
| 5 | `devos_memory_propose` (`"I prefer concise technical explanations."`, `category="personal_preference"`, valid `project_id`) | — | **BLOCKED (DB offline)** (`HTTP 503`) | Returns structured `{"ok": false, "status_code": 503, "error": "Database or Redis is offline..."}`. Unit-tested with mocked `ingest_candidate`: returns `HTTP 201`, `approved: false`, `status: "candidate"`, `approve_global: false`, `extra_data: {"proposed_by": "hermes_mcp_tool"}`. |

---

## 3. Natural-Language Test Prompts (Tests 1–4)

| Test | Prompt | Natural-Language LLM Execution | Direct MCP Tool Equivalence |
| --- | --- | --- | --- |
| Test 1 | *"Inspect DevOS health and report unavailable services."* | **BLOCKED** (no model) | **VERIFIED** via `devos_health` (`41.8 ms`) |
| Test 2 | *"List available local models and identify the active model provider."* | **BLOCKED** (no model) | **VERIFIED** via `devos_models` (`12.1 ms`) |
| Test 3 | *"Search my authorized DevOS memory for relevant project context."* | **BLOCKED** (no model + DB offline) | Auth/schema **VERIFIED**; DB read returns `503` |
| Test 4 | *"Propose saving this preference: I prefer concise technical explanations."* | **BLOCKED** (no model + DB offline) | Auth/schema/policy **VERIFIED**; DB write returns `503` (mocked write verified `approved: false`) |

---

## 4. Security, Validation, Timeout & Audit Results

| Check | Channel | Expected | Actual |
| --- | --- | --- | --- |
| Missing `X-DevOS-Internal-Token` | MCP & HTTP | `403` | **`403`** |
| Wrong `X-DevOS-Internal-Token` | MCP & HTTP | `403` | **`403`** |
| Operator Bearer **without** internal token (`DEVOS_AUTH_REQUIRED=true`) | Pytest (`test_p2_3`) | `403` | **`403`** |
| Empty `query="   "` (`devos_memory_search`) | MCP | validation error | `{"ok": false, "error": "validation_error"}` |
| Empty `title=""` (`devos_memory_propose`) | MCP | validation error | `{"ok": false, "error": "validation_error"}` |
| `limit=999` / `query=""` (`/internal/memory/search`) | HTTP | `422` | **`422`** |
| `category="not_a_real_category"` / `"bogus"` | MCP & HTTP | `422` | **`422`** |
| `scope="admin"` / `confidence=5.0` | HTTP | `422` | **`422`** |
| `scope="global"` via internal tool | MCP & Pytest | `403` policy deny | **`403`** (`Global memory requires explicit user approval`) |
| `scope="project"` without `project_id` | MCP & Pytest | `422` | **`422`** (`project_id is required`) |
| Injected `approve_global: true, status: "approved"` | Pytest (mocked DB) | ignored | **`approved: false`**, **`status: "candidate"`** |
| Upstream timeout (`DEVOS_MCP_TIMEOUT_SECONDS=0.05` vs `0.3s` sleep server) | MCP | structured timeout | `{"ok": false, "error": "timeout", "detail": "DevOS API timed out after 0.05s calling /api/v1/jarvis/internal/health"}` |
| Upstream unreachable (`127.0.0.1:19999`) | MCP | structured error | `{"ok": false, "error": "upstream_unreachable", "detail": "DevOS API request failed (ConnectError)"}` |
| Structured audit logging | DevOS API logs | JSON allow/deny events | Verified `12` `jarvis_internal_tool_allowed` + `4` `jarvis_internal_tool_denied` JSON log entries with `path`, `auth`/`reason`, `role`, `remote`, and UTC `timestamp`. |

---

## 5. Bugs Found & Hardening Applied in Phase 3

1. **`devos_memory_propose` crashed with `HTTP 500`:** `MemoryCreate` requires `project_id` for `scope="project"` and `approve_global=true` for `scope="global"`. `jarvis_internal.py` previously let `ValidationError` bubble out as `HTTP 500`, and `packages/devos-mcp/server.py` did not accept `project_id`.
   - **Fix:** `jarvis_internal.py` now returns `HTTP 403` (with audit log) for `scope="global"`, `HTTP 422` when `scope="project"` lacks `project_id`, and catches `(ValidationError, ValueError)` as `HTTP 422`. `packages/devos-mcp/server.py` now accepts optional `project_id`, defaults `scope="project"`, documents valid `MemoryCategory` values (including `personal_preference`), and sends `source: "hermes:mcp"`.
2. **Missing structured audit logs:** Added `jarvis_internal_tool_allowed` / `jarvis_internal_tool_denied` structured JSON logging in `require_internal_tool_caller()` (no token values logged).
3. **Missing MCP timeout/network error handling:** Hardened `_call_devos()` in `packages/devos-mcp/server.py` to catch `httpx.TimeoutException`, `httpx.HTTPError`, and invalid JSON responses instead of emitting raw tracebacks.
4. **Tests:** `ruff check` passed (`0` errors); `pytest` on `test_hermes_integration.py` + `test_jarvis_p1_p2_integration.py` passed (`23 passed in 0.43s`).
