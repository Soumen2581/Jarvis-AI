# Hermes Integration Security Model

J.A.R.V.I.S. is a personal AI assistant, not an unrestricted autonomous shell. **DevOS remains the final security authority.**

## Network & Transport Isolation

- Hermes API server binds strictly to loopback (`127.0.0.1:8642`).
- Ollama binds strictly to loopback (`127.0.0.1:11434`).
- The browser communicates **only** with DevOS (`/api/v1/*`). No upstream keys or internal URLs for auth are exposed to the browser.
- Every DevOS → Hermes request carries `Authorization: Bearer $HERMES_API_KEY`. Verified live: requests to `/v1/models` without a Bearer token return `HTTP 401`.
- Fail-closed config: DevOS raises `ValueError` / `RuntimeError` if `HERMES_ENABLED=true` without a non-empty `HERMES_API_KEY`.
- `POST /runs`, `POST /runs/{id}/approval`, `POST /runs/{id}/steer`, and `POST /runs/{id}/stop` are protected by `require_operator` and `enforce_jarvis_rate_limit`.

## Permission Categories

1. **Read-only:** Approved file reads, authorized memory/conversation search, system health, telemetry, model list.
2. **Reversible:** Creating drafts/tasks, proposing memory updates (`devos_memory_propose`), non-sensitive preferences.
3. **Sensitive:** Sending emails, modifying important files, accessing connected accounts, privileged commands. **Requires explicit operator approval.**
4. **Destructive:** Deleting files, dropping databases, removing services, deploying production changes, modifying security config. **Requires explicit operator approval confirming exact target and operation.**

## Approval Workflow

- Hermes emits `approval.request` SSE events when an action requires approval.
- DevOS translates these to `agent.approval_required` SSE events and transitions the orbital core to `interrupted`.
- Operators respond via the J.A.R.V.I.S. UI (`AgentCenter` → `Approve Once` / `Deny`) or `POST /api/v1/jarvis/hermes/runs/{id}/approval` with `choice` in `{"once", "session", "always", "deny"}`.
- **The model can never approve its own actions** — approval routes require `require_operator` on DevOS.

## Session & Memory Isolation

- Conversations map 1:1 to `X-Hermes-Session-Key: devos-conv-{conversation_id}`.
- `user_profile_enabled: false` in Hermes prevents competing user-profile stores.
- Secrets (API keys, passwords, tokens) must never be written into agent memory, git commits, or client responses.
