"""API v1 router aggregate."""

from fastapi import APIRouter

from app.api.v1 import (
    agents,
    ai,
    assistant,
    auth_routes,
    executions,
    health,
    integrations,
    voice,
    proactive,
    intelligence,
    jarvis,
    memory,
    overview,
    projects,
    sandbox,
    tasks,
    tools,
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
api_router.include_router(sandbox.router, prefix="/api/v1")
api_router.include_router(integrations.router, prefix="/api/v1")
api_router.include_router(voice.router, prefix="/api/v1")
api_router.include_router(proactive.router, prefix="/api/v1")
api_router.include_router(assistant.router, prefix="/api/v1")
