# DevOS Interface Recovery Report

**Date:** 2026-11-24  
**Scope:** Emergency frontend/API availability recovery only (no M5, no architecture changes)  
**Ports:** Frontend **3100**, API **8100**, docs http://localhost:8100/docs

---

## Root cause

Two stacked problems:

1. **API and web were not running.** Only Docker `postgres` + `redis` were up. `http://localhost:3100` and `http://localhost:8100` returned connection failures (`HTTP 000`).

2. **Stale shell environment overrode `.env`.** The interactive shell exported old Phase ports:
   - `API_CORS_ORIGINS=http://localhost:3000`
   - `API_PORT=8000`
   - `NEXT_PUBLIC_API_URL=http://localhost:8000`  

   Pydantic settings prefer process env over the repo-root `.env` (which correctly has **3100/8100**). Starting uvicorn under that shell made CORS reject `Origin: http://localhost:3100` (`Disallowed CORS origin`), so browser client calls from the dashboard would fail even after processes were up.

Config files (`docker-compose.yml`, Dockerfiles, `package.json`, `.env`, `apps/web/.env.local`) were already correct for 3100/8100. This was not a missing port remap in the repo.

---

## Fixes applied

| Change | Why |
|--------|-----|
| Started API + web with cleaned env (source `.env`, force 3100/8100) | Restore availability + correct CORS |
| `Makefile` `api` / `web` targets | Load `.env`, unset stale overrides, bind `0.0.0.0`, ports 8100/3100 |
| `apps/web/src/components/execution-live.tsx` | Fix TS EventListener cast so `next build` succeeds |
| `README.md` start instructions | Warn about stale env; document `make api` / `make web` |

**Not done (intentionally):** no DB reset, no volume delete, no migration rewrite, no Phase 9 feature changes, no new dependencies.

---

## Files changed

- `Makefile`
- `README.md`
- `apps/web/src/components/execution-live.tsx`
- `docs/DEVOS_INTERFACE_RECOVERY_REPORT.md` (this file)

---

## Docker / process status (after recovery)

| Service | Status |
|---------|--------|
| `postgres` (compose) | Up, healthy — port 5432 (volume preserved) |
| `redis` (compose) | Up, healthy — port 6379 |
| API | Local uvicorn on **8100** (reload) |
| Web | Local Next.js dev on **3100** (`0.0.0.0`) |
| `api`/`web` compose services | Not required for this recovery (infra-only compose is fine) |

`docker compose config` validates cleanly.

---

## Build and test results

| Check | Result |
|-------|--------|
| `docker compose config` | OK |
| Frontend `npm run build` | **Pass** (after EventListener fix) |
| Backend `pytest` on `devos_test` | **169 passed, 1 skipped** |
| `GET /health` | `{"status":"ok","service":"devos-api"}` |
| CORS `Origin: http://localhost:3100` | `access-control-allow-origin: http://localhost:3100` |

---

## Verified URLs

### HTTP status (all 200 unless noted)

| URL | Result |
|-----|--------|
| http://localhost:3100/ | 200 |
| http://localhost:3100/assistant | 200 |
| http://localhost:3100/projects | 200 |
| http://localhost:3100/memory | 200 |
| http://localhost:3100/integrations | 200 |
| http://localhost:3100/voice | 200 |
| http://localhost:3100/proactive | 200 |
| http://localhost:3100/settings | 200 |
| http://localhost:3100/usage | 200 |
| http://localhost:3100/execution | 200 |
| http://localhost:8100/health | 200 |
| http://localhost:8100/docs | 200 |

Nested `/execution/[id]` for a non-existent UUID returns Next/API not-found (expected when no session exists).

### Browser automation (rendered UI)

Verified in Cursor browser (not HTTP-only):

| Page | Observed |
|------|----------|
| Overview | Live stats (1 project, 1 task, 13 agents, AI spend) |
| Assistant | Created conversation, sent message, got heuristic reply + context sources |
| Projects | Form + “1 registered” (DevOS Smoke) |
| Memory Center | Filters/search UI; empty list (honest empty state) |
| Voice | PTT controls + session settings |
| Settings | Model & Usage panel with daily/monthly budgets from API |

Also HTTP-ok (no error banners): Integrations, Proactive, Execution list, Usage.

---

## Remaining problems / notes

1. **Shell may still export old 3000/8000 vars** in this Cursor/terminal session. Always `unset` them or use `make api` / `make web`. They were **not** found in `~/.zshrc` / `~/.zprofile` in a quick scan — likely session/env injection from an earlier tool run.
2. **`/usage`** remains a lighter placeholder vs Settings Model & Usage (pre-existing M4/M5 debt — not changed).
3. **Worker** not started in this recovery; Autonomous Dev DAG *execution* needs `make worker` when running agents.
4. No live OpenAI/Anthropic keys required for UI recovery; AI providers show “not configured” honestly.

---

## Exact commands to start DevOS going forward

```bash
# 1) Infra only (never DB — never use: docker compose down -v)
cd ~/Projects/devos
docker compose up -d postgres redis

# 2) API
make api
# → http://localhost:8100/docs

# 3) Frontend (other terminal)
make web
# → http://localhost:3100

# 4) Optional worker for DAG execution
make worker
```

Manual alternative (if Make unavailable):

```bash
cd ~/Projects/devos
unset API_CORS_ORIGINS API_PORT NEXT_PUBLIC_API_URL
set -a && source .env && set +a

# terminal A
cd apps/api && source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --reload --port 8100

# terminal B
cd apps/web
export NEXT_PUBLIC_API_URL=http://localhost:8100
npm run dev -- --hostname 0.0.0.0 --port 3100
```

Full stack via Compose (builds api+web containers):

```bash
docker compose up --build
# Do NOT append -v when stopping if you need to keep data:
docker compose down
```
