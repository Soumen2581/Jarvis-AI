# ADR-008: Phase 6 Connected Tools and Controlled Computer Interaction

## Status

Accepted

## Context

Phases 1–5 provide IntentRouter, tool registry, CredentialStore, approvals, event bus, Docker/local sandbox, and persistent memory. External tools (GitHub, browser) and desktop control must plug into those seams — not parallel registries or execution engines.

## Decisions

1. **IntegrationAdapter interface** — single registration surface for capability discovery, auth status, invoke, audit, cancellation hooks. `IntegrationService` orchestrates adapters; tool registry adapters call into it.
2. **No duplicate engines** — reuse approvals (`ApprovalAction`), `system_events`, encrypted credential vault, IntentRouter routes, ModelRouter unchanged.
3. **GitHub first** — read capabilities usable once authenticated; write capabilities (`create_issue`, `add_comment`, `create_branch`, `create_pull_request`) require explicit `approved=True`. No auto push/merge.
4. **BrowserAdapter** — controlled HTTP fetch + HTML extract (not unrestricted Playwright/desktop). Website content wrapped as untrusted data. Form submit / consequential actions disabled or approval-gated and not implemented for side effects.
5. **ComputerAdapter** — interface only; `COMPUTER_INTEGRATION_ENABLED=false` by default; always `executed=False` without a privileged backend (none ships in Phase 6). Separated from browser, DockerSandbox terminal, and worktree FS.
6. **Credentials** — Fernet encryption via `DEVOS_SECRET_KEY` (`EncryptedIntegrationCredentialStore`). API/describe responses never include secrets. Optional `GITHUB_TOKEN` env bootstrap when `INTEGRATIONS_ALLOW_ENV_TOKENS=true`. Revocation + rotation supported.
7. **Memory** — invoke may attach relevant approved memory titles as `_memory_hints` only; external repo/web content remains untrusted and separate from system instructions.
8. **Integration Center** — dashboard `/integrations` backed by `/api/v1/integrations/*`; live status only (computer never faked as connected).

## Consequences

- Migration `008_phase6` (`integration_credentials`, `integration_audits`).
- Tool catalog: `github` (reads), `github_pr` (writes), `browser`; Playwright remains disabled.
- Phase 7 (model budgets / intelligence) not started.
