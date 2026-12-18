"""milestone 2 historical telemetry samples

Revision ID: 014_m2_telemetry
Revises: 013_phase9_m4
Create Date: 2026-12-17

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "014_m2_telemetry"
down_revision: Union[str, None] = "013_phase9_m4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "telemetry_samples",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("overall_status", sa.String(length=32), nullable=False),
        sa.Column("cpu_percent", sa.Float(), nullable=True),
        sa.Column("memory_percent", sa.Float(), nullable=True),
        sa.Column("disk_percent", sa.Float(), nullable=True),
        sa.Column("external_disk_percent", sa.Float(), nullable=True),
        sa.Column("api_p50_ms", sa.Float(), nullable=True),
        sa.Column("api_p95_ms", sa.Float(), nullable=True),
        sa.Column("api_rpm", sa.Float(), nullable=True),
        sa.Column("api_error_rate", sa.Float(), nullable=True),
        sa.Column("docker_running", sa.Integer(), nullable=True),
        sa.Column("docker_total", sa.Integer(), nullable=True),
        sa.Column(
            "services_status",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_telemetry_samples_recorded_at",
        "telemetry_samples",
        ["recorded_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_telemetry_samples_recorded_at", table_name="telemetry_samples")
    op.drop_table("telemetry_samples")
