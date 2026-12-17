# Phase 4 Validation & Security Audit Report

**Date:** 2026-11-24  
**Scope:** Autonomous Developer Engine vs ADR-005  
**Test database:** `devos_test` only (development DB not reset)  
**Phase 5:** not started

## Executive readiness assessment

| Area | Verdict |
|------|---------|
| Worktree isolation | **PASS** — originals unchanged in automated + real-world runs |
| Concurrent worktree protection | **PASS** |
| Filesystem jail (traversal + symlinks) | **PASS** after hardening |
| Command allow-list / audit | **PASS** (process-level, not container) |
| Changeset / review / rollback | **PASS** |
| Worker reclaim after interruption | **PASS** |
| Frontend wired to live API | **PASS** (code inspection; no browser E2E in this pass) |
| Container/VM isolation | **NOT CLAIMED** — LocalProcessSandbox only |
| Overall Phase 4 readiness | **Conditionally ready** for controlled FULL-mode use behind human approval; harden further before untrusted multi-tenant exposure |

## ADR-005 compliance checklist

| Decision | Status | Evidence |
|----------|--------|----------|
| Isolated git worktrees per session | Met | `GitWorktreeManager`, real-world three-repo test |
| Never auto-delete dirty worktrees | Met | `WorktreeDirtyError` |
| Sandbox allow-list, no `shell=True` | Met | `LocalProcessSandbox` + disabled `shell` tool |
| File ops jailed to worktree | Met | Hardened `fs_ops` + tests |
| Deletes require authorization | Met | `authorized_delete` / tool approval |
| FULL mode creates worktree on approve | Met | `orchestrator.approve_and_start` |
| Independent review + human gates | Met | self-review blocked; approve/reject/rollback APIs |
| No auto merge/push/deploy | Met | git push/clone denied; merge not implemented |

## Bugs found and fixes made

1. **Symlink escape / write-through symlink (HIGH)**  
   - **Issue:** Final-path symlinks could be followed for content IO depending on resolve behavior; defense was incomplete.  
   - **Fix:** `fs_ops` now rejects absolute paths, null bytes, traversal; refuses write-through symlinks; uses `O_NOFOLLOW` where available; verifies symlink targets stay under worktree for reads.  
   - **Tests:** `test_symlink_escape_*`, `test_symlink_to_original_checkout_blocked`

2. **`git -C` / `--git-dir` host escape (HIGH)**  
   - **Issue:** Allow-listed `git` could retarget another directory via `-C`.  
   - **Fix:** `_validate_git_path_flags` requires those paths stay under the approved worktree root; `clone` denied; `checkout`/`worktree` require approval env gate.  
   - **Tests:** `test_git_dash_c_escape_denied`

3. **Proxy / secret env leakage soft gap (MEDIUM)**  
   - **Issue:** Caller-supplied `HTTP_PROXY` / secrets could be forwarded into sandbox env.  
   - **Fix:** Expanded `_safe_env` denylist (API keys, DB/Redis URLs, proxy vars, `SSH_AUTH_SOCK`).  
   - **Tests:** `test_env_sanitization_strips_secrets`

## Automated test results

**Full suite: 56 passed** (pytest on `devos_test`).

### Phase 4 suites (all passed)

- `test_phase4_autonomous.py` — worktree lifecycle, concurrency, sandbox timeout, review/rollback, leases, regressions  
- `test_phase4_security_validation.py` — symlink, traversal, git `-C`, env sanitization, malicious instruction file as data, worker reclaim  
- `test_phase4_realworld_repos.py` — three real repositories  

Phase 1–3 suites also passed (no regressions).

## Real-world results (three repositories)

Source of truth: `docs/PHASE4_REALWORLD_RESULTS.json`

| Repository | Path | Index | Worktree isolated | Original fingerprint | Diff/review/rollback |
|------------|------|-------|-------------------|----------------------|----------------------|
| Small Python validation | temp git repo | completed | PASS | unchanged | PASS |
| Agent Mesh / Capstone | `/Users/brainwavez/Desktop/Capstone Project` | completed | PASS | unchanged | PASS |
| Bosque Records | `/Users/brainwavez/Projects/cus_bosque-records` | completed | PASS | unchanged | PASS |

### What was exercised for each repo

1. Register project pointing at the real `local_path`  
2. Index via Project Intelligence (capped file walk)  
3. Create isolated worktree under `DEVOS_WORKTREE_ROOT`  
4. Apply a small marker file **only in the worktree** (same `fs_ops` path agents use)  
5. Capture changeset / start independent review  
6. Rollback worktree and cleanup  
7. Assert original checkout fingerprint (HEAD + porcelain + ls-files) unchanged  

### What was not exercised live against Capstone/Bosque

- End-to-end **LLM FULL-mode** plan → multi-agent coding against those two large repos (cost/risk). Agent apply path is covered by unit/runtime tests + identical `fs_ops` writes in the real-world harness.  
- Browser E2E of the Autonomous Dev UI (API contract and React wiring inspected; no Playwright run in this pass).

## Security requirements — detailed findings

| Concern | Result |
|---------|--------|
| Symlink escapes | **Blocked** after fix |
| Path traversal / absolute paths / null bytes | **Blocked** |
| Malicious repo instructions | Treated as **untrusted data** in intelligence/runtime wrappers; cannot become system prompts by themselves |
| Command allow-list | **Enforced**; unrestricted shell disabled |
| Argument injection (`$()`, shell operators as tokens) | **Denied** |
| Unauthorized deletion | Requires `authorized_delete` / approval; symlink delete does not follow to outside target |
| Env-variable leakage | Secrets/proxies stripped in sandbox env |
| Network restrictions | **Policy-only** (env stripping). **Not** an OS network namespace. Python/node can still open sockets if the host network is reachable. |
| Concurrent execution | Separate worktrees per session; lease conflicts on same paths within a session |
| Rollback safety | Resets worktree to `base_commit`; does not touch original checkout |
| Process vs container isolation | **Explicitly not equivalent** — see ADR-005 limitations |

## Missing / residual security controls

1. No container/Firecracker/cgroup memory enforcement (config value exists; not applied to processes).  
2. No OS network namespace / egress firewall for sandboxed commands.  
3. Allow-listed `python3`/`node` remain powerful (file IO limited by cwd jail, but network/syscalls are not).  
4. Execution cancel sets Redis cancel for jobs; in-flight sandbox PIDs are killable via `SandboxAdapter.cancel` but not automatically linked from every cancel path.  
5. When `files_write` is empty, FULL-mode agents may write any path **inside** the worktree (still jailed).  
6. Indexer still reads the original `local_path` (read-only); it does not write there, but a compromised indexer process would have host FS read access to that tree.  
7. No authn/authz on the API yet (local-trusted operator model).

## Frontend validation (non-E2E)

- `/execution` Autonomous Dev UI loads worktree, diff, reviews, command audits from `ExecutionDetail`.  
- Approve / reject / review / rollback / cancel call real endpoints; errors surface in UI state.  
- Does not fabricate agent activity client-side.

## Commands used

```bash
cd apps/api && source .venv/bin/activate
export TEST_DATABASE_URL=postgresql+asyncpg://devos:devos@localhost:5432/devos_test
export DATABASE_URL=$TEST_DATABASE_URL
pytest -v
# focused:
pytest tests/test_phase4_security_validation.py \
       tests/test_phase4_autonomous.py \
       tests/test_phase4_realworld_repos.py -v
```

## Conclusion

Phase 4 meets ADR-005 for **isolated worktree autonomous coding with human gates**, after security hardenings for symlinks and git path flags. It is **ready for controlled operator use**. It is **not** ready to be described as container/VM-isolated or safe against a malicious agent with unrestricted network on allow-listed interpreters.

**Do not start Phase 5 until product owners accept the residual controls list above.**
