"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, RefreshCw, Send, Square } from "lucide-react";
import {
  api,
  type AgentDefinition,
  type HermesSkillsResponse,
  type HermesSpecialistsResponse,
  type HermesStatus,
  type JarvisAgentsCatalog,
  type JarvisTracesResponse,
} from "@/lib/api";
import { useJarvisStream } from "@/lib/use-jarvis-stream";
import { AgentNetwork } from "@/components/agent-network";
import SpotlightCard from "@/components/reactbits/SpotlightCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

function agentEventTone(name: string): string {
  if (name.includes("error") || name.includes("security_block")) return "text-rose-300";
  if (name.includes("cancelled")) return "text-amber-300";
  if (name.includes("subagent_")) return "text-cyan-300";
  if (name.includes("tool_") || name.includes("trace_")) return "text-violet-300";
  if (name.includes("completed")) return "text-emerald-300";
  return "text-sky-300";
}

type HermesSubtask = {
  id: string;
  goal: string;
  status: string;
  taskIndex?: number;
  taskCount?: number;
  model?: string;
  toolCount?: number;
  durationSeconds?: number;
  summary?: string;
};

type HermesEventPayload = {
  run_id?: string;
  tool?: string;
  tool_name?: string;
  preview?: string;
  error?: string | boolean;
  skill?: string;
  specialist?: string;
  subagent_id?: string;
  delegation_id?: string;
  goal?: string;
  status?: string;
  task_index?: number;
  task_count?: number;
  model?: string;
  tool_count?: number;
  duration_seconds?: number;
  summary?: string;
};

export function AgentCenter({
  initialCatalog,
  initialTraces,
  engineeringAgents,
  error: initialError,
}: {
  initialCatalog: JarvisAgentsCatalog | null;
  initialTraces: JarvisTracesResponse | null;
  engineeringAgents: AgentDefinition[];
  error: string | null;
}) {
  const [catalog, setCatalog] = useState<JarvisAgentsCatalog | null>(initialCatalog);
  const [tracesRes, setTracesRes] = useState<JarvisTracesResponse | null>(initialTraces);
  const [error, setError] = useState<string | null>(initialError);
  const [refreshing, setRefreshing] = useState(false);

  const [selectedId, setSelectedId] = useState<string>("assistant_agent");
  const [message, setMessage] = useState("");
  const [requestedTools, setRequestedTools] = useState<string[]>([]);
  const [approvedTools, setApprovedTools] = useState<string[]>([]);
  const [sending, setSending] = useState(false);
  const [reply, setReply] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);

  const [expandedTrace, setExpandedTrace] = useState<string | null>(null);
  const [traceDetails, setTraceDetails] = useState<Record<string, unknown>>({});
  const [traceLoading, setTraceLoading] = useState<string | null>(null);
  const [showLegacyOpenJarvis, setShowLegacyOpenJarvis] = useState(
    initialCatalog?.openjarvis_status === "ok",
  );

  const [hermesStatus, setHermesStatus] = useState<HermesStatus | null>(null);
  const [hermesSkills, setHermesSkills] = useState<HermesSkillsResponse | null>(null);
  const [hermesSpecialists, setHermesSpecialists] = useState<HermesSpecialistsResponse | null>(null);
  const [selectedSkill, setSelectedSkill] = useState<string>("");
  const [selectedSpecialist, setSelectedSpecialist] = useState<string>("");
  const [showAllSkills, setShowAllSkills] = useState(false);
  const [hermesPrompt, setHermesPrompt] = useState("");
  const [hermesRunId, setHermesRunId] = useState<string | null>(null);
  const [hermesRunState, setHermesRunState] = useState<string | null>(null);
  const [hermesRunError, setHermesRunError] = useState<string | null>(null);
  const [hermesRunErrors, setHermesRunErrors] = useState<string[]>([]);
  const [activeSkill, setActiveSkill] = useState<string | null>(null);
  const [activeSpecialist, setActiveSpecialist] = useState<string | null>(null);
  const [activeTool, setActiveTool] = useState<{ name: string; preview?: string } | null>(null);
  const [activeSubtasks, setActiveSubtasks] = useState<HermesSubtask[]>([]);
  const [completedSubtasks, setCompletedSubtasks] = useState<HermesSubtask[]>([]);
  const [hermesBusy, setHermesBusy] = useState(false);
  const runStreamRef = useRef<EventSource | null>(null);

  const closeRunStream = useCallback(() => {
    runStreamRef.current?.close();
    runStreamRef.current = null;
  }, []);

  useEffect(() => () => closeRunStream(), [closeRunStream]);

  const attachRunStream = useCallback(
    (runId: string) => {
      closeRunStream();
      const es = new EventSource(api.jarvis.hermes.runEventsUrl(runId), { withCredentials: true });
      runStreamRef.current = es;
      const parse = (ev: Event): HermesEventPayload => {
        try {
          return JSON.parse((ev as MessageEvent<string>).data) as HermesEventPayload;
        } catch {
          return {};
        }
      };
      const pushError = (msg: string) => {
        setHermesRunError(msg);
        setHermesRunErrors((prev) => [msg, ...prev].slice(0, 10));
      };
      const update = (label: string, terminal = false): EventListener => (ev) => {
        const parsed = parse(ev);
        setHermesRunState(label);
        if (parsed.skill) setActiveSkill(parsed.skill);
        if (parsed.specialist) setActiveSpecialist(parsed.specialist);
        if (label === "error") {
          const msg = typeof parsed.error === "string" && parsed.error ? parsed.error : "Hermes run failed.";
          pushError(msg);
        }
        if (terminal) {
          setActiveTool(null);
          closeRunStream();
        }
      };
      es.addEventListener("agent.queued", update("queued"));
      es.addEventListener("agent.started", update("running"));
      es.addEventListener("agent.tool_started", (ev) => {
        const parsed = parse(ev);
        const toolName = parsed.tool ?? parsed.tool_name ?? "tool";
        setHermesRunState("executing tool");
        setActiveTool({ name: toolName, preview: parsed.preview });
        if (parsed.skill) {
          setActiveSkill(parsed.skill);
        } else if (toolName === "skill_view" && parsed.preview) {
          const m = parsed.preview.match(/([a-z0-9]+(?:-[a-z0-9]+)+)/i);
          if (m?.[1]) setActiveSkill(m[1]);
        }
      });
      es.addEventListener("agent.tool_completed", (ev) => {
        const parsed = parse(ev);
        const toolName = parsed.tool ?? parsed.tool_name ?? "tool";
        setActiveTool(null);
        setHermesRunState("running");
        if (parsed.error) {
          pushError(`Tool ${toolName} failed${parsed.preview ? `: ${parsed.preview}` : ""}`);
        }
      });
      es.addEventListener("agent.subagent_started", (ev) => {
        const parsed = parse(ev);
        const id = parsed.subagent_id ?? parsed.delegation_id ?? `sub-${parsed.task_index ?? 0}`;
        const subtask: HermesSubtask = {
          id,
          goal: parsed.goal ?? parsed.preview ?? "Delegated subtask",
          status: parsed.status ?? "running",
          taskIndex: parsed.task_index,
          taskCount: parsed.task_count,
          model: parsed.model,
        };
        setHermesRunState("delegating");
        setActiveSubtasks((prev) => [subtask, ...prev.filter((s) => s.id !== id)]);
      });
      es.addEventListener("agent.subagent_completed", (ev) => {
        const parsed = parse(ev);
        const id = parsed.subagent_id ?? parsed.delegation_id ?? `sub-${parsed.task_index ?? 0}`;
        const status = parsed.status ?? "completed";
        const done: HermesSubtask = {
          id,
          goal: parsed.goal ?? parsed.preview ?? "Delegated subtask",
          status,
          taskIndex: parsed.task_index,
          taskCount: parsed.task_count,
          model: parsed.model,
          toolCount: parsed.tool_count,
          durationSeconds: parsed.duration_seconds,
          summary: parsed.summary,
        };
        setActiveSubtasks((prev) => {
          const next = prev.filter((s) => s.id !== id);
          if (next.length === 0) setHermesRunState("running");
          return next;
        });
        setCompletedSubtasks((prev) => [done, ...prev.filter((s) => s.id !== id)]);
        if (status === "error" || status === "failed" || status === "interrupted") {
          pushError(`Subtask ${id} ${status}: ${done.goal}`);
        }
      });
      es.addEventListener("agent.approval_required", update("awaiting approval"));
      es.addEventListener("agent.approval_responded", update("resumed"));
      es.addEventListener("agent.stopping", update("stopping"));
      es.addEventListener("agent.completed", update("completed", true));
      es.addEventListener("agent.cancelled", update("cancelled", true));
      es.addEventListener("agent.error", update("error", true));
      es.onerror = () => {
        closeRunStream();
      };
    },
    [closeRunStream],
  );

  const loadHermes = useCallback(async () => {
    const [st, sk, sp] = await Promise.allSettled([
      api.jarvis.hermes.status(),
      api.jarvis.hermes.skills(),
      api.jarvis.hermes.specialists(),
    ]);
    if (st.status === "fulfilled") setHermesStatus(st.value);
    if (sk.status === "fulfilled") setHermesSkills(sk.value);
    if (sp.status === "fulfilled") setHermesSpecialists(sp.value);
  }, []);

  useEffect(() => {
    void loadHermes();
  }, [loadHermes]);

  const hermesOnline = hermesStatus?.status === "ok";
  const activeRuntime = hermesStatus?.active_runtime ?? (catalog?.openjarvis_status === "ok" ? "openjarvis" : "unavailable");

  const { connected, recentEvents } = useJarvisStream();
  const agentEvents = useMemo(
    () => recentEvents.filter((ev) => ev.event.startsWith("agent.")).slice(0, 12),
    [recentEvents],
  );
  const pendingApproval = useMemo(
    () =>
      agentEvents.find((ev) => {
        if (ev.event !== "agent.approval_required" || typeof ev.run_id !== "string") return false;
        const reqId = ev.request_id ?? ev.approval_id ?? null;
        return !agentEvents.some(
          (later) =>
            later.id > ev.id &&
            later.event === "agent.approval_responded" &&
            later.run_id === ev.run_id &&
            (reqId === null || (later.request_id ?? later.approval_id ?? null) === reqId),
        );
      }) ?? null,
    [agentEvents],
  );

  const agents = catalog?.agents ?? [];
  const selectedAgent = agents.find((a) => a.id === selectedId) ?? null;
  const traces = tracesRes?.traces ?? [];
  const online = catalog?.openjarvis_status === "ok";

  const selectAgent = (id: string) => {
    setSelectedId(id);
    setRequestedTools([]);
    setApprovedTools([]);
    setSendError(null);
  };

  const toggleTool = (tool: string, kind: "requested" | "approved") => {
    if (kind === "requested") {
      setRequestedTools((prev) =>
        prev.includes(tool) ? prev.filter((t) => t !== tool) : [...prev, tool],
      );
      setApprovedTools((prev) => (requestedTools.includes(tool) ? prev.filter((t) => t !== tool) : prev));
    } else {
      setApprovedTools((prev) =>
        prev.includes(tool) ? prev.filter((t) => t !== tool) : [...prev, tool],
      );
      if (!requestedTools.includes(tool)) {
        setRequestedTools((prev) => [...prev, tool]);
      }
    }
  };

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const [c, t] = await Promise.all([
        api.jarvis.agents(),
        api.jarvis.traces(20),
        loadHermes(),
      ]);
      setCatalog(c);
      setTracesRes(t);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh agents");
    } finally {
      setRefreshing(false);
    }
  }, [loadHermes]);

  const handleHermesRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!hermesPrompt.trim() || !hermesOnline) return;
    setHermesBusy(true);
    setHermesRunError(null);
    setHermesRunErrors([]);
    setActiveTool(null);
    setActiveSubtasks([]);
    setCompletedSubtasks([]);
    try {
      const res = await api.jarvis.hermes.createRun({
        input: hermesPrompt.trim(),
        ...(selectedSkill ? { skill: selectedSkill } : {}),
        ...(selectedSpecialist ? { specialist: selectedSpecialist } : {}),
      });
      const id = String(res.run_id ?? res.id ?? "");
      setHermesRunId(id || null);
      setHermesRunState(String(res.status ?? "queued"));
      setActiveSkill(res.skill ?? (selectedSkill || null));
      setActiveSpecialist(res.specialist ?? (selectedSpecialist || null));
      setHermesPrompt("");
      if (id) attachRunStream(id);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Hermes run failed";
      setHermesRunError(msg);
      setHermesRunErrors((prev) => [msg, ...prev].slice(0, 10));
    } finally {
      setHermesBusy(false);
    }
  };

  const handleHermesStop = async () => {
    if (!hermesRunId) return;
    try {
      await api.jarvis.hermes.stop(hermesRunId);
      setHermesRunState("stopping");
    } catch (err) {
      setHermesRunError(err instanceof Error ? err.message : "Failed to stop run");
    }
  };

  const handleHermesApproval = async (
    runId: string,
    choice: "once" | "deny",
    requestId?: string,
    toolName?: string,
  ) => {
    try {
      await api.jarvis.hermes.approve(runId, choice, requestId, toolName);
    } catch (err) {
      setHermesRunError(err instanceof Error ? err.message : "Failed to submit approval");
    }
  };

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!message.trim()) return;
    setSending(true);
    setSendError(null);
    setReply(null);
    try {
      const res = await api.jarvis.messageAgent(selectedId, message.trim(), {
        requested_tools: requestedTools,
        approved_tools: approvedTools,
      });
      setReply(JSON.stringify(res, null, 2));
      void api.jarvis.traces(20).then(setTracesRes).catch(() => undefined);
    } catch (err) {
      setSendError(err instanceof Error ? err.message : "Agent request failed");
    } finally {
      setSending(false);
    }
  };

  const handleInterrupt = async () => {
    try {
      await api.jarvis.interrupt();
    } catch {
      // surfaced via stream/error
    }
  };

  const toggleTrace = async (traceId: string) => {
    if (expandedTrace === traceId) {
      setExpandedTrace(null);
      return;
    }
    setExpandedTrace(traceId);
    if (traceDetails[traceId]) return;
    setTraceLoading(traceId);
    try {
      const detail = await api.jarvis.trace(traceId);
      setTraceDetails((prev) => ({ ...prev, [traceId]: detail }));
    } catch (err) {
      setTraceDetails((prev) => ({
        ...prev,
        [traceId]: { error: err instanceof Error ? err.message : "Failed to load trace" },
      }));
    } finally {
      setTraceLoading(null);
    }
  };

  return (
    <div className="space-y-6">
      {error ? (
        <Card>
          <CardBody>
            <p className="text-sm text-rose-300">{error}</p>
          </CardBody>
        </Card>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">JARVIS Agents & Hermes Runtime</h2>
          <p className="text-xs text-slate-400">
            Hermes Agent is the primary autonomous runtime (OpenJarvis kept for legacy rollback).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant={hermesOnline ? "success" : hermesStatus?.status === "disabled" ? "muted" : "danger"}>
            Hermes: {hermesStatus?.status ?? "checking"}
          </Badge>
          <Badge variant={online ? "success" : catalog?.openjarvis_status === "disabled" ? "muted" : "danger"}>
            OpenJarvis: {catalog?.openjarvis_status ?? "offline"}
          </Badge>
          <Button variant="ghost" size="sm" onClick={() => void refresh()} disabled={refreshing}>
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>
      </div>

      {/* Hermes Runtime & Curated Skills */}
      <Card>
        <CardHeader
          title="Hermes Agent Runtime"
          description={
            hermesOnline
              ? `Connected via DevOS proxy · ${hermesStatus?.endpoints_count ?? 0} API endpoints · ${hermesStatus?.model_name ? `model ${hermesStatus.model_name}` : "no model configured"}`
              : (hermesStatus?.detail ?? "Set HERMES_ENABLED=true and HERMES_API_KEY in .env, then run ./scripts/hermes start.")
          }
          action={
            <Badge variant={activeRuntime === "hermes" ? "info" : "muted"}>
              Active: {activeRuntime}
            </Badge>
          }
        />
        <CardBody className="space-y-4">
          {pendingApproval ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/35 bg-amber-500/10 px-3 py-2 text-xs">
              <div className="min-w-0">
                <p className="font-mono text-[10px] uppercase text-amber-300">
                  Approval Required · Run {String(pendingApproval.run_id)}
                </p>
                <p className="truncate text-amber-100">
                  {typeof pendingApproval.command === "string"
                    ? `Command: ${pendingApproval.command}`
                    : typeof pendingApproval.description === "string"
                      ? pendingApproval.description
                      : typeof pendingApproval.tool_name === "string" || typeof pendingApproval.tool === "string"
                        ? `Tool: ${String(pendingApproval.tool_name ?? pendingApproval.tool)}`
                        : "Hermes requested operator approval before proceeding."}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  onClick={() =>
                    void handleHermesApproval(
                      String(pendingApproval.run_id),
                      "once",
                      typeof (pendingApproval.request_id ?? pendingApproval.approval_id) === "string"
                        ? String(pendingApproval.request_id ?? pendingApproval.approval_id)
                        : undefined,
                      typeof (pendingApproval.tool_name ?? pendingApproval.tool) === "string"
                        ? String(pendingApproval.tool_name ?? pendingApproval.tool)
                        : undefined,
                    )
                  }
                >
                  Approve Once
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  onClick={() =>
                    void handleHermesApproval(
                      String(pendingApproval.run_id),
                      "deny",
                      typeof (pendingApproval.request_id ?? pendingApproval.approval_id) === "string"
                        ? String(pendingApproval.request_id ?? pendingApproval.approval_id)
                        : undefined,
                      typeof (pendingApproval.tool_name ?? pendingApproval.tool) === "string"
                        ? String(pendingApproval.tool_name ?? pendingApproval.tool)
                        : undefined,
                    )
                  }
                >
                  Deny
                </Button>
              </div>
            </div>
          ) : null}

          <form onSubmit={handleHermesRun} className="space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <label className="flex items-center gap-1.5 text-slate-400">
                <span className="font-mono text-[10px] uppercase tracking-wider">Skill</span>
                <select
                  value={selectedSkill}
                  onChange={(e) => setSelectedSkill(e.target.value)}
                  disabled={!hermesOnline || hermesBusy}
                  className="rounded-md border border-slate-400/20 bg-slate-950/80 px-2 py-1 font-mono text-[11px] text-slate-200 focus:border-sky-400/50 focus:outline-none"
                >
                  <option value="">Auto (Hermes selects)</option>
                  {(hermesSkills?.skills ?? [])
                    .filter((s) => s.curated)
                    .map((s) => (
                      <option key={s.name} value={s.name}>
                        {s.name}
                      </option>
                    ))}
                </select>
              </label>
              <label className="flex items-center gap-1.5 text-slate-400">
                <span className="font-mono text-[10px] uppercase tracking-wider">Specialist</span>
                <select
                  value={selectedSpecialist}
                  onChange={(e) => {
                    const next = e.target.value;
                    setSelectedSpecialist(next);
                    const matched = hermesSpecialists?.specialists.find((sp) => sp.id === next);
                    if (matched && !selectedSkill) setSelectedSkill(matched.skill);
                  }}
                  disabled={!hermesOnline || hermesBusy}
                  className="rounded-md border border-slate-400/20 bg-slate-950/80 px-2 py-1 font-mono text-[11px] text-slate-200 focus:border-sky-400/50 focus:outline-none"
                >
                  <option value="">Auto (Main assistant)</option>
                  {(hermesSpecialists?.specialists ?? []).map((sp) => (
                    <option key={sp.id} value={sp.id}>
                      {sp.name}
                    </option>
                  ))}
                </select>
              </label>
              {selectedSkill || selectedSpecialist ? (
                <button
                  type="button"
                  onClick={() => {
                    setSelectedSkill("");
                    setSelectedSpecialist("");
                  }}
                  className="font-mono text-[10px] text-slate-400 underline hover:text-slate-200"
                >
                  reset
                </button>
              ) : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                value={hermesPrompt}
                onChange={(e) => setHermesPrompt(e.target.value)}
                placeholder={
                  hermesOnline
                    ? "Submit an autonomous task to Hermes Agent..."
                    : "Enable and start Hermes (./scripts/hermes start) to submit runs"
                }
                disabled={!hermesOnline || hermesBusy}
                className="min-w-[240px] flex-1"
              />
              <Button type="submit" disabled={!hermesOnline || hermesBusy || !hermesPrompt.trim()}>
                <Send className="h-3.5 w-3.5" /> {hermesBusy ? "Starting..." : "Run in Hermes"}
              </Button>
              {hermesRunId ? (
                <Button type="button" variant="danger" onClick={() => void handleHermesStop()}>
                  <Square className="h-3 w-3" /> Stop ({hermesRunState ?? "active"})
                </Button>
              ) : null}
            </div>
          </form>

          {/* Live Execution & Delegation Status (driven by real Hermes SSE events) */}
          <div className="grid gap-2 rounded-xl border border-[#8295A8]/16 bg-[#080F19]/80 p-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#8295A8]">Selected Skill</p>
              <p className="mt-0.5 truncate font-mono text-xs text-[#EAF6FF]">
                {activeSkill ?? (selectedSkill || "auto")}
              </p>
            </div>
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#8295A8]">Active Specialist</p>
              <p className="mt-0.5 truncate font-mono text-xs text-[#EAF6FF]">
                {activeSpecialist ?? (selectedSpecialist || "main assistant")}
              </p>
            </div>
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#8295A8]">Current Execution</p>
              <p className="mt-0.5 truncate font-mono text-xs text-sky-300">
                {hermesRunId
                  ? `${hermesRunState ?? "queued"}${activeTool ? ` · ${activeTool.name}` : ""}`
                  : "idle"}
              </p>
              {hermesRunId ? (
                <p className="truncate font-mono text-[10px] text-slate-500">{hermesRunId}</p>
              ) : null}
            </div>
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#8295A8]">Delegation Progress</p>
              <p className="mt-0.5 font-mono text-xs text-cyan-300">
                {activeSubtasks.length} active · {completedSubtasks.length} completed
              </p>
            </div>
          </div>

          {activeSubtasks.length > 0 || completedSubtasks.length > 0 ? (
            <div className="grid gap-3 lg:grid-cols-2">
              <div className="rounded-lg border border-cyan-400/20 bg-cyan-950/15 p-3">
                <p className="mb-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-cyan-300">
                  Active Subtasks ({activeSubtasks.length})
                </p>
                {activeSubtasks.length === 0 ? (
                  <p className="text-[11px] text-slate-400">No active delegated subtasks.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {activeSubtasks.map((st) => (
                      <li key={st.id} className="rounded border border-cyan-400/15 bg-slate-950/60 px-2.5 py-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-mono text-[11px] text-cyan-200">{st.id}</span>
                          <Badge variant="info">
                            {st.taskIndex != null && st.taskCount != null
                              ? `${st.taskIndex + 1}/${st.taskCount}`
                              : st.status}
                          </Badge>
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-300">{st.goal}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="rounded-lg border border-emerald-400/20 bg-emerald-950/15 p-3">
                <p className="mb-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-emerald-300">
                  Completed Subtasks ({completedSubtasks.length})
                </p>
                {completedSubtasks.length === 0 ? (
                  <p className="text-[11px] text-slate-400">No completed subtasks yet.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {completedSubtasks.map((st) => (
                      <li key={st.id} className="rounded border border-emerald-400/15 bg-slate-950/60 px-2.5 py-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-mono text-[11px] text-emerald-200">{st.id}</span>
                          <Badge
                            variant={
                              st.status === "error" || st.status === "failed"
                                ? "danger"
                                : st.status === "interrupted"
                                  ? "warning"
                                  : "success"
                            }
                          >
                            {st.status}
                            {st.durationSeconds != null ? ` · ${st.durationSeconds.toFixed(1)}s` : ""}
                          </Badge>
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-300">{st.summary ?? st.goal}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          ) : null}

          {hermesRunError || hermesRunErrors.length > 0 ? (
            <div className="rounded-lg border border-rose-400/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-rose-300">
                Errors ({hermesRunErrors.length || 1})
              </p>
              <ul className="mt-1 space-y-0.5 font-mono text-[11px]">
                {(hermesRunErrors.length > 0 ? hermesRunErrors : [hermesRunError!]).map((msg, idx) => (
                  <li key={`${idx}-${msg}`} className="break-words">
                    {msg}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {/* Scoped Specialist Workflows (ephemeral delegate_task, shared model) */}
          {hermesSpecialists && hermesSpecialists.specialists.length > 0 ? (
            <div>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8295A8]">
                  Specialist Workflows ({hermesSpecialists.count})
                </p>
                <span className="font-mono text-[10px] text-[#8295A8]">
                  Native ephemeral delegate_task · shared runtime model · inherits DevOS permissions
                </span>
              </div>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {hermesSpecialists.specialists.map((sp) => {
                  const chosen = selectedSpecialist === sp.id || activeSpecialist === sp.id;
                  return (
                    <button
                      key={sp.id}
                      type="button"
                      onClick={() => {
                        if (selectedSpecialist === sp.id) {
                          setSelectedSpecialist("");
                        } else {
                          setSelectedSpecialist(sp.id);
                          setSelectedSkill(sp.skill);
                        }
                      }}
                      className={`rounded-lg border px-3 py-2 text-left transition ${
                        chosen
                          ? "border-cyan-400/55 bg-cyan-950/25"
                          : "border-[#8295A8]/16 bg-[#0C1420]/75 hover:border-slate-400/35"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-xs text-[#EAF6FF]">{sp.name}</span>
                        <Badge
                          variant={
                            sp.mode === "read-only"
                              ? "info"
                              : sp.mode === "approval-gated"
                                ? "warning"
                                : "muted"
                          }
                        >
                          {sp.mode}
                        </Badge>
                      </div>
                      <p className="mt-1 line-clamp-2 text-[11px] text-[#8295A8]">{sp.description}</p>
                      <p className="mt-1.5 font-mono text-[10px] text-slate-400">skill: {sp.skill}</p>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null}

          <div>
            <div className="mb-2 flex items-center justify-between gap-2">
              <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8295A8]">
                J.A.R.V.I.S. Curated Skills ({hermesSkills?.curated_count ?? 0} of {hermesSkills?.count ?? 0})
              </p>
              <div className="flex items-center gap-2">
                {(hermesSkills?.count ?? 0) > (hermesSkills?.curated_count ?? 0) ? (
                  <button
                    type="button"
                    onClick={() => setShowAllSkills((v) => !v)}
                    className="font-mono text-[10px] text-sky-300 underline hover:text-sky-200"
                  >
                    {showAllSkills ? "curated only" : `show all ${hermesSkills?.count}`}
                  </button>
                ) : null}
                <span className="font-mono text-[10px] text-[#8295A8]">
                  Source: {hermesSkills?.source ?? "loading"}
                </span>
              </div>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {(hermesSkills?.skills ?? [])
                .filter((sk) => showAllSkills || sk.curated)
                .map((sk) => {
                  const chosen = selectedSkill === sk.name || activeSkill === sk.name;
                  return (
                    <button
                      key={sk.name}
                      type="button"
                      onClick={() => setSelectedSkill((prev) => (prev === sk.name ? "" : sk.name))}
                      className={`rounded-lg border px-3 py-2 text-left transition ${
                        chosen
                          ? "border-sky-400/55 bg-sky-950/25"
                          : "border-[#8295A8]/16 bg-[#0C1420]/75 hover:border-slate-400/35"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-xs text-[#EAF6FF]">{sk.name}</span>
                        <div className="flex items-center gap-1">
                          {sk.curated ? <Badge variant="info">curated</Badge> : null}
                          {sk.version ? (
                            <span className="font-mono text-[10px] text-[#8295A8]">v{sk.version}</span>
                          ) : null}
                        </div>
                      </div>
                      {sk.description ? (
                        <p className="mt-1 line-clamp-2 text-[11px] text-[#8295A8]">{sk.description}</p>
                      ) : null}
                    </button>
                  );
                })}
            </div>
          </div>
        </CardBody>
      </Card>

      <AgentNetwork
        agents={agents}
        events={agentEvents}
        selectedId={selectedId}
        openjarvisOnline={hermesOnline || online}
        activeRuntime={activeRuntime}
        onSelect={selectAgent}
      />

      <Card>
        <CardHeader
          title="Live Agent Activity"
          description="Relayed from Hermes & DevOS runtime over SSE."
          action={
            <Badge variant={connected ? "success" : "muted"}>
              {connected ? "Live" : "Offline"}
            </Badge>
          }
        />
        <CardBody>
          {agentEvents.length === 0 ? (
            <p className="text-xs text-slate-400">
              No live agent events yet. Start a run to inspect inference, tool, and trace steps.
            </p>
          ) : (
            <ul className="max-h-64 space-y-1.5 overflow-y-auto text-xs">
              {agentEvents.map((ev) => (
                <li
                  key={`${ev.id}-${ev.event}`}
                  className="rounded-md border border-slate-400/10 bg-slate-950/60 px-2.5 py-1.5"
                >
                  <span className={`font-mono text-[11px] ${agentEventTone(ev.event)}`}>
                    {ev.event}
                  </span>
                  {typeof ev.agent_id === "string" || typeof ev.tool === "string" ? (
                    <p className="truncate text-[11px] text-slate-400">
                      {[ev.agent_id, ev.tool].filter(Boolean).join(" · ")}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      <div className="space-y-3">
        {catalog?.openjarvis_status !== "ok" ? (
          <button
            type="button"
            onClick={() => setShowLegacyOpenJarvis((v) => !v)}
            aria-expanded={showLegacyOpenJarvis}
            className="flex w-full items-center justify-between rounded-xl border border-slate-400/15 bg-[#0b1222]/60 px-4 py-3 text-left text-xs transition hover:border-slate-400/30"
          >
            <span className="inline-flex items-center gap-2 font-medium text-slate-200">
              {showLegacyOpenJarvis ? (
                <ChevronDown className="h-4 w-4 text-slate-400" />
              ) : (
                <ChevronRight className="h-4 w-4 text-slate-400" />
              )}
              Legacy OpenJarvis Rollback
              <Badge variant="muted">{catalog?.openjarvis_status ?? "disabled"}</Badge>
            </span>
            <span className="font-mono text-[11px] text-slate-400">
              {showLegacyOpenJarvis ? "Hide" : "Show"} blueprints, invoke &amp; traces
            </span>
          </button>
        ) : null}

        {showLegacyOpenJarvis || catalog?.openjarvis_status === "ok" ? (
          <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {agents.map((agent) => {
          const isLive = Boolean(agent.metadata?.live);
          const tier = String(agent.metadata?.preferred_tier ?? "standard");
          const isSelected = selectedId === agent.id;
          return (
            <SpotlightCard
              key={agent.id}
              theme="dark"
              spotlightColor="rgba(56, 189, 248, 0.14)"
              onClick={() => selectAgent(agent.id)}
              className={`cursor-pointer rounded-xl border p-4 transition ${
                isSelected
                  ? "border-sky-400/50 bg-[#0d182d]/90"
                  : "border-slate-400/15 bg-[#0b1222]/75"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-sm font-semibold text-slate-100">{agent.name}</p>
                  <p className="font-mono text-[11px] text-slate-400">{agent.id}</p>
                </div>
                <div className="flex gap-1">
                  <Badge variant={tier === "reasoning" ? "violet" : tier === "fast" ? "info" : "default"}>
                    {tier}
                  </Badge>
                  <Badge variant={isLive ? "success" : "muted"}>
                    {isLive ? agent.status : "blueprint"}
                  </Badge>
                </div>
              </div>
              {agent.description ? (
                <p className="mt-2.5 text-xs leading-relaxed text-slate-300">{agent.description}</p>
              ) : null}
              <p className="mt-3 font-mono text-[11px] text-slate-400">
                tools: {agent.tools.length > 0 ? agent.tools.join(", ") : "none"}
              </p>
            </SpotlightCard>
          );
        })}
      </div>

      <div className="grid gap-4">
        <Card>
          <CardHeader
            title={`Invoke Agent · ${selectedId}`}
            description="Requires OpenJarvis running with OPENJARVIS_ENABLED=true and operator role."
          />
          <CardBody className="space-y-3">
            {selectedAgent && selectedAgent.tools.length > 0 ? (
              <div className="space-y-2 rounded-lg border border-slate-400/10 bg-slate-950/50 p-3 text-xs">
                <p className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                  Optional Tool Policy Grants (fail-closed)
                </p>
                <div className="flex flex-wrap gap-2">
                  {selectedAgent.tools.map((tool) => {
                    const req = requestedTools.includes(tool);
                    const app = approvedTools.includes(tool);
                    return (
                      <div
                        key={tool}
                        className="flex items-center gap-1.5 rounded-md border border-slate-400/15 bg-slate-900/80 px-2 py-1"
                      >
                        <button
                          type="button"
                          onClick={() => toggleTool(tool, "requested")}
                          className={`font-mono text-[11px] ${
                            req ? "text-sky-300" : "text-slate-400 hover:text-slate-200"
                          }`}
                          title="Include in requested_tools"
                        >
                          {req ? "✓ " : "+ "}
                          {tool}
                        </button>
                        {req ? (
                          <button
                            type="button"
                            onClick={() => toggleTool(tool, "approved")}
                            className={`rounded px-1 text-[10px] ${
                              app
                                ? "bg-amber-500/20 text-amber-300"
                                : "bg-slate-800 text-slate-400 hover:text-slate-200"
                            }`}
                            title="Explicitly pre-approve gated tool"
                          >
                            {app ? "approved" : "approve?"}
                          </button>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}

            <form onSubmit={handleRun} className="flex gap-2">
              <Input
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                placeholder={`Send a message to ${selectedId}...`}
                disabled={!online || sending}
              />
              <Button type="submit" disabled={!online || sending || !message.trim()}>
                <Send className="h-3.5 w-3.5" /> {sending ? "Running..." : "Send"}
              </Button>
              {sending ? (
                <Button type="button" variant="danger" onClick={() => void handleInterrupt()}>
                  <Square className="h-3 w-3" /> Stop
                </Button>
              ) : null}
            </form>
            {sendError ? <p className="text-xs text-rose-300">{sendError}</p> : null}
            {reply ? (
              <pre className="max-h-64 overflow-auto rounded-lg border border-slate-400/15 bg-slate-950/80 p-3 font-mono text-xs text-slate-200">
                {reply}
              </pre>
            ) : null}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Recent Execution Traces"
          description="Proxied from OpenJarvis /v1/traces. Click a trace to inspect full steps."
        />
        <CardBody>
          {traces.length === 0 ? (
            <p className="text-xs text-slate-400">
              {tracesRes?.detail ?? "No traces recorded yet."}
            </p>
          ) : (
            <div className="divide-y divide-slate-400/10 text-xs">
              {traces.map((t) => {
                const open = expandedTrace === t.trace_id;
                return (
                  <div key={t.trace_id} className="py-2">
                    <button
                      type="button"
                      onClick={() => void toggleTrace(t.trace_id)}
                      className="flex w-full items-center justify-between gap-3 text-left transition hover:text-slate-100"
                    >
                      <span className="inline-flex items-center gap-1.5 font-mono text-slate-200">
                        {open ? (
                          <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
                        )}
                        {t.trace_id}
                      </span>
                      <span className="text-slate-400">{t.agent_id ?? "—"}</span>
                      <span className="font-mono text-slate-400">
                        {t.duration_ms != null ? `${t.duration_ms} ms` : "—"}
                      </span>
                      <Badge variant={t.status === "ok" ? "success" : "muted"}>{t.status}</Badge>
                    </button>
                    {open ? (
                      <pre className="mt-2 max-h-60 overflow-auto rounded-lg border border-slate-400/15 bg-slate-950/85 p-2.5 font-mono text-[11px] text-slate-300">
                        {traceLoading === t.trace_id
                          ? "Loading trace details..."
                          : JSON.stringify(traceDetails[t.trace_id] ?? t, null, 2)}
                      </pre>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </CardBody>
      </Card>
          </div>
        ) : null}
      </div>

      {engineeringAgents.length > 0 ? (
        <div className="space-y-3">
          <h2 className="text-sm font-semibold text-slate-100">
            DevOS Specialist Engineering Catalog
          </h2>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {engineeringAgents.map((agent) => (
              <Card key={agent.id}>
                <CardHeader
                  title={agent.name}
                  description={agent.role}
                  action={
                    <Badge variant={agent.can_modify_files ? "warning" : "muted"}>
                      {agent.can_modify_files ? "writes" : "read-only"}
                    </Badge>
                  }
                />
                <CardBody className="space-y-1.5 text-xs text-slate-400">
                  <p>
                    <span className="text-slate-300">Tier:</span>{" "}
                    <span className="font-mono">{agent.preferred_model_tier}</span>
                  </p>
                  <p>
                    <span className="text-slate-300">Tools:</span> {agent.tools.join(", ")}
                  </p>
                </CardBody>
              </Card>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
