# Phase 9 Architecture Audit — Unified JARVIS Intelligence

**Date:** 2026-11-24  
**Scope:** Read-only assessment of Phases 1–8 before any Phase 9 implementation  
**DB head:** Alembic `010_phase8`  
**Test baseline:** 120 passed, 1 skipped on `devos_test` (Phase 8 report)  
**Implementation status:** Phase 9 **not started** (this document is audit-only)

---

## 1. Current architecture assessment

DevOS is a monorepo control plane (Next.js dashboard + FastAPI API + Postgres + Redis workers) that has accumulated **capability centers** rather than a single conversational coordinator:

| Layer | State |
|-------|--------|
| Developer orchestration | Mature — `Orchestrator`, DAG, leases, worktrees, sandbox, SSE |
| Project Intelligence | Lexical index/search; `embedding_ref` reserved unused |
| Personal/project memory | Lifecycle + keyword retrieval; embeddings unused |
| Tools / integrations | Registry + GitHub/browser/computer adapters; computer disabled |
| Voice | Push-to-talk channel into IntentRouter; fake/OpenAI providers |
| Proactive | Scheduler, monitors, recommendations, in-app notifications |
| Intent | **Heuristic** `DeveloperIntentRouter` only — not LLM NLP |
| Model routing | Tiers + fallback; **budget not enforced** |
| UX | 14 sidebar destinations; no unified assistant surface |

The system can **plan, execute (with approval), remember, integrate, listen, and recommend** — but those capabilities are entered through **different doors**. Typed Autonomous Dev bypasses IntentRouter entirely. Voice uses IntentRouter. Jarvis `/intent` only probes routing. Proactive runs on a tick, not a conversation.

**Verdict:** Phase 9 should be a **unification and intelligence upgrade** over existing engines, not a new product stack.

---

## 2. Existing components to reuse (do not duplicate)

### Core coordination
- `IntentRouter` / `IntentRequest` / `IntentRoute` (`interfaces/intent.py`, `services/intent.py`)
- `ModelRouter` (`ai/router.py`) — extend tiers/budgets; do not fork
- `Orchestrator` + DAG + `worker_jobs` queue — sole execution engine
- `services/approvals.py` + jarvis approvals API
- `event_bus` / `system_events` + `agent_events`

### Knowledge
- `memory_entries` + `services/memory.py` (`retrieve_for_context`, lifecycle, wrapping markers)
- Project Intelligence (`indexed_chunks`, lexical search) — keep separate from durable memory
- Reserved `embedding_ref` on both memory and chunks — **activate**, do not create a second memory DB

### Channels & tools
- Tool registry + `RegistryToolExecutor`
- `IntegrationService` + GitHub / Browser / Computer adapters
- `VoiceConversationService` + STT/TTS providers
- `ProactiveEngine` + scheduler/monitor/decision/autonomy
- Notification center (`notifications` table, in-app only)

### Security boundaries (preserve)
- Authn/authz (`assert_project_access`, operator/viewer)
- Encrypted integration credentials
- DockerSandbox / LocalProcessSandbox allow-lists
- Proactive autonomy 0–3 (no LEVEL 4)
- Untrusted markers for web/repo/memory content
- No unrestricted shell/desktop; no auto merge/deploy/purchase/message

---

## 3. Missing capabilities and incomplete integrations

### Critical gaps for “unified JARVIS”
1. **No LLM-backed intent / multi-turn coordinator** — heuristics only; default route is crude.
2. **No unified conversation model** — `voice_turns`, `execution_sessions.request_text`, notifications, and recommendations are disconnected timelines.
3. **Typed UI bypasses IntentRouter** — Autonomous Dev creates executions directly.
4. **No semantic retrieval** — keyword memory + lexical code search only; `embedding_ref` unused.
5. **No unified assistant UX** — Memory / Integrations / Voice / Proactive / Execution are separate apps-in-an-app.
6. **Model budgets advisory** — `AI_DAILY_BUDGET_USD` not enforced on `complete()`.
7. **Jarvis `/intent` is a probe** — does not persist turns or dispatch engines.

### Incomplete / unvalidated (honest status)
| Area | Gap |
|------|-----|
| Live GitHub | Mock-tested; token path unvalidated in reports |
| Live voice (Whisper/TTS) | Not validated without OpenAI key |
| GitHub Actions proactive poll | Optional; not live-validated |
| Browser | Fetch/extract only; screenshot/form disabled |
| Computer/desktop | Interface only; no privileged backend |
| Webhooks | Not implemented (polling) |
| Email/push/voice notify | Preference flags only |
| `/git`, `/tests` UI | Placeholders |
| Full cron | Daily-oriented expressions |
| Quality engine (5.x) | Deferred |

### Integration seams that are partial
- Voice `_dispatch` proposes GitHub/browser/execution but does not deeply call Integration Center workflows.
- Proactive recommendations rarely deep-link into a single approval inbox with execution + integration + proactive items.
- Context assembly is duplicated (orchestrator, voice, proactive decision) rather than one ContextAssembler.

---

## 4. Fragmentation map (why Phase 9 exists)

```
User text ──► /executions ──────────────► Orchestrator ──► DAG/agents
User voice ─► /voice/turns ─► IntentRouter ─► (propose / answer / plan?)
API probe ──► /jarvis/intent ─► IntentRouter ─► (route only)
Tick ───────► ProactiveEngine ─► recommendations/notifications
```

Desired Phase 9 shape:

```
User (text|voice) ─► Unified Conversation API
                         │
                         ▼
              JARVIS Core (LLM Intent + ContextAssembler)
                         │
         ┌───────────────┼───────────────┐
         ▼               ▼               ▼
    Memory+PI      Orchestrator     Proactive/Integrations
    (retrieve)     (plan/DAG)       (rec/notify/tools)
         │               │               │
         └───────────────┴───────────────┘
                         │
                    Approvals gate
                         │
                    Unified timeline UI
```

---

## 5. Security and risk findings (pre-Phase 9)

| Risk | Severity | Note |
|------|----------|------|
| NLP that auto-approves | Critical | Must never treat model output as authorization |
| Prompt injection via untrusted repo/web/GitHub | High | Markers exist; unified context must preserve them |
| Parallel orchestrator temptation | High | Forbidden — reuse Orchestrator only |
| Embedding store as “new memory DB” | High | Forbidden — extend `embedding_ref` / same tables |
| Budget bypass under chat load | Medium | Enforce daily/request limits in ModelRouter |
| Conversation leakage across users/projects | High | Strict ownership on new conversation tables |
| LEVEL 3 expansion via chat | Medium | Keep allow-list; chat cannot widen autonomy |
| Live integrations claimed without validation | Medium | Keep honest gates in UI/docs |

---

## 6. Data / migration posture

- Head: `010_phase8`
- Phase 9 will need a **new additive migration** (e.g. conversations/messages, embedding metadata, model routing policy) — never reset `devos` or rewrite 001–010.
- Tests continue on `devos_test` only.

---

## 7. Test and validation debt

Automated suite is strong for **mocks and internal fixtures**. Real-world debt blocks claiming “JARVIS works” in production:

1. GitHub read/write with real token  
2. OpenAI STT/TTS round-trip  
3. DockerSandbox full pipeline with real container backend  
4. Proactive scheduler recovery across worker restart  
5. (Phase 9) Semantic retrieval quality + conversation isolation  

---

## 8. Audit conclusion

Phases 1–8 delivered the **engines**. Phase 9 must deliver the **brain and the single front door**:

1. Upgrade IntentRouter to LLM-assisted routing with heuristic fallback.  
2. Add a conversation substrate that links voice, text, executions, recommendations, and approvals.  
3. Activate semantic retrieval on existing memory/intelligence stores.  
4. Enforce model routing budgets/latency/complexity selection.  
5. Consolidate UX into one assistant experience without deleting specialist Centers.  
6. Validate live integrations before claiming operational readiness.

**M1–M3 implemented** (conversation substrate, HybridIntentRouter, semantic memory). Do not start M4 until M3 validation is accepted — see `PHASE9_M3_COMPLETION_REPORT.md`.
