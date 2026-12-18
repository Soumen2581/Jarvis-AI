"""Historical host & service telemetry sample ORM model (Milestone 2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TelemetrySample(Base):
    __tablename__ = "telemetry_samples"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
    overall_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")
    cpu_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    external_disk_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    api_p50_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    api_p95_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    api_rpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    api_error_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    docker_running: Mapped[int | None] = mapped_column(Integer, nullable=True)
    docker_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    services_status: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
