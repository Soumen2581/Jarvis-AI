# Integration setup (Phase 6)

## Overview

DevOS integrations (GitHub, controlled browser, gated computer) register through `IntegrationAdapter` and are invoked via `IntegrationService` / `/api/v1/integrations/*`. Credentials are Fernet-encrypted with `DEVOS_SECRET_KEY`.

## GitHub

1. Create a fine-grained or classic personal access token with the minimum scopes you need (`repo` for private repos, etc.).
2. Open **Integration Center** (`/integrations`) → GitHub → paste the token → **Store encrypted token**.
3. Or set `GITHUB_TOKEN` in `.env` when `INTEGRATIONS_ALLOW_ENV_TOKENS=true` (ops bootstrap; prefer vault).

**Reads** (list repos, branches, commits, contents, issues, PRs, Actions runs): available once authenticated; no extra approval.

**Writes** (create issue/comment/branch/PR): require explicit `approved=true` on invoke. Never auto-merge or push.

Revoke from Integration Center (**Disconnect**) or `DELETE /api/v1/integrations/github/credentials/{id}`.

## Browser (controlled)

- Enabled with `BROWSER_INTEGRATION_ENABLED=true` (default).
- Fetches http(s) pages and extracts text/links. Content is wrapped as untrusted data.
- Form submit / purchases / account changes are not enabled for side effects.
- Not a full headless browser and not host desktop control.

## Computer (desktop)

- `COMPUTER_INTEGRATION_ENABLED=false` by default.
- Even if enabled, Phase 6 ships no privileged desktop backend — actions return `executed=False`.
- DockerSandbox remains the execution environment for approved development commands.

## Security boundaries

| Allowed | Not allowed |
|---------|-------------|
| Encrypted token vault | Plaintext tokens in DB/API/agent output |
| Approved GitHub writes | Automatic push/merge/deploy |
| Controlled page fetch | Unrestricted host shell / desktop |
| DockerSandbox commands | Fake "connected" statuses |

## Live validation

Mock tests use `httpx.MockTransport`. To validate against real GitHub:

```bash
export DEVOS_LIVE_GITHUB=1
export GITHUB_TOKEN=ghp_...
# Run a manual invoke via Integration Center or API — do not claim success without this.
```
