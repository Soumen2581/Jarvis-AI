"""phase 9 m4 model routing budgets

Revision ID: 013_phase9_m4
Revises: 012_phase9_m3
Create Date: 2026-11-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "013_phase9_m4"
down_revision: Union[str, None] = "012_phase9_m3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_budget_limits",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("scope_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("period", sa.String(length=16), nullable=False, server_default="daily"),
        sa.Column("limit_usd", sa.Numeric(14, 6), nullable=False),
        sa.Column("warn_ratio", sa.Numeric(5, 4), nullable=False, server_default="0.8000"),
        sa.Column("max_request_usd", sa.Numeric(14, 6), nullable=True),
        sa.Column("enabled", sa.String(length=8), nullable=False, server_default="true"),
        sa.Column("extra_data", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope_type", "scope_id", "period", name="uq_ai_budget_limits_scope_period"),
    )
    op.create_index("ix_ai_budget_limits_scope_type", "ai_budget_limits", ["scope_type"])
    op.create_index("ix_ai_budget_limits_scope_id", "ai_budget_limits", ["scope_id"])

    # Extend usage_events first so reservations can FK to it
    op.add_column("usage_events", sa.Column("task_class", sa.String(length=32), nullable=True))
    op.add_column("usage_events", sa.Column("routing_tier", sa.String(length=32), nullable=True))
    op.add_column("usage_events", sa.Column("routing_rationale", sa.Text(), nullable=True))
    op.add_column("usage_events", sa.Column("estimated_cost_usd", sa.Numeric(12, 6), nullable=True))
    op.add_column("usage_events", sa.Column("reservation_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("usage_events", sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("usage_events", sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("usage_events", sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("usage_events", sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("usage_events", sa.Column("client_request_id", sa.String(length=120), nullable=True))
    op.add_column("usage_events", sa.Column("status", sa.String(length=32), nullable=False, server_default="ok"))
    op.add_column("usage_events", sa.Column("failure_reason", sa.Text(), nullable=True))
    op.add_column("usage_events", sa.Column("pricing_unknown", sa.String(length=8), nullable=False, server_default="false"))
    op.add_column(
        "usage_events",
        sa.Column("extra_data", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_usage_events_task_class", "usage_events", ["task_class"])
    op.create_index("ix_usage_events_reservation_id", "usage_events", ["reservation_id"])
    op.create_index("ix_usage_events_user_id", "usage_events", ["user_id"])
    op.create_index("ix_usage_events_project_id", "usage_events", ["project_id"])
    op.create_index("ix_usage_events_execution_session_id", "usage_events", ["execution_session_id"])
    op.create_index("ix_usage_events_conversation_id", "usage_events", ["conversation_id"])
    op.create_index("ix_usage_events_client_request_id", "usage_events", ["client_request_id"])
    op.create_index("ix_usage_events_status", "usage_events", ["status"])

    op.create_table(
        "ai_budget_reservations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("client_request_id", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="reserved"),
        sa.Column("estimated_usd", sa.Numeric(14, 6), nullable=False),
        sa.Column("actual_usd", sa.Numeric(14, 6), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("task_class", sa.String(length=32), nullable=False, server_default="chat"),
        sa.Column("routing_tier", sa.String(length=32), nullable=True),
        sa.Column("routing_rationale", sa.Text(), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("usage_event_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("denial_reason", sa.Text(), nullable=True),
        sa.Column("pricing_unknown", sa.String(length=8), nullable=False, server_default="false"),
        sa.Column("extra_data", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["usage_event_id"], ["usage_events.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_request_id", name="uq_ai_budget_reservations_client_request"),
    )
    op.create_index("ix_ai_budget_reservations_status", "ai_budget_reservations", ["status"])
    op.create_index("ix_ai_budget_reservations_user_id", "ai_budget_reservations", ["user_id"])
    op.create_index("ix_ai_budget_reservations_project_id", "ai_budget_reservations", ["project_id"])
    op.create_index("ix_ai_budget_reservations_execution_session_id", "ai_budget_reservations", ["execution_session_id"])
    op.create_index("ix_ai_budget_reservations_conversation_id", "ai_budget_reservations", ["conversation_id"])
    op.create_index("ix_ai_budget_reservations_created_at", "ai_budget_reservations", ["created_at"])


def downgrade() -> None:
    op.drop_table("ai_budget_reservations")
    op.drop_index("ix_usage_events_status", table_name="usage_events")
    op.drop_index("ix_usage_events_client_request_id", table_name="usage_events")
    op.drop_index("ix_usage_events_conversation_id", table_name="usage_events")
    op.drop_index("ix_usage_events_execution_session_id", table_name="usage_events")
    op.drop_index("ix_usage_events_project_id", table_name="usage_events")
    op.drop_index("ix_usage_events_user_id", table_name="usage_events")
    op.drop_index("ix_usage_events_reservation_id", table_name="usage_events")
    op.drop_index("ix_usage_events_task_class", table_name="usage_events")
    for col in (
        "extra_data",
        "pricing_unknown",
        "failure_reason",
        "status",
        "client_request_id",
        "conversation_id",
        "execution_session_id",
        "project_id",
        "user_id",
        "reservation_id",
        "estimated_cost_usd",
        "routing_rationale",
        "routing_tier",
        "task_class",
    ):
        op.drop_column("usage_events", col)
    op.drop_table("ai_budget_limits")
