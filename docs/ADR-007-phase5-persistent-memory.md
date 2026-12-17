# ADR-007: Phase 5 Persistent Personal Intelligence and Memory

## Status

Accepted

## Context

Phases 1–4.5 provide scoped `memory_entries`, global writes gated by `approve_global`, Project Intelligence for repository knowledge, and API auth with project ownership. Memory was a thin store without lifecycle, retrieval scoring, consolidation, or safe agent injection.

Phase 5 must turn memory into a persistent, permission-controlled intelligence layer **without** duplicating Project Intelligence, IntentRouter, agent registry, or orchestration.

## Decisions

1. **Extend `memory_entries`** — add `status`, provenance (`source`, `source_ref`), `confidence`, `verification_status`, `expires_at` / `review_at`, `superseded_by_id`, `created_by_id`, `updated_at`. Existing rows default to `status=approved`.
2. **Lifecycle** — `candidate` → `approved` | `rejected`; `archived`; `superseded` (history preserved via `superseded_by_id`). Ingestion creates candidates; consequential global writes still require `approve_global`.
3. **Categories** — expand `MemoryCategory` with personal/dev preferences, project decisions/history, workflows, outstanding tasks, known issues (legacy categories retained).
4. **Retrieval** — keyword scoring with confidence/verification boosts; inject only approved, non-expired hits wrapped in `<<<DEVOS_MEMORY_DATA>>>` markers. `embedding_ref` remains reserved (semantic later). Failures return empty context — never fabricate.
5. **Complement Project Intelligence** — codebase knowledge stays in index tables; memory holds preferences/decisions/history. Agents receive memory + intelligence as separate data blocks; system instructions take precedence.
6. **Authz** — memory APIs use principal + project ownership. DB-backed users only access owned projects; env bootstrap tokens retain ops access; auth-disabled local default unchanged.
7. **Secrets** — refuse content matching credential patterns; never store API keys/tokens/passwords.
8. **Execution integration** — planning retrieves relevant memory into `context_snapshot`; agent runtime injects wrapped memory; completion may propose **candidates** only (not auto-approved permanent facts).
9. **Tools** — `memory_read` / `memory_write` adapters; writes default to candidates and require approval metadata.

## Consequences

- Migration `007_phase5`.
- Memory Center UI + expanded `/api/v1/memory/*` APIs.
- Orchestrator/agent runtime depend on `app.services.memory` (not raw ORM dumps of all entries).
- Quality engine (former roadmap Phase 5) deferred; this ADR defines Phase 5 as persistent memory.
