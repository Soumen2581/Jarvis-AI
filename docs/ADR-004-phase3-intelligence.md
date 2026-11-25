# ADR-004: Phase 3 Project Intelligence

## Status

Accepted

## Context

Phase 2.5 introduced IntentRouter, tool registry, system_events, scoped memory, ModelRouter, and CredentialStore. Phase 3 must add repository indexing and retrieval without duplicating those seams or weakening project isolation / global-memory approval.

## Decisions

1. **Reuse IntentRouter** — extend `DeveloperIntentRouter` with `intelligence.index` / `intelligence.search` routes (`IntentDomain.INTELLIGENCE`); no parallel intent system.
2. **Dedicated project-scoped tables** — `project_index_runs` + `indexed_chunks` store repository knowledge; optional project-scoped memory summary only. Never silent global promotion.
3. **Tool registry adapters** — `repo_index` / `repo_search` wire to `app.tools.adapters.repo` with agent allow-list + permission checks; audit via `system_events` (`subsystem=intelligence`).
4. **Untrusted retrieval** — all assembled context wraps excerpts in `<<<UNTRUSTED_REPOSITORY_CONTENT>>>` markers after an explicit system preamble.
5. **ModelRouter optional** — summarization uses `select_for_tier("economy")`; provider failures fall back to heuristic summary and must not corrupt prior completed indexes.
6. **Service interface** — `ProjectIntelligence` in `app/interfaces/intelligence.py` is the consumption boundary for future voice/computer/proactive engines.
7. **Credentials** — indexing never reads or embeds API keys; providers remain behind ModelRouter / CredentialStore.

## Consequences

- Migration `004_phase3` adds index tables.
- APIs under `/api/v1/projects/{id}/intelligence/*`.
- Agent tool allow-list is enforced strictly when `agent_id` is supplied.
- Lexical search ships now; `embedding_ref` remains reserved for later semantic retrieval.
