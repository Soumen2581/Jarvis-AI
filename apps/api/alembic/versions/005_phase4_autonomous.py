"""phase 4 autonomous developer engine

Revision ID: 005_phase4
Revises: 004_phase3
Create Date: 2026-11-24

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "005_phase4"
down_revision: Union[str, None] = "004_phase3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "execution_worktrees",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("path", sa.String(length=1200), nullable=False),
        sa.Column("branch_name", sa.String(length=200), nullable=False),
        sa.Column("base_commit", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "has_uncommitted_changes",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("source_repo_path", sa.String(length=1200), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "extra_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("execution_session_id", name="uq_worktree_execution_session"),
        sa.UniqueConstraint("path", name="uq_worktree_path"),
    )
    op.create_index("ix_execution_worktrees_project_id", "execution_worktrees", ["project_id"])
    op.create_index(
        "ix_execution_worktrees_execution_session_id",
        "execution_worktrees",
        ["execution_session_id"],
    )
    op.create_index("ix_execution_worktrees_status", "execution_worktrees", ["status"])

    op.create_table(
        "command_audits",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("worktree_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("argv", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("cwd", sa.String(length=1200), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="running"),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("stdout", sa.Text(), nullable=False, server_default=""),
        sa.Column("stderr", sa.Text(), nullable=False, server_default=""),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("denial_reason", sa.Text(), nullable=True),
        sa.Column(
            "extra_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["worktree_id"], ["execution_worktrees.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_command_audits_project_id", "command_audits", ["project_id"])
    op.create_index("ix_command_audits_execution_session_id", "command_audits", ["execution_session_id"])
    op.create_index("ix_command_audits_agent_run_id", "command_audits", ["agent_run_id"])
    op.create_index("ix_command_audits_worktree_id", "command_audits", ["worktree_id"])
    op.create_index("ix_command_audits_status", "command_audits", ["status"])

    op.create_table(
        "execution_changesets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("worktree_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_id", sa.String(length=64), nullable=True),
        sa.Column("files_added", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_modified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("files_deleted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "changed_files",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("diff_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column(
            "test_results",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column(
            "extra_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["worktree_id"], ["execution_worktrees.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_execution_changesets_execution_session_id", "execution_changesets", ["execution_session_id"])
    op.create_index("ix_execution_changesets_worktree_id", "execution_changesets", ["worktree_id"])
    op.create_index("ix_execution_changesets_agent_run_id", "execution_changesets", ["agent_run_id"])
    op.create_index("ix_execution_changesets_agent_id", "execution_changesets", ["agent_id"])
    op.create_index("ix_execution_changesets_review_status", "execution_changesets", ["review_status"])

    op.create_table(
        "code_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("execution_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("changeset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewer_agent", sa.String(length=64), nullable=False, server_default="code_reviewer"),
        sa.Column(
            "author_agents",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("verdict", sa.String(length=32), nullable=True),
        sa.Column(
            "findings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "security_concerns",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "quality_notes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "unintended_changes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("self_review_blocked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "extra_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["changeset_id"], ["execution_changesets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["execution_session_id"], ["execution_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_code_reviews_execution_session_id", "code_reviews", ["execution_session_id"])
    op.create_index("ix_code_reviews_changeset_id", "code_reviews", ["changeset_id"])
    op.create_index("ix_code_reviews_status", "code_reviews", ["status"])


def downgrade() -> None:
    op.drop_table("code_reviews")
    op.drop_table("execution_changesets")
    op.drop_table("command_audits")
    op.drop_table("execution_worktrees")
