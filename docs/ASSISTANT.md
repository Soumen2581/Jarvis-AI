# Assistant channel (Phase 9 M1–M4)

The Assistant is the **unified conversational entry point** into existing DevOS engines. It does not replace the Orchestrator, IntentRouter, voice tables, or Proactive engine.

**Ports:** Dashboard http://localhost:3100/assistant · API http://localhost:8100/docs

## Principles

- Chat text is **never** authorization for consequential actions.
- Tool results and memory are treated as **untrusted data**.
- Voice continues to use `/api/v1/voice/*` and dual-writes into conversations.
- **M2:** `HybridIntentRouter` — LLM structured classify with heuristic fallback (`JARVIS_LLM_INTENT`). See ADR-012.
- **M3:** `ContextAssembler` + hybrid semantic/keyword memory (`EMBEDDING_PROVIDER`). See ADR-013.
- **M4:** All LLM replies go through budget-aware `ModelRouter` (task class `chat` / `intent`). See ADR-014. Hard budgets block when exhausted; Settings → Model & Usage shows persisted spend.

## API

| Method | Path | Notes |
|--------|------|-------|
| POST | `/api/v1/assistant/conversations` | Create thread (`project_id`, `title`, `channel`) |
| GET | `/api/v1/assistant/conversations` | List (optional `project_id`) |
| GET | `/api/v1/assistant/conversations/{id}` | Thread + ordered messages |
| POST | `/api/v1/assistant/conversations/{id}/archive` | Archive |
| POST | `/api/v1/assistant/conversations/{id}/messages` | Send turn; `stream=true` → SSE |
| GET | `/api/v1/assistant/inbox` | Pending chat actions, awaiting executions, recommendations, notifications |

### Message body

```json
{
  "text": "Create a development plan for …",
  "client_request_id": "optional-idempotency-key",
  "confirm_execution": false,
  "stream": false
}
```

### SSE events (`stream=true`)

- `status` — phases: `accepted`, `routing`, `retrieving_memory`, `completed`
- `message` — final assistant payload (same shape as non-stream JSON)
- `done` — `{ "ok": true|false, "idempotent"?: true }`
- `error` — validation failures during stream

### Idempotency

Unique `(conversation_id, client_request_id)` on assistant messages. Retries with the same key return the prior reply (`idempotent: true`) without re-dispatching engines.

## Schema

- `conversations` — user/project/channel, optional `voice_session_id`
- `conversation_messages` — sequence, role, intent_route, pending_action, links to `voice_turns`, `execution_sessions`, recommendations, notifications

Migration: Alembic **`011_phase9_m1`** (revises `010_phase8`).

## Dashboard

Open **/assistant**: conversation list, new thread, streaming composer, execution approve/reject via existing `/executions` APIs, inbox panel.

## Intent routing (M2)

Each assistant/voice turn records `intent_route` including:

- `domain`, `action`, `confidence`, `rationale`
- `routing_source`: `llm` | `heuristic` | `heuristic_fallback` | …
- `needs_clarification` / `clarification_question` when ambiguous
- `risk_level`, `entities`, `required_tools`

Allow-listed actions only (`app/services/intent_catalog.py`). Unknown or unauthorized model proposals fall back — they never grant approvals.

## Context (M3)

Each turn runs `ContextAssembler` (conversation + approved memory + optional project intelligence). Responses may include `context_sources`, `memory_retrieval_mode`, and `keyword_fallback`. Retrieved content is marked as DATA and never authorizes actions.

## Voice dual-write

Voice `submit_turn` still writes `voice_sessions` / `voice_turns`, then appends matching conversation messages (channel=`voice`). Duplicate voice turn IDs are skipped.
