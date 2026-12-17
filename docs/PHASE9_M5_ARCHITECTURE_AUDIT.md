# Phase 9 M5 Architecture Audit — Unified Intelligence Experience

**Date:** 2026-11-24  
**Scope:** Read-only assessment after M1–M4. **No implementation in this milestone document.**  
**Ports (preserve):** Frontend **3100**, API **8100**, docs http://localhost:8100/docs  
**Prerequisite docs:** `PHASE9_ARCHITECTURE_AUDIT.md`, `PHASE9_IMPLEMENTATION_PLAN.md`, M1–M4 completion reports, `ARCHITECTURE.md`, `ASSISTANT.md`, `JARVIS_ROADMAP.md`, ADR-011–014

---

## 0. Executive verdict

M1–M4 delivered the **backend spine** for a unified assistant (conversations, HybridIntentRouter, ContextAssembler/hybrid memory, budget-aware ModelRouter). The **product experience is still fragmented**:

| Capability | Backend readiness | Unified UX readiness |
|------------|-------------------|----------------------|
| Conversations + streaming turns | High | Medium (`/assistant` exists) |
| Voice dual-write into conversations | High | Low (separate `/voice`; no shared timeline UX) |
| Inbox aggregation API | Medium–High | Medium (partial UI; no action wrappers) |
| Live DAG / agent activity | High (`/executions/{id}/stream`) | Low (Autonomous Dev only) |
| Memory + context provenance | High | Medium (per-message chips; Memory Center separate) |
| Model routing + budgets | High | Medium (Settings); Low (`/usage` placeholder) |
| Navigation consistency | N/A | Low (15 destinations; overlapping usage surfaces) |

**M5 should be primarily a frontend composition milestone** that reuses existing APIs. Create **no** second orchestrator, memory store, conversation system, notification engine, or ModelRouter. Prefer thin API adapters only where the UI would otherwise re-implement authorization or multi-call workflows incorrectly.

---

## 1. Post–M4 baseline (what exists)

### Backend (reuse)

| Area | Location | Notes |
|------|----------|-------|
| Conversations | `services/assistant.py`, `/api/v1/assistant/*` | CRUD, SSE message stream, idempotency, archive |
| Inbox read | `GET /api/v1/assistant/inbox` | Pending chat actions, awaiting executions, open recommendations, unread notifications |
| Intent | `HybridIntentRouter` | LLM + heuristic; recorded on messages |
| Context | `ContextAssembler` | Memory + PI; markers; retrieval mode |
| Voice | `/api/v1/voice/*` + dual-write | STT/TTS metered (M4); turns → conversation messages |
| Execution / DAG | `/api/v1/executions`, SSE stream, `DagView` | Sole execution engine |
| Approvals | `/executions/{id}/approve\|reject`, change-review endpoints | Chat never auto-approves |
| Proactive | `/api/v1/proactive/*` | Recommendations dismiss; notification read/dismiss |
| AI routing/usage | `/api/v1/ai/status\|routing\|usage\|budgets` | M4; operator-gated |
| Memory | `/api/v1/memory/*` | Hybrid search; lifecycle |

### Frontend (current)

| Route | Role vs M5 |
|-------|------------|
| `/assistant` | Partial unified workspace (transcript + partial inbox) |
| `/voice` | Separate PTT console |
| `/execution`, `/execution/[id]` | Live DAG + SSE |
| `/memory` | Memory Center |
| `/proactive` | Schedules, recommendations, notifications |
| `/settings` | Providers + **Model & Usage** (M4) |
| `/usage` | **Placeholder** — overview aggregates only; duplicates Settings partially |
| `/`, `/projects`, `/tasks`, `/agents`, `/history` | Control-plane centers |
| `/git`, `/tests` | Placeholders |

### Explicit non-duplication rule (carry forward)

Do **not** create: parallel Orchestrator, parallel `memory_entries` product, parallel conversation tables, parallel notification bus, or a second ModelRouter. Specialist Centers remain for power users; Assistant becomes the **front door**.

---

## 2. Feature audits

### 2.1 Unified Assistant workspace

**Existing**
- `/assistant` + `AssistantConsole`: conversation list, project filter on create/list, streaming composer, intent badges, context source list, execution approve/reject via existing execution APIs, inbox column.
- `Shell` + sidebar already links Assistant near the top.

**Missing**
- Workspace is not the product “home”; Overview remains metric-centric.
- No embedded voice PTT; no live execution panel; no usage strip; notifications absent from inbox column.
- Weak empty states / onboarding (“pick project → ask → approve”).
- No URL deep-link to conversation id (`?c=` / `/assistant/[id]`).
- Limited keyboard/accessibility polish (out of scope unless blocking).

**Frontend changes (M5)**
- Elevate `/assistant` layout into a multi-panel **workspace** (transcript | inbox | contextual rail).
- Optional: make Overview a thin launchpad into Assistant + inbox counts (reuse `inbox` + `overview` APIs).
- Deep-link conversations; preserve specialist Center links.

**Backend (only if needed)**
- Prefer **none**. Optional: `GET /assistant/workspace` aggregate (conversations summary + inbox + ai status) to cut waterfall requests — nice-to-have, not required.
- Do **not** introduce `jarvis_core` as a new orchestration layer; `AssistantService` already coordinates.

**Security**
- Keep `require_operator` + `assert_project_access` / conversation ownership as today.
- No client-side approval shortcuts.

**Acceptance**
- Operator can complete text → plan draft → approve → open execution detail without leaving Assistant except for deep specialist work.
- Centers remain reachable; no regression to M1–M4 APIs.

---

### 2.2 Shared text and voice conversation history

**Existing**
- Schema: `conversations.voice_session_id`, `conversation_messages.voice_turn_id`.
- Voice `submit_turn` dual-writes user/assistant messages (`channel=voice`); duplicate voice turn IDs skipped.
- Message API returns shared timeline when that conversation is opened.

**Missing**
- Voice UI does not navigate into/show the dual-written conversation.
- Assistant does not expose PTT or link “continue in Voice” / “open linked voice session”.
- Listing does not clearly badge `channel=voice` vs `text` or show voice-linked threads.
- No `POST /assistant/conversations/{id}/voice` (proposed in Phase 9 plan) — optional; can compose existing voice APIs.

**Frontend**
- Show channel badge; filter “this project’s voice threads”.
- From Voice: after turn, CTA “Open in Assistant” using linked conversation id (may require Voice API to return `conversation_id` if not already).
- Optional embedded PTT in Assistant that calls existing voice session/turn endpoints then refreshes conversation.

**Backend**
- Audit whether voice dual-write response exposes `conversation_id`; if not, **small additive field** on voice turn response (no schema change required if conversation lookup by `voice_session_id` is enough).
- Avoid a second history store.

**Security**
- Same project/user scope for voice session and conversation.
- Speech still never authorizes; confirm flags unchanged.

**Acceptance**
- One conversation shows interleaved text + voice-originated messages with `voice_turn_id` links.
- Operator can start on `/voice` and continue on `/assistant` without losing history.

---

### 2.3 Unified inbox (approvals, recommendations, notifications, execution updates)

**Existing**
- `GET /api/v1/assistant/inbox` returns four arrays (see `AssistantService.inbox`).
- UI: awaiting executions (approve/reject/open), pending chat actions (open thread), recommendations (titles + link to Proactive). **Notifications not rendered.**
- Approve/reject call `/api/v1/executions/{id}/approve|reject` directly.
- Proactive dismiss/read: `/api/v1/proactive/recommendations/{id}/dismiss`, `/notifications/{id}/read|dismiss`.
- Change-review statuses (`awaiting_change_review`, etc.) are **not** in inbox query (only `awaiting_approval`).

**Missing**
- Unified sorted feed (single chronological list with type tags).
- Inbox actions for recommendations/notifications from Assistant.
- Change-review / failed / cancelled execution updates.
- Polling or SSE for inbox freshness.
- Proposed Phase 9 plan wrappers: `POST /assistant/inbox/{item}/approve|dismiss` — **not implemented**.
- Stale `requires_approval` message rows after execution approved (may linger in pending_messages).

**Frontend**
- Render notifications; wire dismiss/read to existing proactive APIs.
- Wire recommendation dismiss / “open Proactive”.
- Show change-review items once API includes them (or temporarily call `executions.list` filtered client-side — prefer server filter).
- Poll inbox on interval / on focus; refresh after approve.

**Backend (minimal, justified)**
1. Extend inbox query to include `awaiting_change_review` (and optionally recent terminal status events) — **thin change** to existing aggregator.
2. Optional thin wrappers that delegate to existing approve/dismiss with consistent auth — only if they reduce duplicated auth mistakes; otherwise frontend may keep calling domain APIs.
3. Optional: clear/mark conversation pending when linked execution leaves `awaiting_approval`.

**Security**
- All mutations server-side; project access on execution/recommendation/notification.
- Users cannot approve another user’s/project’s items.
- No “approve all”.

**Acceptance**
- Inbox shows executions awaiting approval **and** change review, open recommendations, unread notifications.
- Each item has primary action + deep link; actions hit existing engines.
- After approve, item disappears on refresh; tools still do not run without domain approval path.

---

### 2.4 Project-aware conversations

**Existing**
- `project_id` on conversations; list/create filter; inbox filter; ContextAssembler + intent receive project id; memory/PI scoped.

**Missing**
- Switching project mid-thread is unclear (create new vs rebind).
- Global (null project) vs project threads not strongly labeled.
- Overview / sidebar not project-context aware.
- No “active project” session preference shared across Assistant/Voice/Execution.

**Frontend**
- Clear project chip on active conversation; disable send without project when action requires it (execution.plan already messages this).
- Project switcher: “New conversation in project X” vs keep thread.
- Persist last project id in localStorage for Assistant/Voice defaults only (client preference, not auth).

**Backend**
- Prefer none. Optional `PATCH` conversation title/project only if product requires rebinding — **decision needed** (see unresolved list). Prefer immutable `project_id` after create.

**Security**
- Rebinding project must not leak other projects’ memory; if allowed, re-check `assert_project_access`.

**Acceptance**
- All project-scoped retrieval and inbox filters match selected project.
- Cross-project conversation access denied for DB-backed users (existing tests remain green).

---

### 2.5 Live DAG execution and agent activity

**Existing**
- `GET /api/v1/executions/{id}`, events, **SSE** `/stream`.
- UI: `ExecutionLive` + `DagView` on `/execution/[id]`.
- Assistant links to execution id; approve/reject from chat/inbox.

**Missing**
- No live DAG/event strip inside Assistant when a message links an execution.
- No compact agent activity feed on workspace rail.
- Inbox does not surface running executions’ progress.

**Frontend**
- When active message/conversation has `execution_session_id`, embed a **compact** live panel (reuse SSE client patterns from `ExecutionLive`) or iframe-like panel component extracted from `execution-live.tsx`.
- Keep full Autonomous Dev page for power workflows (review, rollback, sandbox).

**Backend**
- None required if SSE auth via `EventSource`/`access_token` already works as today.
- Do not build a second event bus.

**Security**
- Stream only for sessions the principal can access.
- Do not expose raw prompts/secrets in event payloads (existing discipline).

**Acceptance**
- From Assistant, operator sees DAG/task status update without manually refreshing Autonomous Dev.
- Cancel/approve still go through existing endpoints.

---

### 2.6 Memory context and retrieval visibility

**Existing**
- Per-turn ContextAssembler; response fields `context_sources`, `memory_retrieval_mode`, `keyword_fallback`, `memory_titles`.
- Assistant UI lists sources under assistant messages.
- Memory Center: search, lifecycle, hybrid mode display.

**Missing**
- Persistence of context_sources on message reload may depend on `extra_data` / schema mapping — verify in M5 implementation; if lost on reload, **small** persist into `conversation_messages.extra_data` (additive JSON, no new table).
- No deep link from a context chip to Memory Center entry.
- No workspace-level “what memory is in play for this project” summary (optional; can call memory search).

**Frontend**
- Clickable source → `/memory` filtered or entry detail if API supports.
- Show retrieval mode badge in composer footer when last turn used keyword_fallback.
- Honest empty state when embeddings disabled.

**Backend**
- Only if context provenance not durable on GET conversation — persist assembler summary into `extra_data`.

**Security**
- Never show raw secrets; keep DATA markers semantics.
- Do not let UI treat memory as instructions.

**Acceptance**
- Reloading a conversation still shows which memory/PI sources informed a turn.
- Hybrid vs keyword_fallback visible and accurate.

---

### 2.7 Model routing and usage visibility

**Existing**
- M4 APIs: status, routing, usage summary, budgets.
- Settings Model & Usage panel + budget form.
- Message-level intent routing rationale (not model routing cost).
- `usage_events` with task_class, estimated/actual, denials.

**Missing**
- `/usage` page still a **PhasePlaceholder** — technical debt / duplicate of Settings.
- Assistant does not show remaining budget, last model choice, or denial reasons when a turn fails for budget.
- Per-conversation spend not surfaced (data may exist via `conversation_id` on usage_events).

**Frontend**
- Compact “AI meter” in Assistant rail: daily remaining, warn threshold, link to Settings.
- On budget denial, show clear error (from API) + link to Settings.
- Either upgrade `/usage` to consume `/ai/usage` **or** redirect `/usage` → Settings Model & Usage (preferred lean option).

**Backend**
- Prefer none. Optional: include last routing snippet on assistant message `extra_data` from `response.raw["routing"]` when present.

**Security**
- Never expose API keys; operator-only for budget mutation.
- Model output cannot change budgets (already enforced).

**Acceptance**
- Operator sees real persisted spend (not hardcoded).
- Hard budget block is visible in Assistant when enforcement is on.
- `/usage` is not a misleading stub.

---

### 2.8 Navigation and dashboard consistency

**Existing**
- Sidebar: 15 entries including Assistant, Centers, placeholders.
- Overview: live DB stats + AI spend aggregate + recent tasks.

**Missing**
- Information architecture still “many doors”; Assistant not obviously primary.
- Duplicate AI usage (Overview card, `/usage` stub, Settings M4 panel).
- Placeholders `/git`, `/tests` add noise.
- No inbox badge count on nav.

**Frontend**
- IA pass: group **Primary** (Assistant, Projects, Autonomous Dev) vs **Centers** vs **System**.
- Nav badge from inbox counts (client poll).
- Overview: add “Open Assistant” + inbox summary cards using existing APIs.
- Demote or clearly label placeholders; do not invent git/test engines in M5.

**Backend**
- None required (badge can use inbox GET). Optional lightweight `GET /assistant/inbox/summary` with counts only.

**Security**
- Badge counts must respect project filter / auth (no cross-tenant leakage).

**Acceptance**
- New operator finds Assistant as primary entry within one glance.
- No second fake dashboard metrics (still API/DB-backed only).

---

## 3. Duplicate functionality and technical debt

| Debt | Why it matters | M5 disposition |
|------|----------------|----------------|
| `/usage` vs Settings Model & Usage | Two AI cost UIs; stub misleads | Consolidate; redirect or rewrite stub |
| Overview AI spend vs `/ai/usage` | Different aggregation paths | Prefer `/ai/usage` for detail; Overview keeps summary |
| Voice console vs Assistant | Split timelines UX | Compose; do not merge backends |
| Proactive Center notifications vs Assistant inbox | Duplicate notification UX | Assistant = triage; Proactive = full management |
| Autonomous Dev vs Assistant execution links | Split ops UX | Embed compact live view; keep full page |
| Phase 9 plan `jarvis_core.py` vs `AssistantService` | Naming drift | **Do not** add parallel core module in M5; document AssistantService as coordinator |
| Inbox pending_messages after approval | Stale requires_approval rows | Clear or filter in aggregator |
| Change-review not in inbox | Incomplete approvals UX | Extend aggregator |
| `GET /assistant/inbox/{approve}` wrappers absent | Plan vs reality | Decide wrappers vs direct domain calls |
| 15-item sidebar | Cognitive load | IA regroup; keep routes |

---

## 4. Security & authorization summary (M5)

1. Preserve `require_operator` / viewer rules; project ownership via `assert_project_access`.  
2. Chat/voice text never authorization; `confirm_execution` only drafts plans.  
3. Inbox mutations must call the **same** domain approval services as Centers.  
4. SSE execution streams stay auth-gated.  
5. Usage/budget configuration remains operator-only; no credentials in UI.  
6. Memory/PI remain untrusted data in prompts and UI copy.  
7. No LEVEL 4; no unrestricted desktop/shell from Assistant.

---

## 5. Testing posture for M5 (plan only)

- Prefer Playwright/component tests for workspace composition **or** extend existing API tests if only thin backend adapters ship.
- Regression: M1–M4 suites on `devos_test` must stay green.
- Acceptance tests: inbox actions delegate; voice+text same conversation; embedded DAG uses real SSE; usage UI shows persisted `/ai/usage` data.
- Label MOCK vs live; do not claim live provider validation in CI.

---

## 6. Out of scope for M5

- New orchestration / memory / notification / routing engines  
- M6 browser/desktop chat invoke expansion  
- LEVEL 4 autonomy  
- Email/push notifications  
- Replacing Centers  
- Port changes (stay 3100/8100)  
- DB reset; non-additive migrations unless a proven gap requires additive columns only  

---

## 7. Recommendation

Treat M5 as **Unified Experience composition** on top of M1–M4 APIs:

1. Finish Assistant workspace + complete inbox.  
2. Bridge Voice ↔ Assistant history UX.  
3. Embed compact live execution.  
4. Surface budget/routing honestly; fix `/usage` debt.  
5. Navigation IA + Overview launchpad.

Backend work stays **thin aggregations and durability fixes**, not new platforms.
