"""Project request/response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AutonomyLevel, ProjectStatus


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    git_url: str | None = Field(default=None, max_length=500)
    local_path: str | None = Field(default=None, max_length=1000)
    default_branch: str = Field(default="main", max_length=100)
    autonomy_level: AutonomyLevel = AutonomyLevel.SUGGEST


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    git_url: str | None = None
    local_path: str | None = None
    default_branch: str | None = None
    autonomy_level: AutonomyLevel | None = None
    status: ProjectStatus | None = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID | None = None
    name: str
    description: str | None
    git_url: str | None
    local_path: str | None
    default_branch: str
    autonomy_level: AutonomyLevel
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime
