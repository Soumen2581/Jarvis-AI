"""Project service."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AutonomyLevel, ProjectStatus
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectUpdate


async def list_projects(db: AsyncSession) -> list[Project]:
    result = await db.execute(select(Project).order_by(Project.created_at.desc()))
    return list(result.scalars().all())


async def get_project(db: AsyncSession, project_id: UUID) -> Project | None:
    return await db.get(Project, project_id)


async def create_project(db: AsyncSession, payload: ProjectCreate) -> Project:
    project = Project(
        name=payload.name,
        description=payload.description,
        git_url=payload.git_url,
        local_path=payload.local_path,
        default_branch=payload.default_branch,
        autonomy_level=payload.autonomy_level.value
        if isinstance(payload.autonomy_level, AutonomyLevel)
        else str(payload.autonomy_level),
        status=ProjectStatus.ACTIVE.value,
    )
    db.add(project)
    await db.flush()
    await db.refresh(project)
    return project


async def update_project(db: AsyncSession, project: Project, payload: ProjectUpdate) -> Project:
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if hasattr(value, "value"):
            value = value.value
        setattr(project, key, value)
    await db.flush()
    await db.refresh(project)
    return project
