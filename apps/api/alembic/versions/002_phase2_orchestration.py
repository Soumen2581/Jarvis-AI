"""phase2 orchestration schema

Revision ID: 002_phase2
Revises: 001_phase1
Create Date: 2026-11-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "002_phase2"
down_revision: Union[str, None] = "001_phase1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "execution_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_text", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False, server_default="analyze"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("plan_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "context_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("autonomy_level", sa.String(length=10), nullable=False, server_default="1"),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_execution_sessions_project_id", "execution_sessions", ["project_id"])
    op.create_index("ix_execution_sessions_status", "execution_sessions", ["status"])
    op.create_index("ix_execution_sessions_mode", "execution_sessions", ["mode"])

    op.add_column("tasks", sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("tasks", sa.Column("node_key", sa.String(length=100), nullable=True))
    op.add_column("tasks", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tasks", sa.Column("max_retries", sa.Integer(), nullable=False, server_default="2"))
    op.add_column("tasks", sa.Column("last_error", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_tasks_execution_session_id",
        "tasks",
        "execution_sessions",
        ["execution_session_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_tasks_execution_session_id", "tasks", ["execution_session_id"])
    op.create_index("ix_tasks_node_key", "tasks", ["node_key"])

    op.add_column(
        "agent_runs",
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("agent_runs", sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("agent_runs", sa.Column("worker_id", sa.String(length=128), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column(
            "input_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "agent_runs",
        sa.Column("output_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_foreign_key(
        "fk_agent_runs_execution_session_id",
        "agent_runs",
        "execution_sessions",
        ["execution_session_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_agent_runs_execution_session_id", "agent_runs", ["execution_session_id"])

    op.create_table(
        "task_dependencies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("depends_on_task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["depends_on_task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "depends_on_task_id", name="uq_task_dependency_edge"),
    )
    op.create_index("ix_task_dependencies_execution_session_id", "task_dependencies", ["execution_session_id"])
    op.create_index("ix_task_dependencies_task_id", "task_dependencies", ["task_id"])
    op.create_index("ix_task_dependencies_depends_on_task_id", "task_dependencies", ["depends_on_task_id"])

    op.create_table(
        "agent_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_events_execution_session_id", "agent_events", ["execution_session_id"])
    op.create_index("ix_agent_events_sequence", "agent_events", ["sequence"])
    op.create_index("ix_agent_events_event_type", "agent_events", ["event_type"])
    op.create_index("ix_agent_events_task_id", "agent_events", ["task_id"])
    op.create_index("ix_agent_events_created_at", "agent_events", ["created_at"])
    op.create_index(
        "ix_agent_events_session_sequence",
        "agent_events",
        ["execution_session_id", "sequence"],
        unique=True,
    )

    op.create_table(
        "file_leases",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("path", sa.String(length=1000), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="read"),
        sa.Column("holder_agent", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_file_leases_execution_session_id", "file_leases", ["execution_session_id"])
    op.create_index("ix_file_leases_task_id", "file_leases", ["task_id"])
    op.create_index("ix_file_leases_path", "file_leases", ["path"])
    op.create_index("ix_file_leases_expires_at", "file_leases", ["expires_at"])

    op.create_table(
        "worker_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("job_type", sa.String(length=64), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_by", sa.String(length=128), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_worker_jobs_idempotency"),
    )
    op.create_index("ix_worker_jobs_job_type", "worker_jobs", ["job_type"])
    op.create_index("ix_worker_jobs_status", "worker_jobs", ["status"])
    op.create_index("ix_worker_jobs_execution_session_id", "worker_jobs", ["execution_session_id"])
    op.create_index("ix_worker_jobs_task_id", "worker_jobs", ["task_id"])
    op.create_index("ix_worker_jobs_available_at", "worker_jobs", ["available_at"])
    op.create_index("ix_worker_jobs_claimed_by", "worker_jobs", ["claimed_by"])


def downgrade() -> None:
    op.drop_table("worker_jobs")
    op.drop_table("file_leases")
    op.drop_table("agent_events")
    op.drop_table("task_dependencies")
    op.drop_constraint("fk_agent_runs_execution_session_id", "agent_runs", type_="foreignkey")
    op.drop_index("ix_agent_runs_execution_session_id", table_name="agent_runs")
    op.drop_column("agent_runs", "output_payload")
    op.drop_column("agent_runs", "input_payload")
    op.drop_column("agent_runs", "worker_id")
    op.drop_column("agent_runs", "attempt")
    op.drop_column("agent_runs", "execution_session_id")
    op.drop_constraint("fk_tasks_execution_session_id", "tasks", type_="foreignkey")
    op.drop_index("ix_tasks_node_key", table_name="tasks")
    op.drop_index("ix_tasks_execution_session_id", table_name="tasks")
    op.drop_column("tasks", "last_error")
    op.drop_column("tasks", "max_retries")
    op.drop_column("tasks", "retry_count")
    op.drop_column("tasks", "node_key")
    op.drop_column("tasks", "execution_session_id")
    op.drop_table("execution_sessions")
