# ADR-003: JARVIS extensibility foundations

## Status

Accepted

## Context

DevOS will become a JARVIS-like personal AI OS. Phase 1–2 already ship a developer control plane and orchestrator. We need seams now so later modules (voice, computer use, proactive automation, semantic memory) do not force rewrites.

## Decisions

1. Add **protocol interfaces** under `app/interfaces/` for Intent, Voice, Computer, Proactive, Credentials, and Tool execution.
2. Add a formal **tool registry** with risk/permission metadata; executors must not fabricate success.
3. Extend memory with **`scope`** (`project`|`global`) and nullable `project_id`; global writes require explicit `approve_global`.
4. Add **`system_events`** for cross-subsystem audit alongside execution `agent_events`.
5. Extend **ModelRouter** with tier selection and provider registration hooks.
6. Publish an approval policy catalog without changing Phase 2 execution approval UX.
7. Keep voice/computer/proactive **disabled** by default.

## Consequences

- Backward compatible for existing project memory and Phase 2 executions.
- Future engines can plug into stable contracts.
- Slight schema growth (`003_jarvis` migration) and a few discovery APIs (`/tools`, `/jarvis/*`).
