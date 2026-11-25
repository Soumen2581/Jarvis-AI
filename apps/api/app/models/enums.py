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
    ARCHITECTURE = "architecture"
    CONVENTION = "convention"
    DEPENDENCY = "dependency"
    BUG = "bug"
    SOLUTION = "solution"
    FAILURE = "failure"
    INSTRUCTION = "instruction"
    OTHER = "other"


class MemoryScope(StrEnum):
    PROJECT = "project"
    GLOBAL = "global"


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
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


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
