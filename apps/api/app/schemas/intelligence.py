"""Project Intelligence API schemas."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.interfaces.intelligence import IntelligenceHit, IntelligenceSnapshot
from app.models.enums import IndexRunStatus


class IndexRequest(BaseModel):
    write_project_memory: bool = True


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=20, ge=1, le=100)


class IndexRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    status: IndexRunStatus
    root_path: str
    file_count: int
    chunk_count: int
    summary: str | None
    error: str | None
    cancel_requested: bool
    model_provider: str | None
    model_name: str | None
    extra_data: dict[str, Any]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class IndexedChunkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    index_run_id: UUID
    path: str
    start_line: int
    end_line: int
    content: str
    content_hash: str
    language: str | None
    byte_size: int
    embedding_ref: str | None
    sequence: int
    created_at: datetime


class SearchResponse(BaseModel):
    project_id: UUID
    query: str
    hits: list[IntelligenceHit]
    untrusted_context: str
    system_preamble_preserved: bool = True


class IntelligenceSnapshotRead(IntelligenceSnapshot):
    pass
