"""Memory entry schemas — Phase 5 lifecycle and provenance."""

from datetime import datetime
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import (
    MemoryCategory,
    MemoryScope,
    MemoryStatus,
    MemoryVerification,
)


class MemoryCreate(BaseModel):
    project_id: UUID | None = None
    scope: MemoryScope = MemoryScope.PROJECT
    category: MemoryCategory = MemoryCategory.OTHER
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    status: MemoryStatus = MemoryStatus.APPROVED
    source: str = Field(default="user", max_length=64)
    source_ref: str | None = Field(default=None, max_length=200)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    verification_status: MemoryVerification = MemoryVerification.UNVERIFIED
    expires_at: datetime | None = None
    review_at: datetime | None = None
    extra_data: dict[str, Any] = Field(default_factory=dict)
    # Explicit opt-in required for global memory writes
    approve_global: bool = False
    # When True, create as candidate even if status says approved (ingestion path)
    as_candidate: bool = False

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if self.scope == MemoryScope.PROJECT and self.project_id is None:
            raise ValueError("project_id is required for project-scoped memory")
        if self.scope == MemoryScope.GLOBAL and not self.approve_global:
            raise ValueError(
                "Global memory requires approve_global=true (user-approved cross-project context)"
            )
        if self.as_candidate:
            self.status = MemoryStatus.CANDIDATE
        return self


class MemoryUpdate(BaseModel):
    category: MemoryCategory | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = Field(default=None, min_length=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    verification_status: MemoryVerification | None = None
    expires_at: datetime | None = None
    review_at: datetime | None = None
    extra_data: dict[str, Any] | None = None


class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None
    created_by_id: UUID | None = None
    scope: MemoryScope
    category: MemoryCategory
    status: MemoryStatus
    title: str
    content: str
    source: str = "user"
    source_ref: str | None = None
    confidence: float = 0.7
    verification_status: MemoryVerification = MemoryVerification.UNVERIFIED
    expires_at: datetime | None = None
    review_at: datetime | None = None
    superseded_by_id: UUID | None = None
    embedding_ref: str | None = None
    extra_data: dict[str, Any]
    created_at: datetime
    updated_at: datetime | None = None


class MemorySearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    project_id: UUID | None = None
    include_global: bool = True
    categories: list[MemoryCategory] | None = None
    statuses: list[MemoryStatus] | None = None
    limit: int = Field(default=20, ge=1, le=100)
    mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"


class MemorySearchHit(BaseModel):
    memory: MemoryRead
    score: float
    provenance: dict[str, Any] = Field(default_factory=dict)


class MemorySearchResponse(BaseModel):
    query: str
    hits: list[MemorySearchHit]
    retrieval_mode: str = "keyword"
    memory_retrieval_mode: str = "keyword"
    wrapped_context: str = ""


class MemoryIngestRequest(BaseModel):
    """Controlled candidate ingestion from explicit context / execution summaries."""

    project_id: UUID | None = None
    scope: MemoryScope = MemoryScope.PROJECT
    category: MemoryCategory = MemoryCategory.PROJECT_HISTORY
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    source: str = Field(default="execution", max_length=64)
    source_ref: str | None = None
    confidence: float = Field(default=0.55, ge=0.0, le=1.0)
    approve_global: bool = False
    extra_data: dict[str, Any] = Field(default_factory=dict)


class MemoryConflictRead(BaseModel):
    left: MemoryRead
    right: MemoryRead
    reason: str


class MemoryDuplicateGroup(BaseModel):
    fingerprint: str
    entries: list[MemoryRead]
