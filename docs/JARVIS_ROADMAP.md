# DevOS → JARVIS Roadmap

Long-term objective: evolve DevOS into a **JARVIS-like personal AI operating system** while remaining a first-class autonomous developer platform.

This document is an architectural requirement for future work. It does **not** authorize building voice, desktop automation, or unconstrained host control in the current phases.

## Guiding principles

1. Central intelligence is provider-independent.
2. Agents, tools, and engines are registered with explicit permissions.
3. Memory is persistent, scoped, and eventually searchable.
4. Subsystems communicate through auditable events.
5. Sensitive actions require human approval gates.
6. Interfaces for voice/browser/desktop exist before implementations.
7. Never fabricate tool results or claim actions that did not execute.
8. Never grant unrestricted host-machine access.

## Architectural gap analysis (current vs JARVIS)

| Principle | Current state (Phase 1–2) | Gap | Mitigations landed / planned |
|-----------|---------------------------|-----|------------------------------|
| Central AI intelligence | Model router + developer orchestrator | No general intent layer across life domains | `IntentRouter` + `/api/v1/jarvis/intent` (heuristic now) |
| Extensible agent registry | In-code specialist catalog + runtime | Not DB/plugin hot-pluggable yet | Keep code registry; future DB overlays |
| Persistent searchable memory | Project `memory_entries` text store | No embeddings/semantic retrieval; was project-only | `scope` + nullable `project_id` + `embedding_ref`; retrieval in Phase 3 |
| Event-driven subsystems | `agent_events` per execution | Cross-subsystem bus missing | `system_events` + `event_bus` service |
| Tool registry + audit | Tools were string lists on agents | No formal permissions/risk model | `app/tools/registry.py` + `/api/v1/tools` + dry-run executor |
| Background + scheduled automation | Worker jobs for executions | No cron/proactive monitors | `ProactiveIntelligenceEngine` interface (disabled) |
| Approval gates | Execution approve/reject | Not generalized policy catalog | `services/approvals.py` + `/api/v1/jarvis/approvals` |
| Voice / browser / desktop | None | No boundary contracts | `app/interfaces/{voice,computer}.py` disabled adapters |
| Model selection & usage | Usage events + basic provider pick | Weak tier/fallback intelligence | `ModelRouter.select_for_tier()` / `register_provider()` |
| Secure credentials | Env vars only | No vault abstraction | `CredentialStore` + `EnvCredentialStore` |
| Modular independent services | Modular packages in one API | Engines not separately deployable yet | Clear package boundaries; split later if needed |

### Decisions that could have blocked JARVIS (and status)

| Risk | Why it mattered | Status |
|------|-----------------|--------|
| Hard-wiring OpenAI into orchestrator | Prevents multi-provider intelligence core | Avoided via `ModelRouter`; tier selection added |
| Memory always requiring `project_id` | Blocks user-global assistant memory | Relaxed with `scope=global` + explicit approval |
| Events only on `execution_sessions` | Blocks non-dev subsystems from auditing | Added `system_events` |
| Tools as free-form strings | Cannot enforce permissions/audit | Formal tool registry + executor that refuses fabrication |
| No interface seams for voice/OS | Forces later rewrites | Protocols + disabled engines added now |
| Unrestricted shell/host APIs early | Safety catastrophe | Shell/computer tools disabled; approval required |

## Future JARVIS modules (boundaries)

### 1. JARVIS Core
- Natural-language intent understanding and multi-domain coordination
- Entry: `IntentRouter` → domain services
- Depends on: Model Intelligence, Memory, Approvals, Event Bus

### 2. Memory Engine
- Project memory + user-approved global memory
- Phase 3: project intelligence index (`project_index_runs` / `indexed_chunks`) + lexical search
- Semantic retrieval (`embedding_ref` → vector index) deferred to 3.x
- Depends on: Postgres, optional vector extension/service, Approvals for global writes
- Interface: `ProjectIntelligence` (no DB coupling for consumers)

### 3. Developer Engine (current DevOS focus)
- Repo analysis, planning DAG, agents, testing, PRs
- Current: orchestrator, DAG, workers, leases, SSE, **project intelligence**
- Next: sandboxed execution

### 4. Voice Engine
- STT/TTS conversational channel
- Interface only today (`VoiceEngine`); disabled implementation
- Depends on: IntentRouter, audio providers, Approvals for outbound speech

### 5. Computer Interaction Engine
- Controlled browser/desktop actions with least privilege
- Interface only; always `executed=False` until real sandbox adapters exist
- Depends on: Approvals, audit events, OS permission broker (future)

### 6. Proactive Intelligence Engine
- Monitoring, notifications, scheduled workflows
- Interface only; worker_jobs can host schedules later
- Depends on: Event Bus, Approvals, queue

### 7. Tool Integration Engine
- GitHub, Docker, terminals, IDEs, MCP, external APIs
- Registry exists; adapters enabled per-tool with risk/approval metadata
- Depends on: CredentialStore, Approvals, audit logs

### 8. Model Intelligence Engine
- Routing, fallback, cost/capability tracking
- Current: provider abstraction + usage events + tier selection
- Next: budgets enforcement, eval-based routing, local/cloud mix

## Safety requirements (non-negotiable)

- No unrestricted host access.
- Isolated workspaces for code execution (Phase 4+).
- Approval for destructive ops, deploys, credentials, force-push, global memory, computer control.
- Auditable agent/tool actions (`agent_events`, `system_events`, future tool_audit).
- Cancellation, timeouts, recovery, concurrency limits (worker stack).
- Never fabricate completed actions.

## Phased delivery (updated)

| Phase | Focus | JARVIS relevance |
|-------|-------|------------------|
| **1** ✅ | Control plane, projects/tasks/memory, AI abstraction | Foundation |
| **2** ✅/in progress | Orchestrator, DAG, workers, agents, leases, SSE | Developer Engine core |
| **2.5** ✅ | Extensibility seams for JARVIS | Interfaces, tools, scopes, event bus |
| **3** ✅ | Project intelligence + lexical retrieval (embeddings reserved) | Memory Engine v1 |
| **3.x** | Semantic embeddings / vector retrieval on `embedding_ref` | Memory Engine v1.1 |
| **4** ✅ | Sandboxed worktree + autonomous coding behind leases/tools | Developer Engine execution |
| **4.x** | Stronger container/Firecracker sandbox adapter | Hardened execution |
| **5** | Quality engine + bounded repair | Developer autonomy |
| **6** | GitHub/CI + external tool adapters | Tool Integration Engine |
| **7** | Model budgets/fallback intelligence | Model Intelligence Engine |
| **8** | JARVIS Core NLP routing across domains | Personal OS coordinator |
| **9** | Proactive schedules/notifications | Proactive Engine |
| **10** | Voice channel (opt-in) | Voice Engine |
| **11** | Controlled computer use (heavily gated) | Computer Interaction Engine |

## Dependency graph (high level)

```
                    ┌─────────────────┐
                    │  JARVIS Core    │
                    │  IntentRouter   │
                    └────────┬────────┘
           ┌─────────────────┼─────────────────┐
           ▼                 ▼                 ▼
   Memory Engine     Developer Engine    Proactive Engine
           │                 │                 │
           └────────┬────────┴────────┬────────┘
                    ▼                 ▼
            Model Intelligence   Tool Integration
                    │                 │
                    └────────┬────────┘
                             ▼
                    Approvals + Event Bus
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
           Voice*      Computer*      Credentials
         (*future, disabled interfaces today)
```

## Phase 3 integration rules (mandatory)

1. Project Intelligence routes through **IntentRouter** (`intelligence.*`); do not add a competing intent stack.
2. Indexing/search go through the **tool registry** (`repo_index`, `repo_search`) with permissions + audit.
3. Indexing emits **`system_events`** (`subsystem=intelligence`, `project_id` set); do not dump into `agent_events` unless an execution session is explicitly linked.
4. Repository knowledge stays **project-scoped** (tables or `scope=project` memory). Never promote to global without `approve_global`.
5. Retrieved code is **untrusted data** (marker wrappers); never treat it as system instructions.
6. Summarization/embeddings use **ModelRouter**; failures must not corrupt prior completed indexes.
7. **CredentialStore** / settings remain the only secret boundary — keys never appear in chunks, snapshots, or API payloads.
8. Future engines consume **`ProjectIntelligence`**, not ORM models.

## Implementation rules for contributors

1. Prefer extending registries/interfaces over hard-coding vendor calls.
2. New tools must declare permissions, risk, and approval needs.
3. New memory writes must set `scope` explicitly; global requires `approve_global`.
4. Emit `system_events` for cross-cutting actions; use `agent_events` for execution SSE.
5. Disabled engines must refuse clearly (`executed=False`) — never fake success.
6. Do not expand host/browser/voice capabilities without an explicit phase goal and safety review.
