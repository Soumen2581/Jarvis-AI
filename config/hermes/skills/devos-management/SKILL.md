---
name: devos-management
description: "DevOS health, runtime status, models, and MCP operations."
version: 0.2.0
author: DevOS JARVIS
license: MIT
platforms: [macos, linux]
metadata:
  hermes:
    tags: [DevOS, JARVIS, Operations, Health, Models, MCP]
---

# DevOS Management

Operate and diagnose the DevOS control plane using the approved DevOS MCP tools (`devos_health`, `devos_telemetry`, `devos_models`, `devos_memory_search`, `devos_memory_propose`).

## When to Use

Use when the user asks about DevOS service health, active agent runtime, discovered Ollama/provider models, host telemetry, MCP bridge status, or safe DevOS configuration guidance.

## Workflow

1. **Check health first:** Call `devos_health`, `devos_telemetry`, or `devos_models` before making claims about running services, installed models, or host metrics.
2. **Respect single-owner boundaries:** Ollama runs once on the configured `OLLAMA_HOST` loopback daemon; Hermes owns MCP connections; DevOS owns auth, persistence, and approvals. Never recommend launching duplicate Ollama or competing orchestrator instances.
3. **Never touch secrets or auto-approve memory:** Use `devos_memory_search` for approved entries and `devos_memory_propose` strictly with `scope="project"` and a valid `project_id` for pending human-review candidates (`scope="global"` is denied by policy). Never expose secrets, tokens, or API keys.
