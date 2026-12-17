# Hermes Runtime Setup & Hardware Notes

## Release & Isolated Environment

- **Upstream:** `NousResearch/hermes-agent@v1.0.6` (2026-12-16, upstream `facb9eb4`, MIT). PyPI was behind at `0.19.0`, so Hermes is installed from the official `v1.0.6` release tarball.
- **Compatibility:** `pyproject.toml` declares `requires-python = ">=3.11,<3.15"`.
- **Paths (gitignored under `.envs/`):**
  - Source: `.envs/hermes-src` (`~382 MB`)
  - Virtualenv: `.envs/hermes` (`~132 MB`, Python `3.14.0`, 87 packages via `uv sync --extra mcp --no-dev`)
  - Runtime home: `.envs/hermes-home` (`config.yaml`, `SOUL.md`, `hermes.pid`, `hermes-gateway.log`)
- The existing `apps/api/.venv` is untouched.

### Reproducing the Install

```bash
UV_PROJECT_ENVIRONMENT=.envs/hermes uv sync \
  --project .envs/hermes-src \
  --python /usr/local/bin/python3.14 \
  --extra mcp --no-dev
```

## Process Manager (`scripts/hermes`)

```bash
./scripts/hermes start     # Starts gateway/api_server on 127.0.0.1:8642 (PID-locked)
./scripts/hermes status    # PID + health check
./scripts/hermes health    # GET /health
./scripts/hermes logs      # Tail .envs/hermes-home/hermes-gateway.log
./scripts/hermes restart   # Graceful stop + start
./scripts/hermes stop      # SIGTERM with timeout + SIGKILL fallback
./scripts/hermes run       # Foreground mode
./scripts/hermes version   # CLI version output
```

On first start, `scripts/hermes` copies `config/hermes/config.yaml.example` and `config/hermes/SOUL.md` into `.envs/hermes-home/` if absent and exports `DEVOS_REPO_ROOT` plus `API_SERVER_KEY` (from `HERMES_API_KEY`).

## Required Environment Variables (`.env`)

```bash
JARVIS_AGENT_RUNTIME=auto          # auto | hermes | openjarvis
HERMES_ENABLED=true
HERMES_HOST=127.0.0.1
HERMES_PORT=8642
HERMES_API_KEY=<openssl rand -hex 32>
HERMES_TIMEOUT_SECONDS=180
# Optional for local DevOS MCP server:
DEVOS_INTERNAL_TOOL_TOKEN=<strong-random-token>
```

> **Fail-closed:** DevOS refuses to start if `HERMES_ENABLED=true` and `HERMES_API_KEY` is blank. Never commit `.env` or print secret values.

## Hardware Constraints (MacBook Air M4, 16 GB Unified Memory)

Measured at audit time:
- **Unified memory:** 16 GB total. Hermes gateway idles at `~386 MB` RSS; DevOS API `~69 MB`; Next.js `~100 MB`; Ollama idle `~13 MB`.
- **NVMe free disk:** `~15 GiB` free (`93%` used on `/System/Volumes/Data`).
- **External drive:** Unmounted; Docker daemon is offline (PostgreSQL and Redis images live on the external drive).
- **Ollama:** Running via Homebrew on `127.0.0.1:11434`, currently `0` models installed.

### 64K Context-Window Caveat

Hermes documents a minimum **64K context window** for full agentic workflows. On a 16 GB M4 with OS + browser + DevOS + Hermes (~4–6 GB baseline), holding a 7B–14B quantized model plus a 64K FP16 KV cache **will exceed comfortable unified memory** and trigger heavy swap.

**Honest recommendation:**
1. Free disk space or use a small tool-calling local model (e.g., 3B–4B quantized with quantized KV cache) for lightweight local tasks — do **not** assume full 64K agentic context is supported locally without benchmarking.
2. For complex 64K+ multi-step agent runs, configure the commented cloud provider fallback (OpenRouter / OpenAI / Anthropic) in `.envs/hermes-home/config.yaml` using an environment variable API key.
