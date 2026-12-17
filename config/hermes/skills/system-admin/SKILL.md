---
name: system-admin
description: "Local diagnostics, logs, Docker checks, resource monitoring."
version: 0.2.0
author: DevOS JARVIS
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [SysAdmin, Diagnostics, Monitoring, Docker, macOS]
---

# System Administration

Diagnose local runtime health, service connectivity, logs, and resource usage safely (especially on 16 GB Apple Silicon hosts with tight disk space).

## When to Use

Use when the user asks to check local services, listening ports, process CPU/RAM, disk space, logs, Docker daemon status, or troubleshoot host-level runtime errors.

## Workflow

1. **Read-only checks first:** Prefer `devos_health`, `devos_telemetry`, and read-only `terminal` checks (listening ports, process RSS/CPU, disk space, recent logs) before suggesting restarts or fixes.
2. **Respect disk & memory limits:** Warn clearly when free disk drops below 10% or unified memory pressure rises. Never pull large container images or models without confirming available space and user intent.
3. **Docker guardrails:** Do not assume Docker is running if the socket is unavailable. Never run destructive Docker commands (`system prune`, `volume rm`, `down -v`), relocate Docker storage, or recreate volumes without explicit approval.
4. **Summarize root cause:** Report exact status, latency/usage figures, and the minimal recovery step. Never print secrets or bypass approval gates.
