"""JARVIS foundation endpoints — intent routing, approval policies, health, flags."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, get_current_principal
from app.db.session import get_db
from app.interfaces.intent import IntentRequest, IntentRoute
from app.schemas.jarvis_platform import FeatureFlagsResponse, RuntimeHealthResponse
from app.services.approvals import ApprovalPolicy, list_approval_policies
from app.services.event_bus import publish_system_event
from app.services.intent import get_intent_router
from app.services.system_health import collect_runtime_health, get_feature_flags

router = APIRouter(prefix="/jarvis", tags=["jarvis"])


@router.post("/intent", response_model=IntentRoute)
async def route_intent(
    payload: IntentRequest,
    db: AsyncSession = Depends(get_db),
) -> IntentRoute:
    router_impl = get_intent_router()
    route = await router_impl.route(payload)
    await publish_system_event(
        db,
        subsystem="jarvis.core",
        event_type="intent.routed",
        message=f"Routed to {route.domain.value}:{route.action}",
        project_id=payload.project_id,
        payload=route.model_dump(mode="json"),
    )
    return route


@router.get("/approvals", response_model=list[ApprovalPolicy])
async def get_approval_policies() -> list[ApprovalPolicy]:
    return list_approval_policies()


@router.get("/flags", response_model=FeatureFlagsResponse)
async def get_jarvis_flags(
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> FeatureFlagsResponse:
    return get_feature_flags()


@router.get("/health", response_model=RuntimeHealthResponse)
async def get_jarvis_health(
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> RuntimeHealthResponse:
    return await collect_runtime_health()


@router.get("/telemetry/history")
async def get_telemetry_history(
    window: str = "1h",
    limit: int = 720,
    db: AsyncSession = Depends(get_db),
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    from app.services.telemetry_history import query_telemetry_history

    return await query_telemetry_history(db, window=window, limit=limit)


@router.get("/git/status")
async def get_projects_git_status(
    db: AsyncSession = Depends(get_db),
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    from sqlalchemy import select

    from app.models.enums import ProjectStatus
    from app.models.project import Project
    from app.services.project_continuity import inspect_repo_state

    projects = list(
        (
            await db.execute(
                select(Project)
                .where(Project.status != ProjectStatus.ARCHIVED.value)
                .order_by(Project.updated_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    items = []
    for p in projects:
        repo = await inspect_repo_state(p.local_path)
        items.append(
            {
                "project_id": str(p.id),
                "name": p.name,
                "status": p.status,
                "git_url": p.git_url,
                "default_branch": p.default_branch,
                "local_path": p.local_path,
                "repo": repo,
            }
        )
    return {"count": len(items), "repositories": items}


@router.get("/tests/recent")
async def get_recent_test_runs(
    limit: int = 40,
    db: AsyncSession = Depends(get_db),
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    from sqlalchemy import select

    from app.models.command_audit import CommandAudit
    from app.models.execution import ExecutionSession

    lim = max(1, min(limit, 100))
    audits = list(
        (
            await db.execute(
                select(CommandAudit).order_by(CommandAudit.started_at.desc()).limit(lim)
            )
        )
        .scalars()
        .all()
    )
    executions = list(
        (
            await db.execute(
                select(ExecutionSession).order_by(ExecutionSession.updated_at.desc()).limit(15)
            )
        )
        .scalars()
        .all()
    )
    return {
        "commands": [
            {
                "id": str(a.id),
                "project_id": str(a.project_id) if a.project_id else None,
                "execution_session_id": (
                    str(a.execution_session_id) if a.execution_session_id else None
                ),
                "argv": a.argv or [],
                "cwd": a.cwd,
                "status": a.status,
                "exit_code": a.exit_code,
                "started_at": a.started_at.isoformat() if a.started_at else None,
                "finished_at": a.finished_at.isoformat() if a.finished_at else None,
                "stderr_preview": (a.stderr or "")[:240],
                "stdout_preview": (a.stdout or "")[:240],
            }
            for a in audits
        ],
        "executions": [
            {
                "id": str(e.id),
                "project_id": str(e.project_id) if e.project_id else None,
                "status": e.status,
                "mode": e.mode,
                "request_text": (e.request_text or "")[:120],
                "updated_at": e.updated_at.isoformat() if e.updated_at else None,
            }
            for e in executions
        ],
    }
