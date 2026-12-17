"""phase 5 persistent personal intelligence memory

Revision ID: 007_phase5
Revises: 006_phase45
Create Date: 2026-11-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "007_phase5"
down_revision: Union[str, None] = "006_phase45"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "memory_entries",
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="approved",
        ),
    )
    op.add_column(
        "memory_entries",
        sa.Column("source", sa.String(length=64), nullable=False, server_default="user"),
    )
    op.add_column(
        "memory_entries",
        sa.Column("source_ref", sa.String(length=200), nullable=True),
    )
    op.add_column(
        "memory_entries",
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.7"),
    )
    op.add_column(
        "memory_entries",
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
    )
    op.add_column(
        "memory_entries",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "memory_entries",
        sa.Column("review_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "memory_entries",
        sa.Column("superseded_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "memory_entries",
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "memory_entries",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_memory_entries_status", "memory_entries", ["status"])
    op.create_index(
        "ix_memory_entries_verification_status",
        "memory_entries",
        ["verification_status"],
    )
    op.create_index(
        "ix_memory_entries_superseded_by_id",
        "memory_entries",
        ["superseded_by_id"],
    )
    op.create_index(
        "ix_memory_entries_created_by_id",
        "memory_entries",
        ["created_by_id"],
    )
    op.create_foreign_key(
        "fk_memory_entries_superseded_by_id",
        "memory_entries",
        "memory_entries",
        ["superseded_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_memory_entries_created_by_id",
        "memory_entries",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_memory_entries_created_by_id", "memory_entries", type_="foreignkey")
    op.drop_constraint("fk_memory_entries_superseded_by_id", "memory_entries", type_="foreignkey")
    op.drop_index("ix_memory_entries_created_by_id", table_name="memory_entries")
    op.drop_index("ix_memory_entries_superseded_by_id", table_name="memory_entries")
    op.drop_index("ix_memory_entries_verification_status", table_name="memory_entries")
    op.drop_index("ix_memory_entries_status", table_name="memory_entries")
    op.drop_column("memory_entries", "updated_at")
    op.drop_column("memory_entries", "created_by_id")
    op.drop_column("memory_entries", "superseded_by_id")
    op.drop_column("memory_entries", "review_at")
    op.drop_column("memory_entries", "expires_at")
    op.drop_column("memory_entries", "verification_status")
    op.drop_column("memory_entries", "confidence")
    op.drop_column("memory_entries", "source_ref")
    op.drop_column("memory_entries", "source")
    op.drop_column("memory_entries", "status")
