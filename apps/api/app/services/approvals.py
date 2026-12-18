"""Approval policy registry & unified 3-level autonomy model (Milestone 3).

Bridges legacy `AutonomyLevel` (1–4) and `ProactiveAutonomyLevel` (0–3) onto
one canonical 3-level scale:
  - Level 1 — REACTIVE: performs direct, permitted requests only.
  - Level 2 — ASSISTED (default): investigates, plans, recommends, requests approval.
  - Level 3 — AUTONOMOUS (bounded): executes pre-authorized low-risk operations;
    destructive, security, credential, external-comms, and production-deploy
    actions ALWAYS require explicit approval regardless of autonomy level.
"""

from __future__ import annotations

from enum import IntEnum, StrEnum

from pydantic import BaseModel, Field


class UnifiedAutonomyLevel(IntEnum):
    REACTIVE = 1
    ASSISTED = 2
    AUTONOMOUS = 3


def normalize_autonomy_level(raw: int | str | UnifiedAutonomyLevel | None) -> UnifiedAutonomyLevel:
    """Normalize legacy autonomy enum values (0–4, named strings) into Levels 1–3."""
    if isinstance(raw, UnifiedAutonomyLevel):
        return raw
    if raw is None:
        return UnifiedAutonomyLevel.ASSISTED
    s = str(raw).strip().lower()
    if s in {"1", "0", "reactive", "suggest", "level_0_off", "level_1_recommend"}:
        return UnifiedAutonomyLevel.REACTIVE
    if s in {"2", "assisted", "implement_with_approval", "level_2_approved_execution"}:
        return UnifiedAutonomyLevel.ASSISTED
    if s in {"3", "4", "autonomous", "full_pr", "maintenance", "level_3_bounded_auto"}:
        return UnifiedAutonomyLevel.AUTONOMOUS
    return UnifiedAutonomyLevel.ASSISTED


class ApprovalAction(StrEnum):
    # Read-only / non-mutating preparation (autonomous by default)
    SYSTEM_READ = "system.read"
    LOGS_INSPECT = "logs.inspect"
    CODE_ANALYZE = "code.analyze"
    CODE_PREPARE = "code.prepare"
    # Approval-gated operational actions
    EXECUTION_START = "execution.start"
    FILE_WRITE = "file.write"
    FILE_DELETE = "file.delete"
    SHELL_EXEC = "shell.exec"
    DEPENDENCY_INSTALL = "dependency.install"
    SERVICE_CONTROL = "service.control"
    CONFIG_MODIFY = "config.modify"
    DB_MIGRATION = "db.migration"
    GIT_COMMIT = "git.commit"
    GIT_MERGE = "git.merge"
    GLOBAL_MEMORY_WRITE = "memory.global_write"
    CHANGE_APPROVE = "changes.approve"
    WORKTREE_DISCARD = "worktree.discard"
    EXTERNAL_NETWORK = "network.external"
    # Permanently explicit-approval actions (NEVER auto-approved even at Level 3)
    DB_DESTRUCTIVE = "db.destructive"
    DEPLOY_PRODUCTION = "deploy.production"
    CREDENTIAL_ACCESS = "credential.access"
    SECURITY_CHANGE = "security.change"
    EXTERNAL_COMMS = "external.comms"
    FORCE_PUSH = "git.force_push"
    BRANCH_DELETE = "git.branch_delete"
    COMPUTER_CONTROL = "computer.control"
    VOICE_OUTBOUND = "voice.outbound"


PERMANENT_APPROVAL_ACTIONS: frozenset[str] = frozenset(
    {
        ApprovalAction.DB_DESTRUCTIVE.value,
        ApprovalAction.DEPLOY_PRODUCTION.value,
        ApprovalAction.CREDENTIAL_ACCESS.value,
        ApprovalAction.SECURITY_CHANGE.value,
        ApprovalAction.EXTERNAL_COMMS.value,
        ApprovalAction.FORCE_PUSH.value,
        ApprovalAction.BRANCH_DELETE.value,
        ApprovalAction.COMPUTER_CONTROL.value,
        ApprovalAction.VOICE_OUTBOUND.value,
        ApprovalAction.FILE_DELETE.value,
        ApprovalAction.GIT_MERGE.value,
    }
)


class ApprovalPolicy(BaseModel):
    action: ApprovalAction
    description: str
    always_required: bool = True
    autonomy_override_min: int | None = Field(
        default=None,
        description="Minimum UnifiedAutonomyLevel (1–3) allowed to auto-approve when always_required=False",
    )


APPROVAL_POLICIES: list[ApprovalPolicy] = [
    # Autonomous read-only & isolated preparation
    ApprovalPolicy(action=ApprovalAction.SYSTEM_READ, description="Read system health and telemetry", always_required=False, autonomy_override_min=1),
    ApprovalPolicy(action=ApprovalAction.LOGS_INSPECT, description="Inspect redacted service logs", always_required=False, autonomy_override_min=1),
    ApprovalPolicy(action=ApprovalAction.CODE_ANALYZE, description="Analyze repository code and git status", always_required=False, autonomy_override_min=1),
    ApprovalPolicy(action=ApprovalAction.CODE_PREPARE, description="Prepare draft code changes without applying", always_required=False, autonomy_override_min=2),
    # Reversible / scoped actions (approval required by default at Levels 1–2; eligible at Level 3 where noted)
    ApprovalPolicy(action=ApprovalAction.EXECUTION_START, description="Start orchestrated execution after plan", always_required=False, autonomy_override_min=3),
    ApprovalPolicy(action=ApprovalAction.FILE_WRITE, description="Modify repository files in a worktree", always_required=True),
    ApprovalPolicy(action=ApprovalAction.SHELL_EXEC, description="Run shell commands (unrestricted shell disabled)", always_required=True),
    ApprovalPolicy(action=ApprovalAction.DEPENDENCY_INSTALL, description="Install new package dependencies", always_required=True),
    ApprovalPolicy(action=ApprovalAction.SERVICE_CONTROL, description="Start, stop, or restart local services", always_required=True),
    ApprovalPolicy(action=ApprovalAction.CONFIG_MODIFY, description="Modify system or service configuration", always_required=True),
    ApprovalPolicy(action=ApprovalAction.DB_MIGRATION, description="Apply database migrations", always_required=True),
    ApprovalPolicy(action=ApprovalAction.GIT_COMMIT, description="Create git commits", always_required=True),
    ApprovalPolicy(action=ApprovalAction.GLOBAL_MEMORY_WRITE, description="Write user-global memory", always_required=True),
    ApprovalPolicy(action=ApprovalAction.CHANGE_APPROVE, description="Approve worktree changes for integration", always_required=True),
    ApprovalPolicy(action=ApprovalAction.WORKTREE_DISCARD, description="Discard uncommitted worktree changes", always_required=True),
    ApprovalPolicy(action=ApprovalAction.EXTERNAL_NETWORK, description="Untrusted external network calls", always_required=True),
    # Permanently explicit-approval actions
    ApprovalPolicy(action=ApprovalAction.FILE_DELETE, description="Delete files in a worktree", always_required=True),
    ApprovalPolicy(action=ApprovalAction.DB_DESTRUCTIVE, description="Destructive database operations", always_required=True),
    ApprovalPolicy(action=ApprovalAction.DEPLOY_PRODUCTION, description="Production deployments", always_required=True),
    ApprovalPolicy(action=ApprovalAction.CREDENTIAL_ACCESS, description="Read or mutate credentials", always_required=True),
    ApprovalPolicy(action=ApprovalAction.SECURITY_CHANGE, description="Change authentication or security settings", always_required=True),
    ApprovalPolicy(action=ApprovalAction.EXTERNAL_COMMS, description="Send external communications (email, messages)", always_required=True),
    ApprovalPolicy(action=ApprovalAction.FORCE_PUSH, description="Git force push", always_required=True),
    ApprovalPolicy(action=ApprovalAction.BRANCH_DELETE, description="Delete branches/repos", always_required=True),
    ApprovalPolicy(action=ApprovalAction.GIT_MERGE, description="Merge branches into primary repo", always_required=True),
    ApprovalPolicy(action=ApprovalAction.COMPUTER_CONTROL, description="Browser/desktop control", always_required=True),
    ApprovalPolicy(action=ApprovalAction.VOICE_OUTBOUND, description="Speak/outbound voice actions", always_required=True),
]

_POLICIES_BY_ACTION: dict[str, ApprovalPolicy] = {p.action.value: p for p in APPROVAL_POLICIES}


def list_approval_policies() -> list[ApprovalPolicy]:
    return list(APPROVAL_POLICIES)


def requires_approval(
    action: ApprovalAction | str,
    *,
    autonomy_level: int | str | UnifiedAutonomyLevel | None = None,
) -> bool:
    """Return True if the action requires explicit approval at the given autonomy level."""
    value = action.value if isinstance(action, ApprovalAction) else str(action)
    if value in PERMANENT_APPROVAL_ACTIONS:
        return True
    policy = _POLICIES_BY_ACTION.get(value)
    if policy is None:
        return True  # fail-closed on unknown actions
    if policy.always_required:
        return True
    if policy.autonomy_override_min is None:
        return True
    level = normalize_autonomy_level(autonomy_level)
    return int(level) < int(policy.autonomy_override_min)
