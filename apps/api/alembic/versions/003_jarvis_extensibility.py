"""jarvis extensibility foundations

Revision ID: 003_jarvis
Revises: 002_phase2
Create Date: 2026-11-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "003_jarvis"
down_revision: Union[str, None] = "002_phase2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "memory_entries",
        sa.Column("scope", sa.String(length=32), nullable=False, server_default="project"),
    )
    op.add_column("memory_entries", sa.Column("embedding_ref", sa.String(length=200), nullable=True))
    op.create_index("ix_memory_entries_scope", "memory_entries", ["scope"])
    op.alter_column("memory_entries", "project_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)

    op.create_table(
        "system_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("subsystem", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_system_events_sequence", "system_events", ["sequence"])
    op.create_index("ix_system_events_subsystem", "system_events", ["subsystem"])
    op.create_index("ix_system_events_event_type", "system_events", ["event_type"])
    op.create_index("ix_system_events_project_id", "system_events", ["project_id"])
    op.create_index("ix_system_events_execution_session_id", "system_events", ["execution_session_id"])
    op.create_index("ix_system_events_created_at", "system_events", ["created_at"])
    op.create_index("ix_system_events_subsystem_sequence", "system_events", ["subsystem", "sequence"], unique=True)


def downgrade() -> None:
    op.drop_table("system_events")
    op.drop_index("ix_memory_entries_scope", table_name="memory_entries")
    op.drop_column("memory_entries", "embedding_ref")
    op.drop_column("memory_entries", "scope")
    # Re-tighten project_id only if no global rows exist; safest for downgrade in dev:
    op.execute("DELETE FROM memory_entries WHERE project_id IS NULL")
    op.alter_column("memory_entries", "project_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
