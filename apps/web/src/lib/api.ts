const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Project = {
  id: string;
  name: string;
  description: string | null;
  git_url: string | null;
  local_path: string | null;
  default_branch: string;
  autonomy_level: string;
  status: string;
  created_at: string;
  updated_at: string;
};

export type Task = {
  id: string;
  project_id: string;
  title: string;
  description: string | null;
  status: string;
  priority: string;
  assigned_agent: string | null;
  parent_task_id: string | null;
  extra_data: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type AgentDefinition = {
  id: string;
  name: string;
  role: string;
  responsibilities: string[];
  tools: string[];
  permissions: string[];
  input_schema: string;
  output_schema: string;
  preferred_model_tier: string;
  can_modify_files: boolean;
  failure_handling: string;
};

export type MemoryEntry = {
  id: string;
  project_id: string;
  category: string;
  title: string;
  content: string;
  extra_data: Record<string, unknown>;
  created_at: string;
};

export type OverviewStats = {
  projects_total: number;
  projects_active: number;
  tasks_total: number;
  tasks_by_status: Record<string, number>;
  agents_defined: number;
  memory_entries: number;
  usage_tokens_total: number;
  usage_cost_usd: string;
  ai_providers: Record<string, boolean>;
  redis_ok: boolean;
  database_ok: boolean;
};

export type AIStatus = {
  any_configured: boolean;
  providers: Array<{
    provider: string;
    configured: boolean;
    default_model: string | null;
    message: string;
  }>;
  daily_budget_usd: number;
  request_timeout_seconds: number;
  note: string;
};

export type ExecutionSession = {
  id: string;
  project_id: string;
  request_text: string;
  mode: string;
  status: string;
  plan_json: Record<string, unknown> | null;
  context_snapshot: Record<string, unknown>;
  error: string | null;
  autonomy_level: string;
  approved_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ExecutionTaskNode = {
  id: string;
  node_key: string | null;
  title: string;
  description: string | null;
  status: string;
  priority: string;
  assigned_agent: string | null;
  retry_count: number;
  max_retries: number;
  last_error: string | null;
  extra_data: Record<string, unknown>;
  started_at: string | null;
  completed_at: string | null;
};

export type ExecutionDetail = ExecutionSession & {
  tasks: ExecutionTaskNode[];
  dependencies: Array<{ id: string; task_id: string; depends_on_task_id: string }>;
  agent_runs: Array<{
    id: string;
    task_id: string;
    agent_type: string;
    status: string;
    model: string | null;
    tokens_in: number;
    tokens_out: number;
    attempt: number;
    error: string | null;
    output_payload: Record<string, unknown> | null;
    started_at: string | null;
    completed_at: string | null;
  }>;
  recent_events: Array<{
    id: string;
    sequence: number;
    event_type: string;
    message: string;
    task_id: string | null;
    agent_run_id: string | null;
    payload: Record<string, unknown>;
    created_at: string;
  }>;
  worktree?: {
    id: string;
    path: string;
    branch_name: string;
    base_commit: string | null;
    status: string;
    locked: boolean;
    has_uncommitted_changes: boolean;
    source_repo_path: string;
  } | null;
  changeset?: {
    files_added: number;
    files_modified: number;
    files_deleted: number;
    changed_files: Array<{ path: string; action: string }>;
    diff_text: string;
    changesets?: Array<Record<string, unknown>>;
  } | null;
  reviews?: Array<{
    id: string;
    reviewer_agent: string;
    author_agents: string[];
    status: string;
    verdict: string | null;
    findings: string[];
    security_concerns: string[];
    quality_notes: string[];
    summary: string | null;
    self_review_blocked: boolean;
  }>;
  command_audits?: Array<{
    id: string;
    argv: string[];
    cwd: string;
    status: string;
    exit_code: number | null;
    stdout: string;
    stderr: string;
    denial_reason: string | null;
  }>;
};

export type AgentEvent = {
  id: string;
  sequence: number;
  event_type: string;
  message: string;
  task_id: string | null;
  agent_run_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body}`);
  }

  return response.json() as Promise<T>;
}

export const api = {
  overview: () => request<OverviewStats>("/api/v1/overview"),
  healthReady: () =>
    request<{
      status: string;
      database: { ok: boolean; error: string | null };
      redis: { ok: boolean };
    }>("/health/ready"),
  projects: {
    list: () => request<Project[]>("/api/v1/projects"),
    create: (payload: {
      name: string;
      description?: string;
      git_url?: string;
      local_path?: string;
      autonomy_level?: string;
    }) =>
      request<Project>("/api/v1/projects", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
  tasks: {
    list: (projectId?: string) =>
      request<Task[]>(
        projectId ? `/api/v1/tasks?project_id=${projectId}` : "/api/v1/tasks",
      ),
    create: (payload: {
      project_id: string;
      title: string;
      description?: string;
      priority?: string;
      assigned_agent?: string;
    }) =>
      request<Task>("/api/v1/tasks", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    update: (id: string, payload: { status?: string; assigned_agent?: string }) =>
      request<Task>(`/api/v1/tasks/${id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
  },
  agents: {
    list: () => request<AgentDefinition[]>("/api/v1/agents"),
  },
  memory: {
    list: (projectId?: string) =>
      request<MemoryEntry[]>(
        projectId ? `/api/v1/memory?project_id=${projectId}` : "/api/v1/memory",
      ),
    create: (payload: {
      project_id: string;
      category: string;
      title: string;
      content: string;
    }) =>
      request<MemoryEntry>("/api/v1/memory", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
  aiStatus: () => request<AIStatus>("/api/v1/ai/status"),
  executions: {
    list: (projectId?: string) =>
      request<ExecutionSession[]>(
        projectId
          ? `/api/v1/executions?project_id=${projectId}`
          : "/api/v1/executions",
      ),
    get: (id: string) => request<ExecutionDetail>(`/api/v1/executions/${id}`),
    create: (payload: {
      project_id: string;
      request_text: string;
      mode?: string;
    }) =>
      request<ExecutionSession>("/api/v1/executions", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    approve: (id: string) =>
      request<ExecutionDetail>(`/api/v1/executions/${id}/approve`, {
        method: "POST",
      }),
    reject: (id: string) =>
      request<ExecutionSession>(`/api/v1/executions/${id}/reject`, {
        method: "POST",
      }),
    cancel: (id: string) =>
      request<ExecutionSession>(`/api/v1/executions/${id}/cancel`, {
        method: "POST",
      }),
    review: (id: string) =>
      request<ExecutionDetail>(`/api/v1/executions/${id}/review`, {
        method: "POST",
      }),
    approveChanges: (id: string) =>
      request<ExecutionDetail>(`/api/v1/executions/${id}/approve-changes`, {
        method: "POST",
      }),
    rejectChanges: (id: string) =>
      request<ExecutionDetail>(`/api/v1/executions/${id}/reject-changes`, {
        method: "POST",
      }),
    rollback: (id: string, cleanup = false) =>
      request<ExecutionDetail>(
        `/api/v1/executions/${id}/rollback?cleanup=${cleanup}&allow_discard_uncommitted=${cleanup}`,
        { method: "POST" },
      ),
    events: (id: string, after = 0) =>
      request<AgentEvent[]>(`/api/v1/executions/${id}/events?after=${after}`),
    streamUrl: (id: string, after = 0) =>
      `${API_URL}/api/v1/executions/${id}/stream?after=${after}`,
  },
  sandbox: {
    status: () => request<Record<string, unknown>>("/api/v1/sandbox/status"),
    worktrees: () => request<Array<Record<string, unknown>>>("/api/v1/sandbox/worktrees"),
  },
};

export { API_URL };
