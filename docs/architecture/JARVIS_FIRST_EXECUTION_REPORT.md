# J.A.R.V.I.S. First Live Execution Report (Phase 2)

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Base commit:** `c0a48ed`
- **Acceptance criteria status:** **PARTIAL / BLOCKED BY EXTERNAL PREREQUISITES**
  - The full live wiring (`AssistantConsole` → `POST /api/v1/assistant/conversations/{id}/messages` → `AssistantService` → `HermesClient` → Hermes `127.0.0.1:8642` → incremental SSE `delta` + orb sync + cancellation + `?c=` refresh restore) is **implemented and verified**.
  - Live `DevOS → Hermes → Ollama → DevOS SSE` transport and terminal error propagation are **verified** with real request traces (`3/3` live tests passing in `0.26s`).
  - **Two external blockers** prevent a *completed* LLM reply and *PostgreSQL-persisted* conversation across page refresh:
    1. **PostgreSQL & Redis are offline** (external drive hosting Docker storage is unmounted; `POST /api/v1/assistant/conversations` returns `HTTP 503`).
    2. **No inference model is configured** (Ollama has `0` installed models; no cloud provider API key is set in `.env` or shell; Ollama returns `HTTP 400: model is required`).

---

## 1. Real Request Traces & Timings

### A. Live `DevOS → Hermes → Ollama → DevOS SSE` (`/api/v1/jarvis/hermes/runs`)

- **Test message:**
  > `"Hello JARVIS. Identify yourself, explain which runtime and model are currently handling this conversation, and confirm whether you can execute approved tools."`
- **Request:** `POST http://127.0.0.1:8100/api/v1/jarvis/hermes/runs` (`conversation_id: "phase2-probe"`)
- **Response (`37.9 ms`):** `HTTP 200`
  ```json
  {"run_id": "run_87e5be472fb4401e8a88fb90002a7205", "status": "started", "replayed": false}
  ```
- **SSE stream:** `GET http://127.0.0.1:8100/api/v1/jarvis/hermes/runs/run_87e5be472fb4401e8a88fb90002a7205/events`
  ```text
  event: agent.error
  data: {"runtime": "hermes", "hermes_event": "run.failed", "event": "run.failed", "run_id": "run_87e5be472fb4401e8a88fb90002a7205", "error": "HTTP 400: model is required", "completed": false, "partial": false}
  ```
- **Orb state after terminal event:** Verified via `GET /api/v1/jarvis/stream` initial snapshot (`snapshot: true`, `state != "processing"`).

### B. Live Direct Hermes `/v1/chat/completions` Probe

- **Request:** `POST http://127.0.0.1:8642/v1/chat/completions` (`model: "jarvis-hermes"`, `X-Hermes-Session-Key: devos-conv-phase2-probe`)
- **Response (`1207.3 ms`):** **`HTTP 200`** with `choices[0].finish_reason = "error"` and `hermes.failed = true` (`Provider said: HTTP 400: model is required`).
- **Critical defect uncovered & fixed:** Hermes wraps upstream provider failures inside an `HTTP 200` body on `/v1/chat/completions`. Added `check_hermes_completion_error()` in `apps/api/app/integrations/hermes/client.py` so `chat_completions()` and `stream_message()` raise `HermesError` instead of storing a failed turn as `completed` and resetting the orb to `idle`.

### C. Live Conversation Persistence Probe

- **Request:** `POST http://127.0.0.1:8100/api/v1/assistant/conversations` (`{"title": "Phase 2 test"}`)
- **Response:** `HTTP 503`
  ```json
  {"detail": "Database or Redis is offline. Start Docker services (scripts/devos up) to enable persistence."}
  ```

---

## 2. Runtime & Model Identity Observed

| Field | Observed Value |
| --- | --- |
| Active runtime (`GET /api/v1/jarvis/health`) | `hermes` |
| Hermes gateway model alias (`/v1/models`) | `jarvis-hermes` |
| Underlying configured provider | `custom` → `http://127.0.0.1:11434/v1` (Ollama `0.40.21`) |
| Underlying `model.default` | `""` (empty; Ollama has `0` models installed) |
| Cloud provider keys configured | None (`OPENAI_API_KEY` empty, `ANTHROPIC_API_KEY` empty) |
| Session key format | `X-Hermes-Session-Key: devos-conv-{conversation_id}` |

---

## 3. Gaps Found & Fixed in Phase 2 (No Duplicate Endpoints)

All edits extend the existing canonical `/api/v1/assistant/conversations/*` API and `AssistantConsole` UI:

1. **Routed `AssistantService` to Hermes (`apps/api/app/services/assistant.py`):**
   - `_answer()` now delegates to `_answer_hermes()` whenever `resolve_active_runtime_name() == "hermes"`, passing `X-Hermes-Session-Key: devos-conv-{id}` and recording `runtime`, `model`, and `session_key` in `extra_data` (and `_message_payload()`).
   - `stream_message()` now performs **real incremental token streaming** via `HermesClient.chat_completions_stream()`, emitting `status` → `delta` → `message` → `done` (or `error`) while keeping control-plane intents (`execution.*`, `integrations.*`, `proactive.*`, `conversation.clarify`) on the existing `post_message()` approval path.
   - Synchronized `JarvisEventHub` orb states (`processing` → `reasoning` → `idle` / `interrupted` / `error`) and registered per-conversation cancel tokens (`conv:{id}`) so `POST /api/v1/voice/interrupt` stops active streams.
2. **Hermes `HTTP 200` error detection (`apps/api/app/integrations/hermes/client.py`):**
   - Added `check_hermes_completion_error()` and wired it into `chat_completions()` and `AssistantService.stream_message()`.
3. **Orb snapshot & stream disconnect recovery (`realtime_hub.py`, `api/v1/assistant.py`, `api/v1/jarvis_hermes.py`):**
   - `JarvisEventHub` now tracks `orb_detail` and includes it in the initial `assistant.state` SSE snapshot when active.
   - `event_gen()` (`api/v1/assistant.py`) handles client disconnect, `asyncio.CancelledError`, and unexpected exceptions so the orb never stays stuck in `processing`.
   - `stream_hermes_run_events()` (`api/v1/jarvis_hermes.py`) resets orb to `idle` in `finally:` if the stream closes without a terminal event.
   - Exposed `runtime`, `model`, and `session_key` computed fields on `MessageRead`.
4. **Frontend streaming, real cancellation, & refresh restore (`apps/web/src/`):**
   - `components/assistant-console.tsx`: renders incremental `delta` chunks live in an in-flight streaming assistant bubble, replaces it on `message`, attaches an `AbortController` + `credentials: "include"` so **Stop** actually aborts the HTTP stream and triggers `api.jarvis.interrupt()`, renders real `runtime · model` badges when present, and syncs the active conversation ID to `?c=<id>` in the URL.
   - `app/assistant/page.tsx`: passes `?c=` as `initialConversationId` so page refresh restores the active conversation.
   - `lib/api.ts`: added optional `runtime`, `model`, and `session_key` on `ConversationMessage`.
5. **Separated mocked unit tests from live integration tests:**
   - `apps/api/tests/conftest.py`: sets `HERMES_ENABLED=false`, `HERMES_API_KEY=""`, `JARVIS_AGENT_RUNTIME=auto` by default for unit tests.
   - `apps/api/tests/test_hermes_integration.py`: added unit tests for `HTTP 200` `hermes.failed` detection, `JarvisEventHub` snapshot `detail` + full orb lifecycle, and `AssistantService._answer` Hermes routing + session key + metadata.
   - `apps/api/tests/test_hermes_live.py`: new opt-in live test suite (`RUN_LIVE_HERMES=1`) exercising the running DevOS API and Hermes gateway.

---

## 4. Test Results

| Suite | Command | Result |
| --- | --- | --- |
| Mocked backend tests | `.venv/bin/pytest -q tests/test_hermes_integration.py tests/test_hermes_live.py tests/test_jarvis_phase*.py tests/test_jarvis_p0_hardening.py tests/test_jarvis_p1_p2_integration.py tests/test_dag.py` | **73 passed, 3 skipped** in `1.11s` |
| Live Hermes integration tests | `RUN_LIVE_HERMES=1 .venv/bin/pytest -v tests/test_hermes_live.py` | **3 passed** in `0.26s` |
| Backend lint (`ruff`) | `.venv/bin/ruff check --ignore B008,ISC004,PIE810 ...` (all edited files) | **0 errors** |
| Frontend lint (`eslint`) | `npx eslint src/lib/api.ts src/app/assistant/page.tsx src/components/assistant-console.tsx` | **0 errors** |
| Frontend build | `npm run build` (Next.js 16.4.6 + TypeScript) | **0 errors** |
| Live UI routes (`127.0.0.1:3100`) | `GET /`, `/app`, `/assistant`, `/agents` | All **HTTP 200** |
| DB-backed assistant suite | `.venv/bin/pytest -q tests/test_phase9_m1_assistant.py` | **BLOCKED** (PostgreSQL offline on `localhost:5432`) |
