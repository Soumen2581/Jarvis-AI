"""Approval policy registry for sensitive operations."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class ApprovalAction(StrEnum):
    EXECUTION_START = "execution.start"
    FILE_WRITE = "file.write"
    SHELL_EXEC = "shell.exec"
    DB_DESTRUCTIVE = "db.destructive"
    DEPLOY_PRODUCTION = "deploy.production"
    CREDENTIAL_ACCESS = "credential.access"
    EXTERNAL_NETWORK = "network.external"
    FORCE_PUSH = "git.force_push"
    BRANCH_DELETE = "git.branch_delete"
    GLOBAL_MEMORY_WRITE = "memory.global_write"
    COMPUTER_CONTROL = "computer.control"
    VOICE_OUTBOUND = "voice.outbound"


class ApprovalPolicy(BaseModel):
    action: ApprovalAction
    description: str
    always_required: bool = True
    autonomy_override_min: str | None = Field(
        default=None,
        description="If set, autonomy level >= this may auto-approve non-destructive cases later",
    )


APPROVAL_POLICIES: list[ApprovalPolicy] = [
    ApprovalPolicy(action=ApprovalAction.EXECUTION_START, description="Start orchestrated execution after plan"),
    ApprovalPolicy(action=ApprovalAction.FILE_WRITE, description="Modify repository files"),
    ApprovalPolicy(action=ApprovalAction.SHELL_EXEC, description="Run shell commands"),
    ApprovalPolicy(action=ApprovalAction.DB_DESTRUCTIVE, description="Destructive database operations"),
    ApprovalPolicy(action=ApprovalAction.DEPLOY_PRODUCTION, description="Production deployments"),
    ApprovalPolicy(action=ApprovalAction.CREDENTIAL_ACCESS, description="Read or mutate credentials"),
    ApprovalPolicy(action=ApprovalAction.EXTERNAL_NETWORK, description="Untrusted external network calls"),
    ApprovalPolicy(action=ApprovalAction.FORCE_PUSH, description="Git force push"),
    ApprovalPolicy(action=ApprovalAction.BRANCH_DELETE, description="Delete branches/repos"),
    ApprovalPolicy(action=ApprovalAction.GLOBAL_MEMORY_WRITE, description="Write user-global memory"),
    ApprovalPolicy(action=ApprovalAction.COMPUTER_CONTROL, description="Browser/desktop control"),
    ApprovalPolicy(action=ApprovalAction.VOICE_OUTBOUND, description="Speak/outbound voice actions"),
]


def list_approval_policies() -> list[ApprovalPolicy]:
    return list(APPROVAL_POLICIES)


def requires_approval(action: ApprovalAction | str) -> bool:
    value = action.value if isinstance(action, ApprovalAction) else str(action)
    for policy in APPROVAL_POLICIES:
        if policy.action.value == value:
            return policy.always_required
    return True
