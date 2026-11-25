"""Default intent router — developer domain bridges to existing orchestrator."""

from __future__ import annotations

from app.interfaces.intent import IntentDomain, IntentRequest, IntentRoute, IntentRouter


class DeveloperIntentRouter(IntentRouter):
    """Conservative router used until a full JARVIS Core NLP layer exists.

    Does not call models by default. Maps clear developer phrasing to the
    existing execution/orchestrator path and leaves other domains explicit.
    """

    async def route(self, request: IntentRequest) -> IntentRoute:
        text = request.text.lower()

        if any(token in text for token in ("remember that", "save to memory", "forget that")):
            return IntentRoute(
                domain=IntentDomain.MEMORY,
                action="memory.upsert",
                confidence=0.6,
                requires_approval="global" in text or "always remember" in text,
                target_service="memory",
                payload={"text": request.text, "project_id": str(request.project_id) if request.project_id else None},
                rationale="Memory-oriented phrasing detected",
            )

        # Project Intelligence — reuse IntentRouter; do not invent a parallel intent system.
        if any(
            token in text
            for token in (
                "index the repo",
                "index repository",
                "index the codebase",
                "reindex",
                "build project intelligence",
            )
        ):
            return IntentRoute(
                domain=IntentDomain.INTELLIGENCE,
                action="intelligence.index",
                confidence=0.75,
                requires_approval=False,
                target_service="intelligence",
                payload={
                    "text": request.text,
                    "project_id": str(request.project_id) if request.project_id else None,
                    "tool_id": "repo_index",
                },
                rationale="Repository indexing phrasing detected → Project Intelligence",
            )

        if any(
            token in text
            for token in (
                "search the codebase",
                "search the repo",
                "find in the code",
                "where is",
                "project intelligence",
            )
        ):
            return IntentRoute(
                domain=IntentDomain.INTELLIGENCE,
                action="intelligence.search",
                confidence=0.7,
                requires_approval=False,
                target_service="intelligence",
                payload={
                    "text": request.text,
                    "project_id": str(request.project_id) if request.project_id else None,
                    "tool_id": "repo_search",
                },
                rationale="Codebase search / intelligence phrasing detected",
            )

        if any(token in text for token in ("schedule", "every day", "notify me", "watch for")):
            return IntentRoute(
                domain=IntentDomain.PROACTIVE,
                action="proactive.plan",
                confidence=0.55,
                requires_approval=True,
                target_service="proactive",
                payload={"text": request.text},
                rationale="Proactive/schedule phrasing detected; engine not enabled yet",
            )

        # Default: developer orchestration (current DevOS product surface)
        return IntentRoute(
            domain=IntentDomain.DEVELOPER,
            action="execution.plan",
            confidence=0.7 if request.project_id else 0.55,
            requires_approval=True,
            target_service="orchestrator",
            payload={
                "request_text": request.text,
                "project_id": str(request.project_id) if request.project_id else None,
                "channel": request.channel,
            },
            rationale="Default route to Developer Engine / orchestrator",
        )


def get_intent_router() -> IntentRouter:
    return DeveloperIntentRouter()
