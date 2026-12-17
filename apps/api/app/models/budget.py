"""AI budget limits and reservations — Phase 9 M4 (DB-backed accounting)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AiBudgetLimit(Base):
    """Spend limit for a scope + period. scope_id NULL = global."""

    __tablename__ = "ai_budget_limits"
    __table_args__ = (
        UniqueConstraint(
            "scope_type",
            "scope_id",
            "period",
            name="uq_ai_budget_limits_scope_period",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # global | user | project | execution | conversation
    scope_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    period: Mapped[str] = mapped_column(String(16), nullable=False, default="daily")  # daily|monthly|total
    limit_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False)
    warn_ratio: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False, default=Decimal("0.8000"))
    max_request_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    enabled: Mapped[str] = mapped_column(String(8), nullable=False, default="true")
    extra_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AiBudgetReservation(Base):
    __tablename__ = "ai_budget_reservations"
    __table_args__ = (
        UniqueConstraint("client_request_id", name="uq_ai_budget_reservations_client_request"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    client_request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="reserved", index=True)
    # reserved | committed | released | denied
    estimated_usd: Mapped[Decimal] = mapped_column(Numeric(14, 6), nullable=False)
    actual_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    task_class: Mapped[str] = mapped_column(String(32), nullable=False, default="chat")
    routing_tier: Mapped[str | None] = mapped_column(String(32), nullable=True)
    routing_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    execution_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    usage_event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("usage_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    denial_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    pricing_unknown: Mapped[str] = mapped_column(String(8), nullable=False, default="false")
    extra_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
