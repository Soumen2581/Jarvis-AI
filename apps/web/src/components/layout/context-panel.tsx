"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Check, PanelRightClose, PanelRightOpen, ShieldAlert, Wifi, WifiOff, X } from "lucide-react";
import { api, type AppNotification, type HermesApprovalItem } from "@/lib/api";
import { useJarvisStream, usePageVisible } from "@/lib/use-jarvis-stream";
import { JarvisOrb, ORB_STATE_META } from "@/components/jarvis-orb";
import { Badge } from "@/components/ui/badge";

export function ContextPanelToggle({
  open,
  onToggle,
}: {
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      aria-label={open ? "Hide context panel" : "Show context panel"}
      title={open ? "Hide context panel" : "Show context panel"}
      className="hidden h-8 w-8 items-center justify-center rounded-lg border border-[#8295A8]/20 bg-[#0C1420]/80 text-[#8295A8] transition hover:border-[#53DFFF]/35 hover:text-[#EAF6FF] xl:inline-flex"
    >
      {open ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
    </button>
  );
}

export function JarvisContextPanel({ open }: { open: boolean }) {
  const { connected, orbState, audioLevel, detail, recentEvents } = useJarvisStream();
  const visible = usePageVisible();
  const [filter, setFilter] = useState<"all" | "agent">("all");
  const [pendingApprovals, setPendingApprovals] = useState<HermesApprovalItem[]>([]);
  const [alerts, setAlerts] = useState<AppNotification[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);

  const refreshContextual = useCallback(async () => {
    try {
      const [apRes, notifRes] = await Promise.all([
        api.jarvis.hermes.approvals("pending", 10).catch(() => null),
        api.proactive.listNotifications(true).catch(() => null),
      ]);
      if (apRes) setPendingApprovals(apRes.approvals);
      if (notifRes) setAlerts(notifRes.slice(0, 6));
    } catch {
      // keep existing state when offline
    }
  }, []);

  const latestRelevantEventId = useMemo(() => {
    const match = recentEvents.find(
      (ev) =>
        ev.event === "agent.approval_required" ||
        ev.event.startsWith("proactive.") ||
        ev.event === "agent.completed",
    );
    return match ? `${match.id}-${match.event}` : "";
  }, [recentEvents]);

  useEffect(() => {
    if (!open || !visible) return;
    void refreshContextual();
  }, [open, visible, latestRelevantEventId, refreshContextual]);

  useEffect(() => {
    if (!open || !visible) return;
    const id = setInterval(() => void refreshContextual(), 30_000);
    return () => clearInterval(id);
  }, [open, visible, refreshContextual]);

  const handleApproval = async (item: HermesApprovalItem, choice: "once" | "deny") => {
    setBusyId(item.id);
    try {
      await api.jarvis.hermes.approve(
        item.run_id,
        choice,
        item.request_id ?? undefined,
        item.tool_name ?? undefined,
      );
      setPendingApprovals((prev) => prev.filter((a) => a.id !== item.id));
    } catch {
      void refreshContextual();
    } finally {
      setBusyId(null);
    }
  };

  const handleDismissAlert = async (id: string) => {
    setBusyId(id);
    try {
      await api.proactive.dismissNotification(id);
      setAlerts((prev) => prev.filter((n) => n.id !== id));
    } catch {
      void refreshContextual();
    } finally {
      setBusyId(null);
    }
  };

  const effectiveState = connected ? orbState : "offline";
  const meta = ORB_STATE_META[effectiveState] ?? ORB_STATE_META.idle;

  const lastAgentEvent = useMemo(
    () => recentEvents.find((ev) => ev.event.startsWith("agent.")),
    [recentEvents],
  );

  const lastModel = useMemo(() => {
    const found = recentEvents.find((ev) => typeof ev.model === "string" && ev.model.length > 0);
    return found ? String(found.model) : null;
  }, [recentEvents]);

  const visibleEvents = useMemo(
    () =>
      (filter === "agent"
        ? recentEvents.filter((ev) => ev.event.startsWith("agent."))
        : recentEvents
      ).slice(0, 10),
    [recentEvents, filter],
  );

  if (!open) return null;

  return (
    <aside
      aria-label="Contextual intelligence telemetry"
      className="sticky top-0 z-10 hidden h-screen w-72 shrink-0 flex-col border-l border-[#8295A8]/14 bg-[#05070B]/82 text-[#EAF6FF] backdrop-blur-xl xl:flex"
    >
      <div className="border-b border-[#8295A8]/12 px-4 py-4">
        <div className="flex items-center justify-between gap-2">
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-[#8295A8]">
            Live Context
          </p>
          <Badge variant={connected ? "success" : "muted"}>
            {connected ? (
              <span className="inline-flex items-center gap-1">
                <Wifi className="h-2.5 w-2.5" /> SSE
              </span>
            ) : (
              <span className="inline-flex items-center gap-1">
                <WifiOff className="h-2.5 w-2.5" /> Offline
              </span>
            )}
          </Badge>
        </div>

        <div className="mt-3 flex items-center gap-3 rounded-xl border border-[#8295A8]/14 bg-[#0C1420]/70 p-3">
          <JarvisOrb state={effectiveState} audioLevel={audioLevel} size={46} compact />
          <div className="min-w-0">
            <p className="text-xs font-medium text-[#EAF6FF]">{meta.label}</p>
            <p className="truncate text-[11px] text-[#8295A8]">
              {detail ?? (connected ? "Monitoring runtime stream" : "Stream disconnected")}
            </p>
          </div>
        </div>
      </div>

      <div className="space-y-3 border-b border-[#8295A8]/12 px-4 py-3.5 text-xs">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#8295A8]">Runtime</span>
          <span className="truncate font-mono text-[11px] uppercase text-[#53DFFF]">
            {typeof lastAgentEvent?.runtime === "string" ? lastAgentEvent.runtime : "Standby"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#8295A8]">Active Agent</span>
          <span className="truncate font-mono text-[11px] text-[#EAF6FF]">
            {typeof lastAgentEvent?.agent_id === "string" ? lastAgentEvent.agent_id : "None"}
          </span>
        </div>
        {typeof lastAgentEvent?.tool === "string" ? (
          <div className="flex items-center justify-between gap-2">
            <span className="text-[#8295A8]">Tool</span>
            <span className="truncate font-mono text-[11px] text-[#9275FF]">
              {lastAgentEvent.tool}
            </span>
          </div>
        ) : null}
        {lastAgentEvent?.event === "agent.approval_required" ? (
          <div className="flex items-center justify-between gap-2 rounded-lg border border-amber-400/35 bg-amber-500/10 px-2 py-1">
            <span className="font-mono text-[10px] uppercase text-amber-300">Approval Required</span>
            <Link href="/agents" className="font-mono text-[10px] text-amber-200 underline">
              Review
            </Link>
          </div>
        ) : null}
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#8295A8]">Last Model</span>
          <span className="truncate font-mono text-[11px] text-[#53DFFF]">
            {lastModel ?? "None"}
          </span>
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[#8295A8]">Quick Jump</span>
          <div className="flex gap-2 font-mono text-[10px]">
            <Link href="/agents" className="text-[#53DFFF] hover:underline">
              Agents
            </Link>
            <Link href="/usage" className="text-[#9275FF] hover:underline">
              Models
            </Link>
            <Link href="/mcp" className="text-[#8295A8] hover:text-[#EAF6FF]">
              MCP
            </Link>
          </div>
        </div>
      </div>

      {pendingApprovals.length > 0 || alerts.length > 0 ? (
        <div className="space-y-2.5 border-b border-[#8295A8]/12 px-4 py-3 text-xs">
          {pendingApprovals.length > 0 ? (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <p className="inline-flex items-center gap-1 font-mono text-[10px] uppercase tracking-[0.14em] text-amber-300">
                  <ShieldAlert className="h-3 w-3" /> Approvals ({pendingApprovals.length})
                </p>
                <Link href="/agents" className="font-mono text-[10px] text-[#8295A8] hover:text-[#EAF6FF]">
                  All
                </Link>
              </div>
              {pendingApprovals.slice(0, 3).map((item) => (
                <div
                  key={item.id}
                  className="rounded-lg border border-amber-400/30 bg-amber-500/10 p-2"
                >
                  <p className="truncate font-mono text-[11px] text-amber-100">
                    {item.tool_name ?? item.action ?? "Approval request"}
                  </p>
                  {item.command_preview ? (
                    <p className="mt-0.5 truncate font-mono text-[10px] text-amber-200/80">
                      {item.command_preview}
                    </p>
                  ) : null}
                  <div className="mt-1.5 flex gap-1.5">
                    <button
                      type="button"
                      disabled={busyId === item.id}
                      onClick={() => void handleApproval(item, "once")}
                      className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-emerald-500/20 px-1.5 py-1 font-mono text-[10px] text-emerald-200 transition hover:bg-emerald-500/30 disabled:opacity-50"
                    >
                      <Check className="h-2.5 w-2.5" /> Approve
                    </button>
                    <button
                      type="button"
                      disabled={busyId === item.id}
                      onClick={() => void handleApproval(item, "deny")}
                      className="inline-flex flex-1 items-center justify-center gap-1 rounded bg-rose-500/20 px-1.5 py-1 font-mono text-[10px] text-rose-200 transition hover:bg-rose-500/30 disabled:opacity-50"
                    >
                      <X className="h-2.5 w-2.5" /> Deny
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ) : null}

          {alerts.length > 0 ? (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-[#53DFFF]">
                  Alerts ({alerts.length})
                </p>
                <Link href="/proactive" className="font-mono text-[10px] text-[#8295A8] hover:text-[#EAF6FF]">
                  Open
                </Link>
              </div>
              {alerts.slice(0, 3).map((n) => (
                <div
                  key={n.id}
                  className="flex items-start justify-between gap-2 rounded-lg border border-[#8295A8]/16 bg-[#0C1420]/75 px-2 py-1.5"
                >
                  <div className="min-w-0">
                    <p className="truncate text-[11px] font-medium text-[#EAF6FF]">{n.title}</p>
                    <p className="truncate text-[10px] text-[#8295A8]">{n.body}</p>
                  </div>
                  <button
                    type="button"
                    disabled={busyId === n.id}
                    onClick={() => void handleDismissAlert(n.id)}
                    aria-label="Dismiss alert"
                    className="shrink-0 rounded p-0.5 text-[#8295A8] hover:bg-[#8295A8]/15 hover:text-[#EAF6FF]"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="flex min-h-0 flex-1 flex-col px-4 py-3.5">
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8295A8]">
            Recent Events
          </p>
          <div className="flex rounded-md border border-[#8295A8]/16 bg-[#0C1420] p-0.5 text-[10px]">
            <button
              type="button"
              onClick={() => setFilter("all")}
              className={`rounded px-1.5 py-0.5 ${
                filter === "all" ? "bg-[#53DFFF]/15 text-[#53DFFF]" : "text-[#8295A8]"
              }`}
            >
              All
            </button>
            <button
              type="button"
              onClick={() => setFilter("agent")}
              className={`rounded px-1.5 py-0.5 ${
                filter === "agent" ? "bg-[#9275FF]/15 text-[#9275FF]" : "text-[#8295A8]"
              }`}
            >
              Agent
            </button>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto pb-16">
          {visibleEvents.length === 0 ? (
            <p className="text-[11px] leading-relaxed text-[#8295A8]/80">
              Listening on <span className="font-mono">/api/v1/jarvis/stream</span>. Events appear
              here as agents, tools, or voice run.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {visibleEvents.map((ev) => (
                <li
                  key={`${ev.id}-${ev.event}`}
                  className="rounded-lg border border-[#8295A8]/12 bg-[#0C1420]/70 px-2.5 py-1.5"
                >
                  <p className="truncate font-mono text-[10px] text-[#53DFFF]">{ev.event}</p>
                  {typeof ev.agent_id === "string" || typeof ev.tool === "string" ? (
                    <p className="truncate text-[10px] text-[#8295A8]">
                      {[ev.agent_id, ev.tool].filter(Boolean).join(" · ")}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </aside>
  );
}
