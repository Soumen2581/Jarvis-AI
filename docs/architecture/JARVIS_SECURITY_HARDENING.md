# J.A.R.V.I.S. Production Security Hardening Checklist

Measured against the local non-secret configuration on **2026-12-17** (no secret values are recorded here).

## 1. Current Local Posture (Observed)

| Control | Current State | Target |
|---|---|---|
| `DEVOS_AUTH_REQUIRED` | Unset (defaults `false`) | `true` for shared/remote/production use |
| `POSTGRES_PASSWORD` | Set (length `5` — weak default) | `>= 32` random bytes, rotated in DB & `.env` |
| `DEVOS_SECRET_KEY` | Set (length `23` — short default) | `>= 32` random hex/base64 bytes (`openssl rand -hex 32`) |
| `DEVOS_INTERNAL_TOOL_TOKEN` | Set (length `64`) | Strong (`>= 32` bytes) — OK |
| `DESKTOP_ACTIONS_ENABLED` | Unset (defaults `false`) | Keep `false` unless explicitly opting in |
| `VOICE_DAEMON_ENABLED` | Unset (defaults `false`) | Keep `false` unless running `scripts/jarvis-listener` |
| `OPENJARVIS_ENABLED` | Unset (defaults `false`) | Keep `false` (legacy rollback only) |
| Hermes Python / SQLite | Python `3.14.0` / SQLite `3.50.4` | SQLite `>= 3.51.3` for WAL stability |
| Network Binding | `127.0.0.1` (API `8100`, Web `3100`, Hermes `8642`, Ollama `11434`) | Loopback-only unless behind TLS reverse proxy |

## 2. Step-by-Step Hardening Procedure

### A. Lock down `.env` file permissions
```bash
chmod 600 .env .envs/hermes-home/.env 2>/dev/null || true
```

### B. Rotate `DEVOS_SECRET_KEY` and `DEVOS_INTERNAL_TOOL_TOKEN`
Generate fresh secrets (never paste into Git or logs):
```bash
openssl rand -hex 32   # use for DEVOS_SECRET_KEY
openssl rand -hex 32   # optional rotation for DEVOS_INTERNAL_TOOL_TOKEN
```
Update `.env` (and sync `DEVOS_INTERNAL_TOOL_TOKEN` to Hermes config if rotated), then restart the DevOS API and Hermes gateway.

### C. Rotate `POSTGRES_PASSWORD`
1. Update the role password inside the running Postgres container:
   ```bash
   NEW_PW="$(openssl rand -base64 24 | tr -d '/+=')"
   docker exec devos-postgres-1 psql -U devos -d devos -c "ALTER USER devos WITH PASSWORD '${NEW_PW}';"
   ```
2. Update `POSTGRES_PASSWORD` and `DATABASE_URL` in `.env` (keep `chmod 600 .env`).
3. Restart `uvicorn` and verify `GET /api/v1/jarvis/health` reports `postgres: ok`.

### D. Enable Authentication (`DEVOS_AUTH_REQUIRED=true`)
1. Set `DEVOS_AUTH_REQUIRED=true` in `.env`.
2. Ensure an operator account exists (or bootstrap via the DevOS auth flow) before restarting.
3. Restart the API and verify unauthenticated `POST /api/v1/jarvis/hermes/runs` returns `401`.

### E. Upgrade Hermes Python / SQLite (`3.50.4` → `>= 3.51.3`)
Hermes currently links SQLite `3.50.4`. Upgrade when a newer `uv`-managed Python or Homebrew `sqlite` build ships `>= 3.51.3`:
```bash
uv python install 3.14 --reinstall
.envs/hermes/bin/python3 -c "import sqlite3; print(sqlite3.sqlite_version)"
```
If rebuilding `.envs/hermes`, stop Hermes first (`./scripts/hermes stop`), recreate the venv, reinstall from `.envs/hermes-src`, and verify `sqlite_version >= 3.51.3`.

### F. Keep High-Risk Automation Strictly Opt-In
- Leave `DESKTOP_ACTIONS_ENABLED=false` unless actively using `MacOSDesktopEngine`; even when enabled, every `desktop_screenshot` / `desktop_focus` call requires explicit per-action human approval and macOS Screen Recording / Accessibility permissions.
- Leave `JARVIS_AUTONOMY_LEVEL=2` (Assisted) or `1` (Reactive); destructive actions, deploys, merges, deletions, credential changes, and computer control remain permanently approval-gated even at Level `3`.
