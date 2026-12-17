# ADR-005: Phase 4 Autonomous Developer Engine

## Status

Accepted

## Context

Phases 1–3 provide orchestration, JARVIS seams, and project intelligence. Agents previously proposed changes only. Phase 4 must enable real coding inside isolated Git worktrees without unrestricted host access and without mutating the user's primary checkout.

## Decisions

1. **Git worktrees** (`execution_worktrees`) — one locked worktree per execution session under `DEVOS_WORKTREE_ROOT`; never auto-delete dirty trees.
2. **Sandbox adapter** (`SandboxAdapter` / `LocalProcessSandbox`) — argv allow-list, no `shell=True`, cwd jailed to worktree; container isolation can replace the adapter later.
3. **Unrestricted shell stays disabled** in the tool registry.
4. **File ops** via worktree-jailed `fs_read` / `fs_write` / `fs_delete`; deletes require explicit authorization flags.
5. **FULL mode** creates a worktree on plan approval and enables agent writes under file leases.
6. **Changesets + independent review** — self-review blocked; human `approve-changes` / `reject-changes` / `rollback`.
7. **No automatic merge, push, or deploy**.

## Security limitations (documented)

- LocalProcessSandbox is not a full container/VM; OS network namespaces are not applied (`SANDBOX_ENABLE_NETWORK=false` strips secrets from env).
- Docker commands as guest argv remain gated and disabled by default (`SANDBOX_ENABLE_DOCKER=false`).
- Dependency installs and git commit/push require approval gates and are deny-by-default in the allow-list.
- **Phase 4.5 (ADR-006)** adds `DockerSandbox` (`SANDBOX_BACKEND=docker`), API token auth, and resource limits. Firecracker/VM isolation remains future work.

## Validation hardenings (post Phase 4 audit)

- `fs_ops` refuses absolute paths, null bytes, traversal, and write-through symlinks; uses `O_NOFOLLOW` where available.
- Sandbox rejects `git -C` / `--git-dir` / `--work-tree` paths outside the approved worktree; `git clone` denied.
- Sandbox env strips API keys, DB/Redis URLs, proxy vars, and `SSH_AUTH_SOCK`.
- See `docs/PHASE4_VALIDATION_REPORT.md` for the full audit and real-world results.

## Consequences

- Migration `005_phase4`.
- New APIs: execution review/approve-changes/reject-changes/rollback; `/sandbox/status`.
- Frontend Autonomous Dev surfaces worktree, diff, review, and command audit from live API data.
