# ADR-006: Phase 4.5 Security and Runtime Hardening

## Status

Accepted

## Context

Phase 4 (ADR-005) delivered autonomous coding behind worktrees and an allow-listed process sandbox. The validation report marked container isolation and API authentication as residual gaps. Phase 4.5 hardens those boundaries without redesigning Phases 1–4 or starting Phase 5.

## Decisions

### 1. API authentication and authorization

- Sensitive routes require a Bearer API token when `DEVOS_AUTH_REQUIRED=true`.
- Tokens are accepted from: `Authorization: Bearer`, SSE-compatible `access_token` query, or `devos_token` cookie.
- Tokens are hashed with HMAC-SHA256 (`DEVOS_SECRET_KEY`); raw tokens are never logged or returned.
- Env bootstrap: `DEVOS_API_TOKEN` or `DEVOS_API_TOKENS=token:role,...` (`operator` | `viewer`).
- DB identities: `users` + `api_tokens`; projects may have `owner_id`; executions may have `created_by_id`.
- Operators may mutate; viewers are read-scoped to owned projects.
- CORS is explicitly **not** authentication.
- Local default: `DEVOS_AUTH_REQUIRED=false` for practical single-user development. Shared/prod must set `true`.

### 2. Sandbox adapters

| Adapter | Selection | Isolation claim |
|---------|-----------|-----------------|
| `LocalProcessSandbox` | `SANDBOX_BACKEND=local_process` (default) | Process jail + argv allow-list + rlimits + process-group kill. **Not** container/network NS isolation. |
| `DockerSandbox` | `SANDBOX_BACKEND=docker` | Ephemeral container: `--network=none` by default, worktree-only bind mount, non-root user, `--cap-drop=ALL`, `no-new-privileges`, memory/CPU/pids limits, read-only root + tmpfs `/tmp`. |

- Network-enabled execution requires both `SANDBOX_ENABLE_NETWORK=true` **and** `DEVOS_APPROVED_NETWORK=1` on the request env (explicit capability).
- Docker socket, host `$HOME`, SSH keys, and credential dirs are never mounted.
- Nested `docker` as a guest command is denied inside `DockerSandbox`.
- Command auditing, cancellation, and timeouts are preserved on both adapters.

### 3. Resource limits

- Duration: per-command timeout (existing) with process-group / container force-stop.
- Output: `SANDBOX_MAX_OUTPUT_BYTES` truncation.
- Local process: `RLIMIT_AS`, `RLIMIT_CPU`, `RLIMIT_NPROC` via `preexec_fn` (best-effort on some hosts).
- Docker: `--memory`, `--cpus`, `--pids-limit`.
- Cancellation kills the process group (and `docker rm -f` for containers), not only the parent PID.

### 4. What we do **not** claim

- `LocalProcessSandbox` is not a security boundary against a malicious local process with host privileges.
- Docker shares the host kernel; this is container isolation, not a VM/Firecracker boundary.
- Live multi-tenant production hardening beyond token auth remains future work.

## Migration

- Alembic `006_phase45`: `users`, `api_tokens`, `projects.owner_id`, `execution_sessions.created_by_id`.

## Consequences

- New settings documented in `.env.example`.
- Tests cover auth failures, SSE tokens, Docker network/host/privilege isolation, limits, cancellation, and worktree rollback regressions.
- Phase 5 (quality engine) remains unstarted.
