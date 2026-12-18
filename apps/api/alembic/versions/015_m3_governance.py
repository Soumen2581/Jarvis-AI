"""milestone 3 durable hermes audit log and approval records

Revision ID: 015_m3_governance
Revises: 014_m2_telemetry
Create Date: 2026-12-17

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "015_m3_governance"
down_revision: Union[str, None] = "014_m2_telemetry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "hermes_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "timestamp",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("actor", sa.String(length=128), nullable=False),
        sa.Column("conversation_id", sa.String(length=128), nullable=True),
        sa.Column("hermes_run_id", sa.String(length=128), nullable=True),
        sa.Column("tool_name", sa.String(length=128), nullable=True),
        sa.Column("permission_decision", sa.String(length=64), nullable=False),
        sa.Column("approval_identity", sa.String(length=128), nullable=True),
        sa.Column("execution_outcome", sa.String(length=64), nullable=False),
        sa.Column("detail", sa.String(length=500), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_hermes_audit_logs_timestamp", "hermes_audit_logs", ["timestamp"])
    op.create_index("ix_hermes_audit_logs_action", "hermes_audit_logs", ["action"])
    op.create_index("ix_hermes_audit_logs_conversation_id", "hermes_audit_logs", ["conversation_id"])
    op.create_index("ix_hermes_audit_logs_hermes_run_id", "hermes_audit_logs", ["hermes_run_id"])

    op.create_table(
        "hermes_approval_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("run_id", sa.String(length=128), nullable=False),
        sa.Column("tool_name", sa.String(length=128), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("command_preview", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_by", sa.String(length=128), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_id"),
    )
    op.create_index("ix_hermes_approval_requests_request_id", "hermes_approval_requests", ["request_id"])
    op.create_index("ix_hermes_approval_requests_run_id", "hermes_approval_requests", ["run_id"])
    op.create_index("ix_hermes_approval_requests_status", "hermes_approval_requests", ["status"])
    op.create_index("ix_hermes_approval_requests_expires_at", "hermes_approval_requests", ["expires_at"])


def downgrade() -> None:
    op.drop_table("hermes_approval_requests")
    op.drop_table("hermes_audit_logs")
