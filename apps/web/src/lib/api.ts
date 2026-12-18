const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8100";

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
  project_id: string | null;
  created_by_id?: string | null;
  scope: string;
  category: string;
  status: string;
  title: string;
  content: string;
  source: string;
  source_ref?: string | null;
  confidence: number;
  verification_status: string;
  expires_at?: string | null;
  review_at?: string | null;
  superseded_by_id?: string | null;
  embedding_ref?: string | null;
  extra_data: Record<string, unknown>;
  created_at: string;
  updated_at?: string | null;
};

export type MemorySearchResponse = {
  query: string;
  hits: Array<{
    memory: MemoryEntry;
    score: number;
    provenance: Record<string, unknown>;
  }>;
  retrieval_mode: string;
  wrapped_context: string;
};

export type AssistantContextSource = {
  kind: string;
  ref: string;
  title: string;
  score?: number | null;
  scope?: string | null;
  content_preview?: string | null;
  provenance?: Record<string, unknown>;
};

export type MemoryConflict = {
  left: MemoryEntry;
  right: MemoryEntry;
  reason: string;
};

export type MemoryDuplicateGroup = {
  fingerprint: string;
  entries: MemoryEntry[];
};

export type IntegrationCapability = {
  id: string;
  name: string;
  description: string;
  read_only: boolean;
  permission_scopes: string[];
  risk: string;
  requires_approval: boolean;
  idempotent: boolean;
  cancellable: boolean;
  enabled: boolean;
};

export type IntegrationStatus = {
  integration_id: string;
  kind: string;
  display_name: string;
  enabled: boolean;
  connected: boolean;
  auth_configured: boolean;
  message: string;
  capabilities: IntegrationCapability[];
  permission_scopes: string[];
  recent_errors: string[];
};

export type IntegrationAudit = {
  id: string;
  integration_id: string;
  capability_id: string;
  project_id: string | null;
  status: string;
  message: string;
  error: string | null;
  arguments_redacted: Record<string, unknown>;
  output_redacted: Record<string, unknown>;
  created_at: string;
  finished_at: string | null;
};

export type IntegrationCredentialMeta = {
  id: string;
  integration_id: string;
  key_name: string;
  token_prefix: string;
  scopes: string;
  user_id: string | null;
  project_id: string | null;
  created_at: string | null;
  rotated_at: string | null;
};

export type ConversationMessage = {
  id: string;
  sequence: number;
  role: string;
  content: string;
  status: string;
  requires_approval: boolean;
  pending_action: Record<string, unknown>;
  intent_route: Record<string, unknown>;
  memory_titles: unknown[];
  voice_turn_id: string | null;
  execution_session_id: string | null;
  recommendation_id: string | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  context_sources?: AssistantContextSource[];
  memory_retrieval_mode?: string | null;
  keyword_fallback?: boolean;
  runtime?: string | null;
  model?: string | null;
  session_key?: string | null;
  extra_data?: Record<string, unknown>;
};

export type Conversation = {
  id: string;
  project_id: string | null;
  title: string;
  status: string;
  channel: string;
  voice_session_id: string | null;
  created_at: string;
  updated_at: string;
  messages: ConversationMessage[];
};

export type AssistantMessageResponse = {
  conversation_id: string;
  message_id: string;
  user_message_id: string | null;
  sequence: number;
  role: string;
  content: string;
  status: string;
  requires_approval: boolean;
  pending_action: Record<string, unknown>;
  intent_route: Record<string, unknown>;
  memory_titles: unknown[];
  context_sources?: AssistantContextSource[];
  memory_retrieval_mode?: string | null;
  keyword_fallback?: boolean;
  execution_session_id: string | null;
  recommendation_id: string | null;
  voice_turn_id: string | null;
  error: string | null;
  idempotent: boolean;
  created_at: string | null;
  finished_at: string | null;
};

export type AssistantInbox = {
  pending_messages: Array<Record<string, unknown>>;
  awaiting_executions: Array<{
    type: string;
    execution_session_id: string;
    project_id: string;
    request_text: string;
    status: string;
    created_at: string | null;
  }>;
  recommendations: Array<Record<string, unknown>>;
  notifications: Array<Record<string, unknown>>;
};

export type VoiceStatus = {
  voice_enabled: boolean;
  active_runtime?: string;
  hermes_enabled?: boolean;
  stt_provider: string;
  stt_configured: boolean;
  tts_provider: string;
  tts_configured: boolean;
  tts_voices?: string[];
  max_audio_bytes: number;
  request_timeout_seconds: number;
  audio_retention: string;
  always_on_listening: boolean;
  voice_identity_auth: boolean;
  note: string;
};

export type VoiceTurn = {
  id: string;
  role: string;
  text: string;
  stt_confidence: number | null;
  requires_approval: boolean;
  pending_action: Record<string, unknown>;
  intent_route: Record<string, unknown>;
  execution_session_id: string | null;
  tts_unavailable_reason: string | null;
  created_at: string;
};

export type VoiceSession = {
  id: string;
  project_id: string | null;
  status: string;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
  turns: VoiceTurn[];
};

export type ProactiveStatus = {
  enabled: boolean;
  default_autonomy_level: string;
  level4_implemented: boolean;
  workflows: number;
  open_recommendations: number;
  forbidden_auto_actions: string[];
  level3_default_allowlist: string[];
  note: string;
};

export type ProactiveSchedule = {
  id: string;
  name: string;
  kind: string;
  workflow_type: string;
  interval_seconds: number | null;
  cron_expr: string | null;
  timezone: string;
  project_id: string | null;
  enabled: boolean;
  paused: boolean;
  requires_approval: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
};

export type ProactiveEvent = {
  id: string;
  source: string;
  event_type: string;
  title: string;
  severity: string;
  processed: boolean;
  untrusted: boolean;
  project_id: string | null;
  created_at: string;
};

export type ProactiveRecommendation = {
  id: string;
  title: string;
  summary: string;
  priority: string;
  impact: string;
  status: string;
  fingerprint: string;
  provenance: Record<string, unknown>;
  proposed_action: string | null;
  requires_approval: boolean;
  autonomy_min_level: string;
  project_id: string | null;
  execution_session_id: string | null;
  created_at: string;
};

export type AppNotification = {
  id: string;
  category: string;
  priority: string;
  title: string;
  body: string;
  read: boolean;
  project_id: string | null;
  execution_session_id: string | null;
  recommendation_id: string | null;
  channels: Record<string, boolean>;
  created_at: string;
};

export type VoiceReply = {
  text: string;
  intent_domain: string | null;
  intent_action: string | null;
  requires_approval: boolean;
  pending_action: {
    kind: string;
    summary: string;
    requires_confirmation: boolean;
    execution_session_id?: string | null;
    intent_action?: string | null;
    payload?: Record<string, unknown>;
  } | null;
  speech: {
    format: string;
    sample_rate_hz: number;
    audio_base64: string | null;
    unavailable_reason: string | null;
    provider: string;
    voice: string | null;
  } | null;
  memory_titles: string[];
  turn_id: string | null;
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

export type AIUsageSummary = {
  total_cost_usd: number;
  total_tokens: number;
  denied_or_failed_events: number;
  by_model: Array<{
    provider: string;
    model: string;
    cost_usd: number;
    tokens: number;
    calls: number;
  }>;
  daily_spend_usd: number;
  monthly_spend_usd: number;
  daily_budget_usd: number;
  monthly_budget_usd: number;
  daily_remaining_usd: number;
  monthly_remaining_usd: number;
  warn_ratio: number;
  max_request_usd: number;
  outstanding_reservations_usd: number;
  pricing_note: string;
  limits: Array<{
    id: string;
    scope_type: string;
    scope_id: string | null;
    period: string;
    limit_usd: number;
    warn_ratio: number;
    max_request_usd: number | null;
    enabled: boolean;
  }>;
};

export type AIRoutingInfo = {
  any_configured: boolean;
  budget_enforcement: boolean;
  last_decision: {
    provider: string;
    model: string;
    tier: string;
    task_class: string;
    rationale: string;
    pricing_unknown: boolean;
  } | null;
  models: Array<{
    provider: string;
    model: string;
    capabilities: string[];
    performance_tier: string;
    pricing_unknown: boolean;
    pricing_source: string;
    notes: string;
    suitable_tasks: string[];
  }>;
  pricing_note: string;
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
    credentials: "include",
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

  if (response.status === 204) {
    return undefined as T;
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
    list: (params?: {
      projectId?: string;
      scope?: string;
      status?: string;
      category?: string;
      includeGlobal?: boolean;
    }) => {
      const q = new URLSearchParams();
      if (params?.projectId) q.set("project_id", params.projectId);
      if (params?.scope) q.set("scope", params.scope);
      if (params?.status) q.set("status", params.status);
      if (params?.category) q.set("category", params.category);
      if (params?.includeGlobal) q.set("include_global", "true");
      const qs = q.toString();
      return request<MemoryEntry[]>(`/api/v1/memory${qs ? `?${qs}` : ""}`);
    },
    create: (payload: Record<string, unknown>) =>
      request<MemoryEntry>("/api/v1/memory", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    search: (payload: {
      query: string;
      project_id?: string;
      include_global?: boolean;
      limit?: number;
    }) =>
      request<MemorySearchResponse>("/api/v1/memory/search", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    approve: (id: string) =>
      request<MemoryEntry>(`/api/v1/memory/${id}/approve`, { method: "POST" }),
    reject: (id: string) =>
      request<MemoryEntry>(`/api/v1/memory/${id}/reject`, { method: "POST" }),
    archive: (id: string) =>
      request<MemoryEntry>(`/api/v1/memory/${id}/archive`, { method: "POST" }),
    restore: (id: string) =>
      request<MemoryEntry>(`/api/v1/memory/${id}/restore`, { method: "POST" }),
    remove: (id: string) =>
      request<void>(`/api/v1/memory/${id}`, { method: "DELETE" }),
    duplicates: (projectId?: string) => {
      const q = projectId ? `?project_id=${projectId}` : "";
      return request<MemoryDuplicateGroup[]>(`/api/v1/memory/duplicates${q}`);
    },
    conflicts: (projectId?: string) => {
      const q = projectId ? `?project_id=${projectId}` : "";
      return request<MemoryConflict[]>(`/api/v1/memory/conflicts${q}`);
    },
    exportAll: (projectId?: string, includeGlobal = true) => {
      const params = new URLSearchParams();
      if (projectId) params.set("project_id", projectId);
      params.set("include_global", String(includeGlobal));
      return request<{ exported_at: string; count: number; entries: Array<Record<string, unknown>> }>(
        `/api/v1/memory/export?${params.toString()}`,
      );
    },
    prune: (deleteArchived = false, olderThanDays?: number) => {
      const params = new URLSearchParams({ delete_archived: String(deleteArchived) });
      if (olderThanDays) params.set("older_than_days", String(olderThanDays));
      return request<{ archived: number; deleted: number }>(
        `/api/v1/memory/prune?${params.toString()}`,
        { method: "POST" },
      );
    },
  },
  aiStatus: () => request<AIStatus>("/api/v1/ai/status"),
  aiRouting: () => request<AIRoutingInfo>("/api/v1/ai/routing"),
  aiUsage: (projectId?: string) => {
    const q = projectId ? `?project_id=${projectId}` : "";
    return request<AIUsageSummary>(`/api/v1/ai/usage${q}`);
  },
  aiBudgets: () => request<AIUsageSummary>("/api/v1/ai/budgets"),
  updateAiBudget: (payload: {
    scope_type: string;
    scope_id?: string | null;
    period: string;
    limit_usd: number;
    warn_ratio?: number;
    max_request_usd?: number;
    enabled?: boolean;
  }) =>
    request<Record<string, unknown>>("/api/v1/ai/budgets", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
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
  proactive: {
    status: () => request<ProactiveStatus>("/api/v1/proactive/status"),
    tick: () =>
      request<Record<string, unknown>>("/api/v1/proactive/tick", { method: "POST" }),
    getSettings: (projectId?: string) =>
      request<Record<string, unknown>>(
        projectId
          ? `/api/v1/proactive/settings?project_id=${projectId}`
          : "/api/v1/proactive/settings",
      ),
    updateSettings: (payload: {
      autonomy_level: string;
      monitoring_enabled?: boolean;
      allowed_action_categories?: string[];
      project_id?: string;
    }) =>
      request<Record<string, unknown>>("/api/v1/proactive/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      }),
    listSchedules: (projectId?: string) =>
      request<ProactiveSchedule[]>(
        projectId
          ? `/api/v1/proactive/schedules?project_id=${projectId}`
          : "/api/v1/proactive/schedules",
      ),
    createSchedule: (payload: Record<string, unknown>) =>
      request<ProactiveSchedule>("/api/v1/proactive/schedules", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    pauseSchedule: (id: string) =>
      request<ProactiveSchedule>(`/api/v1/proactive/schedules/${id}/pause`, {
        method: "POST",
      }),
    resumeSchedule: (id: string) =>
      request<ProactiveSchedule>(`/api/v1/proactive/schedules/${id}/resume`, {
        method: "POST",
      }),
    cancelSchedule: (id: string) =>
      request<ProactiveSchedule>(`/api/v1/proactive/schedules/${id}/cancel`, {
        method: "POST",
      }),
    listEvents: (projectId?: string) =>
      request<ProactiveEvent[]>(
        projectId
          ? `/api/v1/proactive/events?project_id=${projectId}`
          : "/api/v1/proactive/events",
      ),
    listRecommendations: (projectId?: string) =>
      request<ProactiveRecommendation[]>(
        projectId
          ? `/api/v1/proactive/recommendations?project_id=${projectId}`
          : "/api/v1/proactive/recommendations",
      ),
    dismissRecommendation: (id: string) =>
      request<ProactiveRecommendation>(`/api/v1/proactive/recommendations/${id}/dismiss`, {
        method: "POST",
      }),
    listNotifications: (unreadOnly = false) =>
      request<AppNotification[]>(
        `/api/v1/proactive/notifications?unread_only=${unreadOnly}`,
      ),
    readNotification: (id: string) =>
      request<{ ok: boolean }>(`/api/v1/proactive/notifications/${id}/read`, {
        method: "POST",
      }),
    dismissNotification: (id: string) =>
      request<{ ok: boolean }>(`/api/v1/proactive/notifications/${id}/dismiss`, {
        method: "POST",
      }),
  },
  assistant: {
    listConversations: (projectId?: string) =>
      request<Conversation[]>(
        projectId
          ? `/api/v1/assistant/conversations?project_id=${projectId}`
          : "/api/v1/assistant/conversations",
      ),
    createConversation: (payload?: {
      project_id?: string;
      title?: string;
      channel?: string;
    }) =>
      request<Conversation>("/api/v1/assistant/conversations", {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }),
    getConversation: (id: string) =>
      request<Conversation>(`/api/v1/assistant/conversations/${id}`),
    archiveConversation: (id: string) =>
      request<Conversation>(`/api/v1/assistant/conversations/${id}/archive`, {
        method: "POST",
      }),
    postMessage: (
      id: string,
      payload: {
        text: string;
        client_request_id?: string;
        confirm_execution?: boolean;
        stream?: boolean;
      },
    ) =>
      request<AssistantMessageResponse>(
        `/api/v1/assistant/conversations/${id}/messages`,
        {
          method: "POST",
          body: JSON.stringify({ ...payload, stream: false }),
        },
      ),
    streamMessageUrl: (id: string) =>
      `${API_URL}/api/v1/assistant/conversations/${id}/messages`,
    inbox: (projectId?: string) =>
      request<AssistantInbox>(
        projectId
          ? `/api/v1/assistant/inbox?project_id=${projectId}`
          : "/api/v1/assistant/inbox",
      ),
  },
  voice: {
    status: () => request<VoiceStatus>("/api/v1/voice/status"),
    createSession: (payload?: {
      project_id?: string;
      settings?: {
        tts_voice?: string;
        tts_speed?: number;
        auto_speak?: boolean;
        language?: string | null;
      };
    }) =>
      request<VoiceSession>("/api/v1/voice/sessions", {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }),
    listSessions: (projectId?: string) =>
      request<VoiceSession[]>(
        projectId
          ? `/api/v1/voice/sessions?project_id=${projectId}`
          : "/api/v1/voice/sessions",
      ),
    getSession: (id: string) =>
      request<VoiceSession>(`/api/v1/voice/sessions/${id}`),
    updateSettings: (
      id: string,
      settings: {
        tts_voice?: string;
        tts_speed?: number;
        auto_speak?: boolean;
        language?: string | null;
      },
    ) =>
      request<VoiceSession>(`/api/v1/voice/sessions/${id}/settings`, {
        method: "PATCH",
        body: JSON.stringify({ settings }),
      }),
    transcribe: async (id: string, blob: Blob) => {
      const form = new FormData();
      form.append("audio", blob, "utterance.webm");
      const res = await fetch(`${API_URL}/api/v1/voice/sessions/${id}/transcribe`, {
        method: "POST",
        body: form,
      });
      if (!res.ok) {
        const detail = await res.text();
        throw new Error(detail || `Transcription failed (${res.status})`);
      }
      return res.json() as Promise<{
        text: string;
        confidence: number;
        language: string | null;
        provider: string;
        preview: boolean;
      }>;
    },
    submitTurn: (
      id: string,
      payload: {
        text: string;
        client_request_id?: string;
        confirm_execution?: boolean;
        speak?: boolean;
      },
    ) =>
      request<VoiceReply>(`/api/v1/voice/sessions/${id}/turns`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    speak: (id: string, text: string) =>
      request<VoiceReply["speech"]>(`/api/v1/voice/sessions/${id}/speak`, {
        method: "POST",
        body: JSON.stringify({ text }),
      }),
    interrupt: (id: string) =>
      request<VoiceSession>(`/api/v1/voice/sessions/${id}/interrupt`, {
        method: "POST",
      }),
    cancel: (id: string) =>
      request<VoiceSession>(`/api/v1/voice/sessions/${id}/cancel`, {
        method: "POST",
      }),
    transcribeDirect: async (blob: Blob, language?: string, opts?: { quiet?: boolean }) => {
      const form = new FormData();
      const ext = blob.type.includes("mp4") ? "m4a" : blob.type.includes("wav") ? "wav" : "webm";
      form.append("audio", blob, `utterance.${ext}`);
      const params = new URLSearchParams();
      if (language) params.set("language", language);
      if (opts?.quiet) params.set("quiet", "true");
      const qs = params.toString() ? `?${params.toString()}` : "";
      const res = await fetch(`${API_URL}/api/v1/voice/transcribe${qs}`, {
        method: "POST",
        credentials: "include",
        body: form,
      });
      if (!res.ok) {
        const detail = await res.text();
        throw new Error(detail || `Transcription failed (${res.status})`);
      }
      return res.json() as Promise<{
        text: string;
        confidence: number;
        language: string | null;
        provider: string;
        preview: boolean;
      }>;
    },
    speakDirect: (payload: { text: string; voice?: string; speed?: number }) =>
      request<VoiceReply["speech"]>("/api/v1/voice/speak", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    sendState: (payload: {
      event:
        | "voice.listening"
        | "voice.transcription_started"
        | "assistant.speaking"
        | "assistant.interrupted"
        | "voice.error"
        | "idle";
      session_id?: string;
      audio_level?: number;
      detail?: string;
    }) =>
      request<{ accepted: boolean; orb_state: AssistantOrbState }>("/api/v1/voice/state", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    interruptDirect: (payload?: { session_id?: string; run_id?: string }) =>
      request<{ cancelled_count: number; orb_state: AssistantOrbState; hermes_stopped?: boolean }>(
        "/api/v1/voice/interrupt",
        {
          method: "POST",
          body: JSON.stringify(payload ?? {}),
        },
      ),
    streamUrl: `${API_URL}/api/v1/voice/stream`,
  },
  integrations: {
    list: () => request<IntegrationStatus[]>("/api/v1/integrations"),
    get: (id: string) => request<IntegrationStatus>(`/api/v1/integrations/${id}`),
    activity: (limit = 50) =>
      request<IntegrationAudit[]>(`/api/v1/integrations/activity?limit=${limit}`),
    connect: (
      id: string,
      payload: { secret: string; scopes?: string; key_name?: string; project_id?: string },
    ) =>
      request<{ ok: boolean; credential: IntegrationCredentialMeta }>(
        `/api/v1/integrations/${id}/connect`,
        { method: "POST", body: JSON.stringify(payload) },
      ),
    credentials: (id: string) =>
      request<IntegrationCredentialMeta[]>(`/api/v1/integrations/${id}/credentials`),
    revoke: (id: string, credentialId: string) =>
      request<void>(`/api/v1/integrations/${id}/credentials/${credentialId}`, {
        method: "DELETE",
      }),
    invoke: (
      id: string,
      payload: {
        capability_id: string;
        arguments?: Record<string, unknown>;
        project_id?: string;
        approved?: boolean;
        dry_run?: boolean;
      },
    ) =>
      request<Record<string, unknown>>(`/api/v1/integrations/${id}/invoke`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  },
  auth: {
    sseTicket: () =>
      request<{ ticket: string; expires_in_seconds: number }>("/api/v1/auth/sse-ticket", {
        method: "POST",
      }),
  },
  jarvis: {
    health: () => request<JarvisRuntimeHealth>("/api/v1/jarvis/health"),
    telemetryHistory: (window: "1h" | "6h" | "24h" | "7d" = "1h") =>
      request<JarvisTelemetryHistory>(`/api/v1/jarvis/telemetry/history?window=${window}`),
    gitStatus: () => request<JarvisGitStatusResponse>("/api/v1/jarvis/git/status"),
    recentTests: (limit = 40) =>
      request<JarvisRecentTestsResponse>(`/api/v1/jarvis/tests/recent?limit=${limit}`),
    flags: () => request<JarvisFeatureFlags>("/api/v1/jarvis/flags"),
    models: (refresh = false) =>
      request<JarvisModelCatalog>(`/api/v1/jarvis/models${refresh ? "?refresh=true" : ""}`),
    updateRouting: (payload: JarvisTierRoutingConfig) =>
      request<JarvisTierRoutingConfig>("/api/v1/jarvis/models/routing", {
        method: "PUT",
        body: JSON.stringify(payload),
      }),
    classify: (payload: { prompt: string; requires_tools?: boolean; is_voice?: boolean }) =>
      request<JarvisClassifyResponse>("/api/v1/jarvis/models/classify", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    agents: () => request<JarvisAgentsCatalog>("/api/v1/jarvis/agents"),
    messageAgent: (
      agentId: string,
      message: string,
      opts?: {
        requested_tools?: string[];
        approved_tools?: string[];
        metadata?: Record<string, unknown>;
      },
    ) =>
      request<Record<string, unknown>>(
        `/api/v1/jarvis/agents/${encodeURIComponent(agentId)}/message`,
        {
          method: "POST",
          body: JSON.stringify({
            message,
            ...(opts?.requested_tools?.length ? { requested_tools: opts.requested_tools } : {}),
            ...(opts?.approved_tools?.length ? { approved_tools: opts.approved_tools } : {}),
            ...(opts?.metadata ? { metadata: opts.metadata } : {}),
          }),
        },
      ),
    mcp: () => request<JarvisMCPControl>("/api/v1/jarvis/mcp"),
    traces: (limit = 20) => request<JarvisTracesResponse>(`/api/v1/jarvis/traces?limit=${limit}`),
    trace: (traceId: string) =>
      request<Record<string, unknown>>(`/api/v1/jarvis/traces/${encodeURIComponent(traceId)}`),
    interrupt: (sessionId?: string) =>
      request<{ cancelled_count: number; orb_state: AssistantOrbState }>("/api/v1/voice/interrupt", {
        method: "POST",
        body: JSON.stringify(sessionId ? { session_id: sessionId } : {}),
      }),
    streamUrl: (after?: number | null, sseTicket?: string | null) => {
      const params = new URLSearchParams();
      if (typeof after === "number" && Number.isFinite(after) && after >= 0) {
        params.set("after", String(after));
      }
      if (sseTicket) {
        params.set("sse_ticket", sseTicket);
      }
      const qs = params.toString();
      return `${API_URL}/api/v1/jarvis/stream${qs ? `?${qs}` : ""}`;
    },
    hermes: {
      status: () => request<HermesStatus>("/api/v1/jarvis/hermes/status"),
      skills: () => request<HermesSkillsResponse>("/api/v1/jarvis/hermes/skills"),
      specialists: () => request<HermesSpecialistsResponse>("/api/v1/jarvis/hermes/specialists"),
      createRun: (payload: {
        input: string;
        conversation_id?: string;
        model?: string;
        skill?: string;
        specialist?: string;
        instructions?: string;
        idempotency_key?: string;
      }) =>
        request<HermesRunResponse>("/api/v1/jarvis/hermes/runs", {
          method: "POST",
          body: JSON.stringify(payload),
        }),
      getRun: (runId: string) =>
        request<HermesRunResponse>(`/api/v1/jarvis/hermes/runs/${encodeURIComponent(runId)}`),
      runEventsUrl: (runId: string) =>
        `${API_URL}/api/v1/jarvis/hermes/runs/${encodeURIComponent(runId)}/events`,
      approve: (runId: string, choice: "once" | "session" | "always" | "deny", requestId?: string, toolName?: string) =>
        request<Record<string, unknown>>(
          `/api/v1/jarvis/hermes/runs/${encodeURIComponent(runId)}/approval`,
          {
            method: "POST",
            body: JSON.stringify({
              choice,
              ...(requestId ? { request_id: requestId } : {}),
              ...(toolName ? { tool_name: toolName } : {}),
            }),
          },
        ),
      steer: (runId: string, message: string) =>
        request<Record<string, unknown>>(
          `/api/v1/jarvis/hermes/runs/${encodeURIComponent(runId)}/steer`,
          {
            method: "POST",
            body: JSON.stringify({ message }),
          },
        ),
      stop: (runId: string) =>
        request<Record<string, unknown>>(
          `/api/v1/jarvis/hermes/runs/${encodeURIComponent(runId)}/stop`,
          { method: "POST" },
        ),
      approvals: (status?: string, limit = 50) => {
        const params = new URLSearchParams();
        if (status) params.set("status", status);
        params.set("limit", String(limit));
        return request<HermesApprovalsResponse>(`/api/v1/jarvis/hermes/approvals?${params.toString()}`);
      },
      audit: (limit = 50) =>
        request<Record<string, unknown>>(`/api/v1/jarvis/hermes/audit?limit=${limit}`),
    },
  },
};

export type HermesApprovalItem = {
  id: string;
  request_id: string | null;
  run_id: string;
  tool_name: string | null;
  action: string | null;
  scope: string | null;
  command_preview: string | null;
  status: string;
  expires_at: string | null;
  created_at?: string | null;
  decided_at?: string | null;
  reason?: string | null;
};

export type HermesApprovalsResponse = {
  count: number;
  source: string;
  approvals: HermesApprovalItem[];
};

export type AssistantOrbState =
  | "offline"
  | "initializing"
  | "idle"
  | "listening"
  | "processing"
  | "reasoning"
  | "executing_tool"
  | "speaking"
  | "interrupted"
  | "error";

export type JarvisFeatureFlags = {
  hermes_enabled?: boolean;
  openjarvis_enabled: boolean;
  voice_enabled: boolean;
  voice_daemon_enabled: boolean;
  wake_word_enabled: boolean;
  desktop_actions_enabled: boolean;
  autonomous_execution_enabled: boolean;
  proactive_enabled: boolean;
};

export type JarvisServiceStatus = {
  name: string;
  status: "ok" | "degraded" | "offline" | "disabled" | string;
  enabled: boolean;
  endpoint: string | null;
  latency_ms: number | null;
  detail: string | null;
  metadata: Record<string, unknown>;
};

export type JarvisSystemTelemetry = {
  platform: string;
  machine: string;
  cpu_count: number | null;
  cpu_percent: number | null;
  load_avg_1m: number | null;
  memory_total_bytes: number | null;
  memory_used_bytes: number | null;
  memory_available_bytes: number | null;
  memory_percent: number | null;
  disk_total_bytes: number | null;
  disk_free_bytes: number | null;
  disk_percent: number | null;
  external_storage_path?: string | null;
  external_storage_mounted?: boolean | null;
  external_storage_total_bytes?: number | null;
  external_storage_free_bytes?: number | null;
  external_storage_percent?: number | null;
  docker_available?: boolean | null;
  docker_containers?: Array<{
    name: string;
    state: string;
    status: string;
    image: string;
    restart_count: number;
  }>;
  api_metrics?: {
    window_seconds?: number;
    request_count?: number;
    requests_per_min?: number;
    p50_ms?: number | null;
    p95_ms?: number | null;
    error_4xx?: number;
    error_5xx?: number;
    error_rate_percent?: number;
  };
  gpu_note: string | null;
  source: string;
};

export type JarvisRuntimeHealth = {
  status: string;
  orb_state: AssistantOrbState;
  active_runtime?: "hermes" | "openjarvis" | "unavailable" | string;
  checked_at: string;
  active_model: string | null;
  services: JarvisServiceStatus[];
  telemetry: JarvisSystemTelemetry;
  flags: JarvisFeatureFlags;
  monitor?: {
    running?: boolean;
    interval_seconds?: number;
    retention_days?: number;
    tick_count?: number;
    last_tick_at?: string | null;
    last_error?: string | null;
  };
};

export type JarvisTelemetryHistory = {
  window: string;
  count: number;
  since: string;
  samples: Array<{
    id: string;
    recorded_at: string;
    overall_status: string;
    cpu_percent: number | null;
    memory_percent: number | null;
    disk_percent: number | null;
    external_disk_percent: number | null;
    api_p50_ms: number | null;
    api_p95_ms: number | null;
    api_rpm: number | null;
    api_error_rate: number | null;
    docker_running: number | null;
    docker_total: number | null;
    services_status: Record<string, string>;
  }>;
};

export type JarvisGitStatusResponse = {
  count: number;
  repositories: Array<{
    project_id: string;
    name: string;
    status: string;
    git_url: string | null;
    default_branch: string;
    local_path: string | null;
    repo: {
      available: boolean;
      path?: string;
      reason?: string;
      branch?: string;
      dirty?: boolean;
      changed_count?: number;
      changed_sample?: string[];
      recent_commits?: string[];
    };
  }>;
};

export type JarvisRecentTestsResponse = {
  commands: Array<{
    id: string;
    project_id: string | null;
    execution_session_id: string | null;
    argv: string[];
    cwd: string;
    status: string;
    exit_code: number | null;
    started_at: string | null;
    finished_at: string | null;
    stderr_preview: string;
    stdout_preview: string;
  }>;
  executions: Array<{
    id: string;
    project_id: string | null;
    status: string;
    mode: string;
    request_text: string;
    updated_at: string | null;
  }>;
};

export type HermesStatus = {
  enabled: boolean;
  configured: boolean;
  active_runtime: string;
  configured_runtime: string;
  status: string;
  endpoint: string;
  version?: string | null;
  model_name?: string | null;
  endpoints_count?: number;
  features?: Record<string, unknown>;
  detail?: string | null;
};

export type HermesSkill = {
  name: string;
  description: string;
  source: string;
  curated?: boolean;
  tags: string[];
  version?: string | null;
};

export type HermesSkillsResponse = {
  source: "hermes" | "local_curated" | string;
  hermes_status: string;
  count: number;
  curated_count?: number;
  skills: HermesSkill[];
  detail?: string | null;
};

export type HermesSpecialist = {
  id: string;
  name: string;
  description: string;
  skill: string;
  mode: "read-only" | "approval-gated" | "advisory" | string;
  recommended_tools: string[];
  blocked_actions: string[];
  delegation_guidance: string;
  inherits_devos_permissions: boolean;
  execution_model: string;
};

export type HermesSpecialistsResponse = {
  execution_model: string;
  shared_runtime_model: boolean;
  inherits_devos_permissions: boolean;
  count: number;
  specialists: HermesSpecialist[];
};

export type HermesRunResponse = {
  run_id?: string;
  id?: string;
  status?: string;
  skill?: string | null;
  specialist?: string | null;
  [key: string]: unknown;
};

export type JarvisDiscoveredModel = {
  id: string;
  source: string;
  running: boolean;
  size_bytes: number | null;
  family: string | null;
  parameter_size: string | null;
  quantization_level: string | null;
  owned_by: string | null;
  is_local: boolean;
  context_window?: number | null;
  estimated_billions: number | null;
};

export type JarvisTierRoutingConfig = {
  fast: string | null;
  standard: string | null;
  reasoning: string | null;
  prefer_loaded_model: boolean;
};

export type JarvisModelCatalog = {
  openjarvis_status: string;
  ollama_status: string;
  active_model: string | null;
  running_models: string[];
  models: JarvisDiscoveredModel[];
  tier_config: JarvisTierRoutingConfig;
  resolved_tiers: Record<string, string | null>;
  detail: string | null;
};

export type JarvisClassifyResponse = {
  tier: "fast" | "standard" | "reasoning";
  registry_tier: string;
  score: number;
  rationale: string;
  ambiguous: boolean;
  resolved_model: string | null;
};

export type JarvisAgent = {
  id: string;
  name: string;
  status: string;
  agent_type: string | null;
  model: string | null;
  description: string | null;
  tools: string[];
  metadata: Record<string, unknown>;
};

export type JarvisAgentsCatalog = {
  openjarvis_status: string;
  agents: JarvisAgent[];
  detail: string | null;
};

export type JarvisMCPTool = {
  name: string;
  description: string;
  server: string | null;
  input_schema: Record<string, unknown>;
  risk_class: "read_only" | "reversible" | "external_side_effect" | "destructive";
  required_permission: string;
  requires_approval: boolean;
  timeout_seconds: number;
  status: string;
};

export type JarvisMCPControl = {
  openjarvis_status: string;
  active_runtime?: string | null;
  hermes_status?: string | null;
  config: {
    config_path: string;
    exists: boolean;
    servers: Array<{
      name: string;
      transport: string;
      command_or_url: string | null;
      enabled: boolean;
      status: string;
      tool_count: number;
    }>;
    note: string | null;
  };
  tools: JarvisMCPTool[];
  detail: string | null;
};

export type JarvisTrace = {
  trace_id: string;
  agent_id: string | null;
  status: string;
  model: string | null;
  started_at: string | null;
  duration_ms: number | null;
  steps: Record<string, unknown>[];
  metadata: Record<string, unknown>;
};

export type JarvisTracesResponse = {
  openjarvis_status: string;
  traces: JarvisTrace[];
  detail: string | null;
};

export { API_URL };
