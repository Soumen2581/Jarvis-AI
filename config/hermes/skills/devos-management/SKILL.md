---
name: devos-management
description: "Inspect DevOS runtime health, active agent runtime, Ollama models, MCP server status, and safe configuration guidance."
version: 0.1.0
author: DevOS JARVIS
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [DevOS, JARVIS, Operations, Health, Models, MCP]
---

# DevOS Management

Operate and diagnose the DevOS control plane using the approved DevOS MCP tools (`devos_health`, `devos_telemetry`, `devos_models`, `devos_memory_search`, `devos_memory_propose`).

## Workflow

1. **Check health first** via `devos_health` and `devos_telemetry` before making claims about running services or host metrics.
2. **Respect single-owner boundaries:** Ollama runs once on `127.0.0.1:11434`; Hermes owns MCP connections; DevOS owns auth, persistence, and approvals. Never recommend launching duplicate Ollama or competing orchestrator instances.
3. **Never touch secrets or auto-approve memory:** Use `devos_memory_propose` strictly for pending proposals; never expose `.env` contents or API keys.
