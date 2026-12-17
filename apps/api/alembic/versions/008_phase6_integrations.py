"""phase 6 connected tools and integrations

Revision ID: 008_phase6
Revises: 007_phase5
Create Date: 2026-11-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "008_phase6"
down_revision: Union[str, None] = "007_phase5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "integration_credentials",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("integration_id", sa.String(length=64), nullable=False),
        sa.Column("key_name", sa.String(length=120), nullable=False, server_default="default"),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("token_prefix", sa.String(length=12), nullable=False, server_default=""),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("scopes", sa.String(length=500), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_integration_credentials_integration_id", "integration_credentials", ["integration_id"])
    op.create_index("ix_integration_credentials_user_id", "integration_credentials", ["user_id"])
    op.create_index("ix_integration_credentials_project_id", "integration_credentials", ["project_id"])

    op.create_table(
        "integration_audits",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("integration_id", sa.String(length=64), nullable=False),
        sa.Column("capability_id", sa.String(length=120), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="running"),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("arguments_redacted", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_redacted", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["execution_session_id"], ["execution_sessions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_integration_audits_integration_id", "integration_audits", ["integration_id"])
    op.create_index("ix_integration_audits_capability_id", "integration_audits", ["capability_id"])
    op.create_index("ix_integration_audits_project_id", "integration_audits", ["project_id"])
    op.create_index("ix_integration_audits_user_id", "integration_audits", ["user_id"])
    op.create_index(
        "ix_integration_audits_execution_session_id",
        "integration_audits",
        ["execution_session_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_integration_audits_execution_session_id", table_name="integration_audits")
    op.drop_index("ix_integration_audits_user_id", table_name="integration_audits")
    op.drop_index("ix_integration_audits_project_id", table_name="integration_audits")
    op.drop_index("ix_integration_audits_capability_id", table_name="integration_audits")
    op.drop_index("ix_integration_audits_integration_id", table_name="integration_audits")
    op.drop_table("integration_audits")
    op.drop_index("ix_integration_credentials_project_id", table_name="integration_credentials")
    op.drop_index("ix_integration_credentials_user_id", table_name="integration_credentials")
    op.drop_index("ix_integration_credentials_integration_id", table_name="integration_credentials")
    op.drop_table("integration_credentials")
