"""Memory entry schemas."""

from datetime import datetime
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import MemoryCategory, MemoryScope


class MemoryCreate(BaseModel):
    project_id: UUID | None = None
    scope: MemoryScope = MemoryScope.PROJECT
    category: MemoryCategory = MemoryCategory.OTHER
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    extra_data: dict[str, Any] = Field(default_factory=dict)
    # Explicit opt-in required for global memory writes
    approve_global: bool = False

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if self.scope == MemoryScope.PROJECT and self.project_id is None:
            raise ValueError("project_id is required for project-scoped memory")
        if self.scope == MemoryScope.GLOBAL and not self.approve_global:
            raise ValueError(
                "Global memory requires approve_global=true (user-approved cross-project context)"
            )
        return self


class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None
    scope: MemoryScope
    category: MemoryCategory
    title: str
    content: str
    embedding_ref: str | None = None
    extra_data: dict[str, Any]
    created_at: datetime
