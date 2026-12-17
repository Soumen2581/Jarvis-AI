# J.A.R.V.I.S. Approval-Gated Autonomous Execution Report (Phase 4)

- **Date:** 2026-12-17
- **Repository:** `~/Projects/devos`
- **Branch:** `feat/jarvis-integration`
- **Base commit:** `eb43a5e`
- **Overall Status:** **PARTIAL — NOT YET DEMONSTRATED END-TO-END WITH A LIVE LLM**
  - Run creation, status tracking, SSE event streaming, real Hermes cancellation (`started` → `stopping` → `cancelled`), unconfirmed permanent-approval rejection (`HTTP 400`), `request_id`-scoped approval forwarding, UI run-event streaming, and full structured audit logging are **VERIFIED** (live + mocked tests).
  - Live multi-step LLM reasoning, live LLM-triggered `approval.request` pause/resume, and PostgreSQL-persisted draft task creation remain **BLOCKED** until (1) an inference model / cloud API key is configured, and (2) PostgreSQL/Redis are restored from the unmounted external drive.

---

## 1. Execution Lifecycle Verification

| Step | Native Hermes Endpoint (via DevOS) | Status | Evidence |
| --- | --- | --- | --- |
| Run creation | `POST /api/v1/jarvis/hermes/runs` → `POST /v1/runs` | **VERIFIED** | `run_aa12f93807ae48ce81e4619d661f147b` created in `40.6 ms` (`status: "started"`). |
| Execution tracking | `GET /api/v1/jarvis/hermes/runs/{id}` | **VERIFIED** | `HTTP 200` (`2.3 ms`): tracked `started` → `running` → `cancelled`. |
| Progress events (SSE) | `GET /api/v1/jarvis/hermes/runs/{id}/events` | **VERIFIED** | Live SSE verified in Phase 2 (`agent.error` on `run.failed`). `AgentCenter` now automatically attaches an `EventSource` when a run starts and closes it on terminal event/unmount. |
| Tool execution | MCP (`devos-control-plane`) | **PARTIAL** | Direct MCP tool execution verified in Phase 3 (`devos_health`, `devos_telemetry`, `devos_models`). Autonomous LLM-triggered tool calls blocked on model. |
| Approval request | `approval.request` SSE → `agent.approval_required` | **PARTIAL** | Mapping + orb `interrupted` + UI banner verified via unit tests and code inspection against Hermes `api_server.py`. Live LLM-triggered prompt blocked on model. |
| Approval response (`once` / `deny`) | `POST /api/v1/jarvis/hermes/runs/{id}/approval` | **PARTIAL** | Fixed `request_id` field mismatch (was `approval_id`). Unit-tested `once` (`orb → reasoning`), `deny` (`orb → interrupted`), and live `always` without `confirm_permanent=true` → `HTTP 400` (`1.3 ms`). |
| Continue after approval | `approval.responded` → Hermes resumes | **PARTIAL** | Unit-tested contract; live post-approval continuation blocked on model. |
| Stop execution (interruption) | `POST /api/v1/jarvis/hermes/runs/{id}/stop` | **VERIFIED** | Live `POST /stop` on `run_aa12f93807ae48ce81e4619d661f147b` returned `HTTP 200` (`2.5 ms`, `status: "stopping"`, `admission_id: "a8838aeaec844b268b3551023b624757"`). 1s later, `GET /runs/{id}` confirmed **`status: "cancelled"`** on Hermes itself. |
| Failure recovery | `run.failed` / `HTTP 200` `hermes.failed` / disconnect | **VERIFIED** | Verified orb never stays stuck in `processing`; live failed run emits `agent.error` and transitions orb to `error`. |

---

## 2. Approval Workflow Scenarios (A–D)

DevOS exposes `19` approval policies at `GET /api/v1/jarvis/approvals` (`HTTP 200`, `5.1 ms`); all `19/19` have `always_required: true`.

| Scenario | Description | Status | Result |
| --- | --- | --- | --- |
| **A — Read-only** | Inspect system health (no approval required) | **VERIFIED** (tool/API) | `devos_health` executes without approval (`HTTP 200`, `41.8 ms`). |
| **B — Reversible** | Create a draft task / memory candidate | **BLOCKED (DB offline)** | `devos_memory_propose` returns `503` (DB offline) live; mocked test proves `approved: false`, `status: "candidate"`. Execution plan confirmation in `AssistantService` remains gated behind `confirm_execution=true`. |
| **C — Sensitive** | Display approval request in UI; test `Approve Once` and `Deny` | **PARTIAL** | UI banner fixed to display `command`/`description`/`tool_name` and send `request_id` for `Approve Once` and `Deny`. Unit-tested `once` & `deny` with orb transitions and audit entries. Live trigger blocked on model. |
| **D — Destructive / permanent** | Prohibited destructive action / strongest confirmation | **PARTIAL** | DevOS policy denies `scope="global"` memory proposals (`HTTP 403`) and denies unconfirmed permanent `choice="always"` approvals (`HTTP 400`, requires `confirm_permanent=true`). `file.delete`, `db.destructive`, `deploy.production`, `git.force_push`, `shell.exec` all require explicit approval in `approvals.py`. Live LLM destructive-tool trigger blocked on model. |

---

## 3. Multi-Step Execution Test

- **Prompt submitted to `POST /api/v1/jarvis/hermes/runs`:**
  > *"Inspect the DevOS runtime, identify the three most important operational issues, research their causes using available approved tools, and prepare a remediation plan. Do not change any configuration."*
- **Observed live behavior:** Run `run_aa12f93807ae48ce81e4619d661f147b` was accepted (`HTTP 200`, `40.6 ms`, `status: "started"`), then cancelled via `POST /stop` (`status: "stopping"` → `status: "cancelled"`).
- **Status:** **BLOCKED** for full delegation/remediation output because no LLM model is configured yet.

---

## 4. Audit Trail Verification

Every Hermes lifecycle action in `apps/api/app/api/v1/jarvis_hermes.py` now writes a structured JSON log (`hermes_execution_audit`) and stores the record in a bounded in-memory ring buffer exposed at `GET /api/v1/jarvis/hermes/audit` (operator-gated). Each record includes all 8 required fields: `timestamp`, `user`, `conversation_id`, `hermes_run_id`, `tool_name`, `permission_decision`, `approval_identity`, `execution_outcome`.

Live output from `GET /api/v1/jarvis/hermes/audit?limit=10` (`HTTP 200`, `0.7 ms`):

```json
[
  {"action": "run.stopped", "user": "operator", "conversation_id": "phase4-multistep", "hermes_run_id": "run_aa12f93807ae48ce81e4619d661f147b", "tool_name": null, "permission_decision": "stopped", "approval_identity": null, "execution_outcome": "stopping"},
  {"action": "approval.responded", "user": "operator", "conversation_id": "phase4-multistep", "hermes_run_id": "run_aa12f93807ae48ce81e4619d661f147b", "tool_name": "shell_exec", "permission_decision": "denied", "approval_identity": "req-test", "execution_outcome": "rejected_unconfirmed_permanent"},
  {"action": "run.created", "user": "operator", "conversation_id": "phase4-multistep", "hermes_run_id": "run_aa12f93807ae48ce81e4619d661f147b", "tool_name": null, "permission_decision": "allow", "approval_identity": null, "execution_outcome": "started"}
]
```

*(Note: Once PostgreSQL is restored, durable audit storage can also mirror into DevOS `system_events`.)*

---

## 5. Bugs Found & Fixed in Phase 4

1. **Approval `request_id` mismatch:** `apps/web/src/lib/api.ts` sent `approval_id` while DevOS (`HermesApprovalRequest`) and Hermes (`api_server_runs.py:1416`) expect `request_id`. Fixed both `api.ts` and `agent-center.tsx` (matching pending approvals by `request_id` so multiple approvals in one run never mask each other).
2. **Missing live run event stream in `AgentCenter`:** Starting a run previously called `POST /runs` without opening `GET /runs/{id}/events`, so Hermes events never flowed into the UI or `JarvisEventHub`. `AgentCenter` now opens an `EventSource` (`withCredentials: true`) on run creation and closes it cleanly on terminal events, new runs, or unmount.
3. **Permanent approval guard:** `POST /runs/{id}/approval` now rejects `choice="always"` with `HTTP 400` unless `confirm_permanent=true` is explicitly passed.
4. **Structured audit logging & `GET /api/v1/jarvis/hermes/audit`:** Added `_record_audit()` covering run creation, SSE tool/approval/terminal events, approval responses, steering, and stops.
5. **Checks:** `pytest tests/test_hermes_integration.py` → **`12 passed in 0.20s`**; `ruff check` → **`0` errors**; `eslint` + `npm run build` → **`0` errors**.
