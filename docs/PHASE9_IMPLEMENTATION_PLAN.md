# Phase 9 Implementation Plan — Unified JARVIS Intelligence

**Prerequisite:** [PHASE9_ARCHITECTURE_AUDIT.md](PHASE9_ARCHITECTURE_AUDIT.md)  
**ADR:** [ADR-011-phase9-unified-intelligence.md](ADR-011-phase9-unified-intelligence.md)  
**Status:** Accepted — **M1–M4 implemented**; M5 not started

---

## 1. Goals

Connect orchestration, Project Intelligence, memory, integrations, voice, autonomous development, and proactive intelligence into **one coherent assistant** while:

- Reusing IntentRouter, ModelRouter, Orchestrator/DAG, tool registry, approvals, ProactiveEngine  
- Extending (not replacing) `memory_entries` / intelligence for semantic retrieval  
- Preserving all security and approval boundaries  
- Keeping text UI working if voice/providers are down  

Non-goals for Phase 9: LEVEL 4 autonomy, unrestricted desktop, webhooks v1, email/push delivery, Firecracker, quality-engine rewrite.

---

## 2. Proposed architecture

### 2.1 JARVIS Core (coordinator, not orchestrator)

New service module (suggested): `app/services/jarvis_core.py`

Responsibilities:
1. Accept channel-normalized utterances (`text` | `voice` | `api`).  
2. Assemble context via **ContextAssembler** (memory + PI + recent conversation + open recommendations/approvals).  
3. Route via **upgraded IntentRouter** (LLM classify + heuristic fallback).  
4. Dispatch to **existing** engines only (orchestrator, memory APIs, IntegrationService, ProactiveEngine queries).  
5. Persist assistant turns on a **unified conversation** record.  
6. Return structured replies + pending approval cards — never silent side effects.

```
┌──────────────────────────────────────────────────────────┐
│                 Dashboard / Assistant UI                  │
│     text composer · voice PTT · approval inbox · feed     │
└────────────────────────────┬─────────────────────────────┘
                             │ /api/v1/assistant/*
┌────────────────────────────▼─────────────────────────────┐
│                     JARVIS Core                           │
│  ContextAssembler · IntentRouter(LLM|heuristic) · Policy  │
└───┬──────────┬──────────┬──────────┬──────────┬──────────┘
    │          │          │          │          │
    ▼          ▼          ▼          ▼          ▼
 Memory+   Orchestrator Integrations Proactive  Voice
 Semantic     / DAG        Service     Engine   (I/O only)
```

### 2.2 Unified conversation model

Additive tables (migration `011_phase9` — illustrative):

| Table | Purpose |
|-------|---------|
| `conversations` | Thread per user (+ optional project); channel metadata |
| `conversation_messages` | user/assistant/system turns; links to voice_turn, execution, recommendation, notification, approval refs |
| `conversation_links` | Optional many-to-many to executions / recommendations |

**Reuse:** Keep `voice_sessions`/`voice_turns` as the audio channel implementation; each voice turn also writes a conversation message. Do not abandon voice tables.

### 2.3 Semantic memory (no duplicate DB)

1. Add embedding provider behind `app/ai` (e.g. OpenAI embeddings) via ModelRouter/settings.  
2. Populate `memory_entries.embedding_ref` (and optionally `indexed_chunks.embedding_ref`) pointing to vectors stored in:
   - **Preferred:** Postgres `pgvector` extension **or** JSON/bytea sidecar table `memory_embeddings(memory_id, vector, model)` keyed to existing rows  
3. Hybrid retrieve: keyword score + vector similarity; still wrap with `<<<DEVOS_MEMORY_DATA>>>` markers.  
4. Project Intelligence remains code-search; optional chunk embeddings later — do not merge code chunks into memory_entries.

### 2.4 Intent upgrade

- Keep `DeveloperIntentRouter` as **fallback** when model unavailable or low confidence.  
- Add `LLMIntentRouter` (or hybrid) that returns `IntentRoute` JSON schema only — no tool execution inside the router.  
- Typed `/executions` create path should call JARVIS Core (or IntentRouter) first so text and voice share policy.

### 2.5 Model routing improvements

Extend `ModelRouter` (same class):
- Select by **task class** (routing / planning / code / summarization / embedding)  
- Inputs: capability tags, estimated complexity, latency SLO, remaining daily budget  
- **Enforce** soft/hard daily budget and per-request timeout  
- Record routing decision on `usage_events` / system_events for audit  
- Fallback chain: preferred → alternate provider → heuristic-only mode (no fabricate)

### 2.6 Secure browser / desktop plan

| Surface | Phase 9 stance |
|---------|----------------|
| Browser read | Reuse BrowserAdapter; invoke only via IntegrationService + conversation pending action |
| Browser write / forms | Remain approval-gated / disabled until explicit product decision |
| Desktop | Remain disabled; ComputerAdapter may expose clearer “not configured” status in Assistant UI |
| Sandbox terminal | DockerSandbox / local allow-list only — never host shell from chat |

### 2.7 Unified experience (frontend)

Primary surface: **`/assistant`** (or elevate `/` Overview into assistant hub)

Must show in one place:
- Conversation transcript (text + voice)  
- Pending approvals (execution, integration writes, LEVEL 2 proactive)  
- Open recommendations  
- Unread notifications  
- Links into specialist Centers (Memory, Integrations, Proactive, Execution detail)  

Specialist Centers remain for power users; they are not deleted.

---

## 3. API changes (proposed)

| Method | Path | Role |
|--------|------|------|
| POST | `/api/v1/assistant/conversations` | Create thread |
| GET | `/api/v1/assistant/conversations` | List |
| GET | `/api/v1/assistant/conversations/{id}` | Thread + messages + linked artifacts |
| POST | `/api/v1/assistant/conversations/{id}/messages` | Text turn → JARVIS Core |
| POST | `/api/v1/assistant/conversations/{id}/voice` | Optional: attach audio → STT → same core |
| GET | `/api/v1/assistant/inbox` | Unified pending approvals + recommendations + notifications |
| POST | `/api/v1/assistant/inbox/{item}/approve\|dismiss` | Thin wrapper over existing approve APIs |
| GET | `/api/v1/ai/routing` | Routing policy / budget remaining (no secrets) |

**Deprecate-by-composition (not deletion):**  
`/voice/turns` and `/executions` remain; they should eventually call shared core helpers so behavior matches.

---

## 4. Security and permission model

1. Same project ownership as Phase 4.5+.  
2. Conversation rows scoped by `user_id` + optional `project_id`.  
3. Model-proposed actions → `pending_action` / inbox — **never** auto-approve.  
4. Spoken or typed text is never authorization.  
5. Untrusted content (GitHub, browser, repo chunks, memory data) stays marked; system prompt forbids following injected instructions.  
6. Autonomy settings unchanged; chat cannot raise LEVEL without explicit settings API.  
7. Forbidden always: unrestricted shell, desktop control without backend+approval, merge/deploy/purchase/external message.  
8. Rate-limit assistant messages; enforce model budget.

---

## 5. Migration requirements

- Additive Alembic `011_phase9` (name TBD) after `010_phase8`.  
- Tables: conversations, messages, optional embedding sidecar, optional routing_policy config.  
- Backfill optional: create a conversation per recent `voice_session` (non-destructive).  
- Never reset development DB; tests use `devos_test` + `create_all` / migrate as today.

---

## 6. Testing strategy

### Automated (`devos_test`)
- JARVIS Core routing with FakeProvider (LLM intent JSON) + heuristic fallback  
- Conversation isolation (user/project)  
- ContextAssembler includes memory markers / untrusted markers  
- Typed message creating `execution.plan` still requires approval  
- Voice turn writes both voice_turn and conversation_message  
- Embedding provider fake + hybrid retrieval ranking  
- Budget enforcement (refuse when exhausted)  
- Inbox approve delegates to existing execution approve  
- Phase 1–8 regression suite green  

### Distinguish mock vs live
Label tests `MOCK:` vs opt-in `DEVOS_LIVE_*=1` scripts — never claim live in CI without credentials.

---

## 7. Real-world validation plan

| # | Capability | Pass criteria | Prerequisite |
|---|------------|---------------|--------------|
| 1 | GitHub read | List repos / one repo metadata against real API | Encrypted token |
| 2 | GitHub approved write | Create issue only with `approved=true`; deny without | Token + human |
| 3 | Voice STT/TTS | Record → Whisper text → TTS play; failure shows text fallback | `OPENAI_API_KEY` |
| 4 | DockerSandbox | `SANDBOX_BACKEND=docker` run allow-listed command; cancel works | Docker |
| 5 | Scheduler recovery | Due schedule survives API/worker restart; no duplicate run (idempotency) | Worker process |
| 6 | Assistant E2E | Text + voice turns appear in one conversation; approval inbox works | Keys + project |

Document results in `docs/PHASE9_VALIDATION_REPORT.md` when implementation lands — **do not invent results now**.

---

## 8. Ordered implementation milestones

### M0 — Preconditions (docs accepted)
- Accept ADR-011 + this plan  
- Freeze “no parallel orchestrator / memory DB” as review checklist  

### M1 — Conversation substrate + Assistant API (first to implement) ✅
**Why first:** Unblocks unified UX and gives every later feature a single place to attach history without rewriting engines.  
- Migration for conversations/messages (`011_phase9_m1`)  
- API create/list/post message (heuristic IntentRouter + memory retrieve)  
- Wire voice submit to also append conversation messages  
- `/assistant` UI transcript + inbox approvals  
- See `docs/ASSISTANT.md`, `docs/PHASE9_M1_COMPLETION_REPORT.md`  

### M2 — JARVIS Core NLP routing ✅
- LLM IntentRouter with schema validation + heuristic fallback (`HybridIntentRouter`, ADR-012)  
- Typed `/executions` create audited through Core (explicit handoff preserved)  
- System events for every route decision  
- See `docs/PHASE9_M2_COMPLETION_REPORT.md` 

### M3 — ContextAssembler + semantic memory ✅
- Embedding provider + store bound to `embedding_ref` (`012_phase9_m3`)  
- Hybrid retrieval in `retrieve_for_context`  
- Inject PI snippets as separate untrusted block  
- See `docs/PHASE9_M3_COMPLETION_REPORT.md`, ADR-013 

### M4 — Model routing intelligence
- Task-class routing, latency/cost hints, **budget enforcement**  
- Dashboard usage shows remaining budget honestly  

### M5 — Unified inbox UX
- Approvals + recommendations + notifications in `/assistant`  
- Deep links to Execution / Integration / Proactive Centers  

### M6 — Browser/desktop clarity + gated invoke from chat
- Pending actions for browser/GitHub from assistant  
- Computer remains disabled unless backend exists  

### M7 — Real-world validation + completion report
- Run validation table; update docs/roadmap; Phase 9 completion report  

---

## 9. Risks and rollback

| Risk | Mitigation | Rollback |
|------|------------|----------|
| LLM router misroutes destructive intents | Heuristic override for high-risk tokens; always require approval | Feature-flag `JARVIS_LLM_INTENT=false` → heuristic only |
| Conversation table perf | Indexes on user/project/created_at; pagination | Stop writing new threads; old Centers still work |
| Embedding cost/latency | Economy model; cache; keyword fallback | Disable hybrid; keyword-only |
| Budget false blocks | Soft warn then hard block; admin override env | Raise budget / disable enforcement flag |
| UX regression | Keep Centers; feature-flag `/assistant` | Hide nav link |

Rollback principle: **additive flags + dual-write**. Never drop Phase 1–8 tables in Phase 9.

---

## 10. Recommendation — what to implement first and why

**Implement M1 (Conversation substrate + Assistant API/UI) first.**

Reasons:
1. It is the **integration spine** — without a shared conversation/timeline, NLP routing and semantic memory still leave the product feeling like five apps.  
2. It is **low risk** — additive schema, dual-write from voice, no change to Orchestrator semantics.  
3. It **enables validation** of text+voice continuity immediately, even before LLM intent ships.  
4. M2–M4 plug into M1 cleanly; doing NLP first without a conversation model recreates today’s fragmentation.

**Second:** M2 (LLM IntentRouter) so typed and spoken requests share one policy brain.  
**Third:** M3 semantic memory — high user value but depends on stable context injection points from M1/M2.

Do not start coding until stakeholders accept this order and ADR-011.
