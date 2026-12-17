"""Extensible tool registry with explicit permissions.

Phase 2/3: catalog + permission metadata only.
Actual executors must set executed=True only after a real adapter runs.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class ToolRisk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ToolDefinition(BaseModel):
    id: str
    name: str
    description: str
    category: str
    permissions_required: list[str] = Field(default_factory=list)
    risk: ToolRisk = ToolRisk.LOW
    requires_approval: bool = False
    supports_dry_run: bool = True
    enabled: bool = True
    # Future adapter module path, e.g. app.tools.adapters.repo_search
    adapter: str | None = None


TOOL_CATALOG: list[ToolDefinition] = [
    ToolDefinition(
        id="memory_read",
        name="Memory Read",
        description="Read project or approved global memory entries",
        category="memory",
        permissions_required=["read_memory"],
        risk=ToolRisk.LOW,
        adapter="app.tools.adapters.memory_ops:memory_read",
    ),
    ToolDefinition(
        id="memory_write",
        name="Memory Write",
        description="Persist memory candidates (project or user-approved global)",
        category="memory",
        permissions_required=["write_memory"],
        risk=ToolRisk.MEDIUM,
        requires_approval=True,
        adapter="app.tools.adapters.memory_ops:memory_write",
    ),
    ToolDefinition(
        id="repo_search",
        name="Repository Search",
        description="Search indexed repository content (project-scoped; untrusted data)",
        category="developer",
        permissions_required=["read_repo"],
        risk=ToolRisk.LOW,
        adapter="app.tools.adapters.repo:search_repository",
    ),
    ToolDefinition(
        id="repo_index",
        name="Repository Index",
        description="Build or refresh project intelligence index (project-scoped only)",
        category="developer",
        permissions_required=["read_repo"],
        risk=ToolRisk.LOW,
        adapter="app.tools.adapters.repo:index_repository",
    ),
    ToolDefinition(
        id="fs_read",
        name="Filesystem Read",
        description="Read files inside an approved worktree",
        category="developer",
        permissions_required=["read_repo"],
        risk=ToolRisk.LOW,
        adapter="app.tools.adapters.fs:fs_read",
    ),
    ToolDefinition(
        id="fs_write",
        name="Filesystem Write",
        description="Write files inside an approved worktree with leases + approval",
        category="developer",
        permissions_required=["write_repo"],
        risk=ToolRisk.HIGH,
        requires_approval=True,
        adapter="app.tools.adapters.fs:fs_write",
    ),
    ToolDefinition(
        id="fs_delete",
        name="Filesystem Delete",
        description="Delete a file inside an approved worktree (explicit approval required)",
        category="developer",
        permissions_required=["write_repo"],
        risk=ToolRisk.CRITICAL,
        requires_approval=True,
        adapter="app.tools.adapters.fs:fs_delete",
    ),
    ToolDefinition(
        id="shell",
        name="Shell Command",
        description="Unrestricted shell — permanently disabled; use allow-listed sandbox commands",
        category="developer",
        permissions_required=["run_shell"],
        risk=ToolRisk.CRITICAL,
        requires_approval=True,
        enabled=False,
        adapter=None,
    ),
    ToolDefinition(
        id="pytest",
        name="Pytest Runner",
        description="Execute pytest inside an approved worktree via sandbox allow-list",
        category="quality",
        permissions_required=["run_tests"],
        risk=ToolRisk.MEDIUM,
        requires_approval=False,
        enabled=True,
        adapter="app.tools.adapters.git_ops:run_pytest",
    ),
    ToolDefinition(
        id="playwright",
        name="Playwright",
        description="Full browser automation — disabled; use controlled browser integration",
        category="quality",
        permissions_required=["run_tests", "browser_controlled"],
        risk=ToolRisk.HIGH,
        requires_approval=True,
        enabled=False,
    ),
    ToolDefinition(
        id="git_diff",
        name="Git Diff",
        description="Inspect worktree diffs via sandboxed git",
        category="developer",
        permissions_required=["read_repo"],
        risk=ToolRisk.LOW,
        adapter="app.tools.adapters.git_ops:git_diff",
    ),
    ToolDefinition(
        id="github",
        name="GitHub",
        description="GitHub integration (writes still require capability approval)",
        category="integrations",
        permissions_required=["github_read"],
        risk=ToolRisk.MEDIUM,
        requires_approval=False,
        enabled=True,
        adapter="app.tools.adapters.integrations:github_invoke",
    ),
    ToolDefinition(
        id="github_pr",
        name="GitHub Pull Request",
        description="Create pull requests (never merge/push). Requires approval.",
        category="integrations",
        permissions_required=["github_write"],
        risk=ToolRisk.HIGH,
        requires_approval=True,
        enabled=True,
        adapter="app.tools.adapters.integrations:github_pr_invoke",
    ),
    ToolDefinition(
        id="browser",
        name="Controlled Browser",
        description="Fetch/extract website content as untrusted data",
        category="integrations",
        permissions_required=["browser_read", "network_egress"],
        risk=ToolRisk.MEDIUM,
        requires_approval=False,
        enabled=True,
        adapter="app.tools.adapters.integrations:browser_invoke",
    ),
    ToolDefinition(
        id="web_search",
        name="Web Search",
        description="Search external documentation (via controlled browser fetch)",
        category="research",
        permissions_required=["network_egress", "browser_read"],
        risk=ToolRisk.MEDIUM,
        requires_approval=False,
        enabled=True,
        adapter="app.tools.adapters.integrations:browser_invoke",
    ),
    ToolDefinition(
        id="dependency_graph",
        name="Dependency Graph",
        description="Analyze package and module dependencies",
        category="developer",
        permissions_required=["read_repo"],
        risk=ToolRisk.LOW,
    ),
    ToolDefinition(
        id="dependency_audit",
        name="Dependency Audit",
        description="Scan dependency risk signals",
        category="security",
        permissions_required=["read_repo"],
        risk=ToolRisk.LOW,
    ),
    ToolDefinition(
        id="docker",
        name="Docker",
        description="Inspect/run non-production containers with approval",
        category="devops",
        permissions_required=["docker"],
        risk=ToolRisk.HIGH,
        requires_approval=True,
        enabled=False,
    ),
    ToolDefinition(
        id="sql_explain",
        name="SQL Explain",
        description="Explain queries without destructive execution",
        category="database",
        permissions_required=["read_db"],
        risk=ToolRisk.MEDIUM,
        enabled=False,
    ),
    ToolDefinition(
        id="logs",
        name="Log Reader",
        description="Read application/runtime logs",
        category="ops",
        permissions_required=["read_logs"],
        risk=ToolRisk.LOW,
    ),
    ToolDefinition(
        id="task_create",
        name="Task Create",
        description="Create orchestration tasks within an approved session",
        category="orchestration",
        permissions_required=["create_tasks"],
        risk=ToolRisk.MEDIUM,
    ),
]


def list_tools(*, include_disabled: bool = True) -> list[ToolDefinition]:
    if include_disabled:
        return list(TOOL_CATALOG)
    return [t for t in TOOL_CATALOG if t.enabled]


def get_tool(tool_id: str) -> ToolDefinition | None:
    for tool in TOOL_CATALOG:
        if tool.id == tool_id:
            return tool
    return None
