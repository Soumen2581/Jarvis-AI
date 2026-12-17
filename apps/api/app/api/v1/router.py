"""API v1 router aggregate."""

from fastapi import APIRouter

from app.api.v1 import (
    agents,
    ai,
    assistant,
    auth_routes,
    compat,
    executions,
    health,
    integrations,
    intelligence,
    jarvis,
    jarvis_agents,
    jarvis_hermes,
    jarvis_internal,
    jarvis_models,
    jarvis_voice,
    memory,
    overview,
    proactive,
    projects,
    sandbox,
    tasks,
    tools,
    voice,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth_routes.router, prefix="/api/v1")
api_router.include_router(projects.router, prefix="/api/v1")
api_router.include_router(intelligence.router, prefix="/api/v1")
api_router.include_router(tasks.router, prefix="/api/v1")
api_router.include_router(agents.router, prefix="/api/v1")
api_router.include_router(memory.router, prefix="/api/v1")
api_router.include_router(overview.router, prefix="/api/v1")
api_router.include_router(ai.router, prefix="/api/v1")
api_router.include_router(executions.router, prefix="/api/v1")
api_router.include_router(tools.router, prefix="/api/v1")
api_router.include_router(jarvis.router, prefix="/api/v1")
api_router.include_router(jarvis_agents.router, prefix="/api/v1")
api_router.include_router(jarvis_hermes.router, prefix="/api/v1")
api_router.include_router(jarvis_internal.router, prefix="/api/v1")
api_router.include_router(jarvis_models.router, prefix="/api/v1")
api_router.include_router(jarvis_voice.router, prefix="/api/v1")
api_router.include_router(compat.router, prefix="/api/v1")
api_router.include_router(sandbox.router, prefix="/api/v1")
api_router.include_router(integrations.router, prefix="/api/v1")
api_router.include_router(voice.router, prefix="/api/v1")
api_router.include_router(proactive.router, prefix="/api/v1")
api_router.include_router(assistant.router, prefix="/api/v1")
