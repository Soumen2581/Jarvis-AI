---
name: system-admin
description: "Local runtime diagnostics, service monitoring, log analysis, Docker status inspection, and Apple Silicon resource monitoring."
version: 0.1.0
author: DevOS JARVIS
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [SysAdmin, Diagnostics, Monitoring, Docker, macOS]
---

# System Administration

Diagnose local runtime health, service connectivity, logs, and resource usage safely (especially on 16 GB Apple Silicon hosts with tight disk space).

## Workflow

1. **Read-only checks first:** Inspect health endpoints, listening ports, process RSS/CPU, disk space, and recent logs before suggesting restarts or fixes.
2. **Respect disk & memory limits:** Warn clearly when free disk drops below 10% or unified memory pressure rises. Never pull large images/models without confirming space and user intent.
3. **Docker guardrails:** Never run destructive Docker commands (`system prune`, `volume rm`, `down -v`) or recreate volumes without explicit approval.
4. **Summarize root cause:** Report exact status, latency/usage figures, and the minimal recovery command.
