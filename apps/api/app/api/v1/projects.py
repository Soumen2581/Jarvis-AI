"""Project routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    AuthPrincipal,
    assert_project_access,
    get_authorized_project,
    get_current_principal,
    require_operator,
)
from app.db.session import get_db
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.services import projects as project_service

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectRead])
async def list_projects(
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> list[ProjectRead]:
    items = await project_service.list_projects(db)
    if principal.is_operator or principal.auth_source == "disabled":
        return [ProjectRead.model_validate(item) for item in items]
    # Viewers only see owned projects
    owned = [p for p in items if p.owner_id is not None and p.owner_id == principal.user_id]
    return [ProjectRead.model_validate(item) for item in owned]


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ProjectRead:
    project = await project_service.create_project(db, payload)
    if principal.user_id is not None:
        project.owner_id = principal.user_id
        await db.flush()
    return ProjectRead.model_validate(project)


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(
    project=Depends(get_authorized_project),
) -> ProjectRead:
    return ProjectRead.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(
    payload: ProjectUpdate,
    project=Depends(get_authorized_project),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> ProjectRead:
    await assert_project_access(db, project, principal)
    updated = await project_service.update_project(db, project, payload)
    return ProjectRead.model_validate(updated)
