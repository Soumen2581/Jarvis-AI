"""Shared domain enums."""

from enum import StrEnum


class AutonomyLevel(StrEnum):
    SUGGEST = "1"
    IMPLEMENT_WITH_APPROVAL = "2"
    FULL_PR = "3"
    MAINTENANCE = "4"


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"


class TaskStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class MemoryCategory(StrEnum):
    # Legacy Phase 1–3 categories (kept for compatibility)
    ARCHITECTURE = "architecture"
    CONVENTION = "convention"
    DEPENDENCY = "dependency"
    BUG = "bug"
    SOLUTION = "solution"
    FAILURE = "failure"
    INSTRUCTION = "instruction"
    OTHER = "other"
    # Phase 5 personal / project intelligence categories
    PERSONAL_PREFERENCE = "personal_preference"
    DEVELOPMENT_PREFERENCE = "development_preference"
    PROJECT_ARCHITECTURE = "project_architecture"
    PROJECT_DECISION = "project_decision"
    PROJECT_HISTORY = "project_history"
    TECHNICAL_KNOWLEDGE = "technical_knowledge"
    WORKFLOW = "workflow"
    OUTSTANDING_TASK = "outstanding_task"
    KNOWN_ISSUE = "known_issue"


class MemoryScope(StrEnum):
    PROJECT = "project"
    GLOBAL = "global"


class MemoryStatus(StrEnum):
    CANDIDATE = "candidate"
    APPROVED = "approved"
    REJECTED = "rejected"
    ARCHIVED = "archived"
    SUPERSEDED = "superseded"


class MemoryVerification(StrEnum):
    UNVERIFIED = "unverified"
    USER_CONFIRMED = "user_confirmed"
    SYSTEM_DERIVED = "system_derived"
    CONFLICTING = "conflicting"


class IndexRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExecutionStatus(StrEnum):
    DRAFT = "draft"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    RUNNING = "running"
    AWAITING_CHANGE_REVIEW = "awaiting_change_review"
    CHANGES_APPROVED = "changes_approved"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    ROLLED_BACK = "rolled_back"


class WorktreeStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    DIRTY = "dirty"
    CLEANING = "cleaning"
    REMOVED = "removed"
    FAILED = "failed"


class ChangeReviewStatus(StrEnum):
    PENDING = "pending"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class CommandAuditStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    DENIED = "denied"


class ExecutionMode(StrEnum):
    PLAN_ONLY = "plan_only"
    ANALYZE = "analyze"
    FULL = "full"


class WorkerJobStatus(StrEnum):
    PENDING = "pending"
    CLAIMED = "claimed"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DEAD = "dead"


class FileLeaseMode(StrEnum):
    READ = "read"
    WRITE = "write"


class AgentEventType(StrEnum):
    EXECUTION_STARTED = "execution.started"
    PLAN_GENERATED = "plan.generated"
    PLAN_APPROVED = "plan.approved"
    PLAN_REJECTED = "plan.rejected"
    DAG_CREATED = "dag.created"
    TASK_QUEUED = "task.queued"
    TASK_READY = "task.ready"
    AGENT_ASSIGNED = "agent.assigned"
    AGENT_STARTED = "agent.started"
    AGENT_PROGRESS = "agent.progress"
    AGENT_COMPLETED = "agent.completed"
    AGENT_FAILED = "agent.failed"
    DEPENDENCY_UPDATED = "dependency.updated"
    RETRY_SCHEDULED = "retry.scheduled"
    LEASE_ACQUIRED = "lease.acquired"
    LEASE_RELEASED = "lease.released"
    LEASE_CONFLICT = "lease.conflict"
    EXECUTION_COMPLETED = "execution.completed"
    EXECUTION_FAILED = "execution.failed"
    EXECUTION_CANCELLED = "execution.cancelled"
    WORKER_HEARTBEAT = "worker.heartbeat"
    WORKTREE_CREATED = "worktree.created"
    WORKTREE_LOCKED = "worktree.locked"
    WORKTREE_REMOVED = "worktree.removed"
    WORKTREE_ROLLBACK = "worktree.rollback"
    FILE_WRITTEN = "file.written"
    FILE_DELETED = "file.deleted"
    COMMAND_STARTED = "command.started"
    COMMAND_FINISHED = "command.finished"
    COMMAND_DENIED = "command.denied"
    DIFF_GENERATED = "diff.generated"
    REVIEW_STARTED = "review.started"
    REVIEW_COMPLETED = "review.completed"
    CHANGES_APPROVED = "changes.approved"
    CHANGES_REJECTED = "changes.rejected"
    HANDOFF = "agent.handoff"
