"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bell,
  Check,
  Mic,
  RefreshCw,
  ShieldAlert,
  Square,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import {
  api,
  type AppNotification,
  type HermesApprovalItem,
  type JarvisRuntimeHealth,
  type JarvisServiceStatus,
  type OverviewStats,
} from "@/lib/api";
import {
  useJarvisStream,
  usePageVisible,
  useReducedMotion,
  type JarvisStreamEvent,
} from "@/lib/use-jarvis-stream";
import { JarvisOrb } from "@/components/jarvis-orb";
import AnimatedContent from "@/components/reactbits/AnimatedContent";
import BlurText from "@/components/reactbits/BlurText";
import CountUp from "@/components/reactbits/CountUp";
import Magnet from "@/components/reactbits/Magnet";
import SpotlightCard from "@/components/reactbits/SpotlightCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes)) return "—";
  const gib = bytes / 1024 ** 3;
  if (gib >= 1) return `${gib.toFixed(1)} GiB`;
  return `${(bytes / 1024 ** 2).toFixed(0)} MiB`;
}

function statusVariant(status: string): "success" | "warning" | "danger" | "muted" {
  if (status === "ok") return "success";
  if (status === "degraded") return "warning";
  if (status === "disabled") return "muted";
  return "danger";
}

function eventTone(name: string): string {
  if (name.includes("error") || name.includes("security_block")) return "text-rose-300";
  if (name.includes("cancelled") || name.includes("interrupted")) return "text-amber-300";
  if (name.includes("tool_") || name.includes("trace_")) return "text-violet-300";
  if (name.includes("completed") || name.includes("speaking")) return "text-emerald-300";
  return "text-sky-300";
}

function formatEventTime(ts: string): string {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function summarizeEvent(ev: JarvisStreamEvent): string | null {
  const parts: string[] = [];
  if (typeof ev.agent_id === "string" && ev.agent_id) parts.push(ev.agent_id);
  if (typeof ev.tool === "string" && ev.tool) parts.push(`tool:${ev.tool}`);
  if (typeof ev.tool_name === "string" && ev.tool_name) parts.push(`tool:${ev.tool_name}`);
  if (typeof ev.model === "string" && ev.model) parts.push(ev.model);
  if (typeof ev.status === "string" && ev.status) parts.push(ev.status);
  if (typeof ev.reason === "string" && ev.reason) parts.push(ev.reason);
  if (typeof ev.detail === "string" && ev.detail) parts.push(ev.detail);
  return parts.length > 0 ? parts.join(" · ") : null;
}

function TelemetryBar({
  percent,
  tone = "sky",
}: {
  percent: number | null | undefined;
  tone?: "sky" | "violet" | "amber" | "rose";
}) {
  if (percent == null || !Number.isFinite(percent)) return null;
  const clamped = Math.max(0, Math.min(100, percent));
  const fill =
    tone === "rose"
      ? "bg-rose-400"
      : tone === "amber"
        ? "bg-amber-400"
        : tone === "violet"
          ? "bg-indigo-400"
          : "bg-sky-400";
  return (
    <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800/90">
      <div
        className={`h-full rounded-full transition-[width] duration-500 ${fill}`}
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

export function CommandOverview({
  initialHealth,
  initialOverview,
  initialError,
}: {
  initialHealth: JarvisRuntimeHealth | null;
  initialOverview: OverviewStats | null;
  initialError: string | null;
}) {
  const router = useRouter();
  const visible = usePageVisible();
  const reduced = useReducedMotion();
  const [health, setHealth] = useState<JarvisRuntimeHealth | null>(initialHealth);
  const [overview, setOverview] = useState<OverviewStats | null>(initialOverview);
  const [error, setError] = useState<string | null>(initialError);
  const [refreshing, setRefreshing] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [interrupting, setInterrupting] = useState(false);
  const [pendingApprovals, setPendingApprovals] = useState<HermesApprovalItem[]>([]);
  const [unreadAlerts, setUnreadAlerts] = useState<AppNotification[]>([]);
  const [actionBusyId, setActionBusyId] = useState<string | null>(null);

  const { connected, orbState, setOrbState, audioLevel, detail, recentEvents } = useJarvisStream();

  const refreshContextual = useCallback(async () => {
    const [ap, notifs] = await Promise.all([
      api.jarvis.hermes.approvals("pending", 5).catch(() => null),
      api.proactive.listNotifications(true).catch(() => null),
    ]);
    if (ap) setPendingApprovals(ap.approvals);
    if (notifs) setUnreadAlerts(notifs.slice(0, 5));
  }, []);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const [h, o] = await Promise.all([
        api.jarvis.health(),
        api.overview().catch(() => null),
      ]);
      setHealth(h);
      if (o) setOverview(o);
      setOrbState(h.orb_state);
      setError(null);
      void refreshContextual();
    } catch (err) {
      setError(err instanceof Error ? err.message : "DevOS API unreachable");
      setOrbState("offline");
    } finally {
      setRefreshing(false);
    }
  }, [refreshContextual, setOrbState]);

  useEffect(() => {
    if (!visible) return;
    void refreshContextual();
  }, [visible, refreshContextual]);

  // Pause background polling when tab is hidden to conserve M4 battery/memory.
  useEffect(() => {
    if (!visible) return;
    const id = setInterval(() => {
      void refresh();
    }, 30_000);
    return () => clearInterval(id);
  }, [refresh, visible]);

  const handleInterrupt = async () => {
    setInterrupting(true);
    try {
      await api.jarvis.interrupt();
    } catch {
      // handled via stream/error state
    } finally {
      setInterrupting(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const q = prompt.trim();
    if (!q) {
      router.push("/assistant");
      return;
    }
    router.push(`/assistant?prompt=${encodeURIComponent(q)}`);
  };

  const tel = health?.telemetry;
  const services: JarvisServiceStatus[] = health?.services ?? [];
  const ollamaService = services.find((s) => s.name === "ollama");
  const installedCount =
    typeof ollamaService?.metadata?.installed_count === "number"
      ? ollamaService.metadata.installed_count
      : typeof ollamaService?.metadata?.installed_models === "number"
        ? ollamaService.metadata.installed_models
        : typeof ollamaService?.metadata?.model_count === "number"
          ? ollamaService.metadata.model_count
          : null;

  const diskPct = tel?.disk_percent ?? null;
  const diskHigh = diskPct != null && diskPct >= 90;
  const diskCritical = diskPct != null && diskPct >= 95;
  const memPct = tel?.memory_percent ?? null;
  const memTone = memPct != null && memPct >= 88 ? "amber" : "violet";

  const effectiveOrbState = !connected
    ? (health ? health.orb_state : "offline")
    : orbState === "idle" && health && (health.orb_state === "offline" || health.orb_state === "error")
      ? health.orb_state
      : orbState;

  const telemetryGrid = (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <SpotlightCard
        theme="dark"
        spotlightColor="rgba(56, 189, 248, 0.12)"
        className="rounded-xl border border-slate-400/15 bg-[#0b1222]/80 p-5"
      >
        <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">CPU</p>
        <p className="mt-1.5 font-display text-3xl tabular-nums text-slate-50">
          {tel?.cpu_percent != null ? (
            <>
              <CountUp to={tel.cpu_percent} decimals={1} duration={0.6} trigger="load" />%
            </>
          ) : (
            "Unavailable"
          )}
        </p>
        <TelemetryBar
          percent={tel?.cpu_percent}
          tone={tel?.cpu_percent != null && tel.cpu_percent >= 85 ? "amber" : "sky"}
        />
        <p className="mt-1.5 text-xs text-slate-400">
          {tel?.cpu_count ? `${tel.cpu_count} cores` : "—"}
          {tel?.load_avg_1m != null ? ` · load ${tel.load_avg_1m}` : ""}
        </p>
      </SpotlightCard>

      <SpotlightCard
        theme="dark"
        spotlightColor="rgba(129, 140, 248, 0.14)"
        className="rounded-xl border border-slate-400/15 bg-[#0b1222]/80 p-5"
      >
        <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">
          Unified Memory
        </p>
        <p className="mt-1.5 font-display text-3xl tabular-nums text-slate-50">
          {memPct != null ? (
            <>
              <CountUp to={memPct} decimals={1} duration={0.6} trigger="load" />%
            </>
          ) : (
            "Unavailable"
          )}
        </p>
        <TelemetryBar percent={memPct} tone={memTone} />
        <p className="mt-1.5 text-xs text-slate-400">
          {tel?.memory_total_bytes
            ? `${formatBytes(tel.memory_used_bytes)} / ${formatBytes(tel.memory_total_bytes)}`
            : `source: ${tel?.source ?? "offline"}`}
        </p>
        {tel?.gpu_note ? (
          <p className="mt-0.5 truncate text-[11px] text-slate-500" title={tel.gpu_note}>
            {tel.gpu_note}
          </p>
        ) : null}
      </SpotlightCard>

      <SpotlightCard
        theme="dark"
        spotlightColor={diskHigh ? "rgba(245, 158, 11, 0.16)" : "rgba(56, 189, 248, 0.12)"}
        className={`rounded-xl border bg-[#0b1222]/80 p-5 ${
          diskCritical
            ? "border-rose-500/40"
            : diskHigh
              ? "border-amber-500/35"
              : "border-slate-400/15"
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">
            Disk Free
          </p>
          {diskHigh ? (
            <span className="inline-flex items-center gap-1 font-mono text-[10px] text-amber-300">
              <AlertTriangle className="h-3 w-3" /> Low
            </span>
          ) : null}
        </div>
        <p className="mt-1.5 font-display text-3xl tabular-nums text-slate-50">
          {formatBytes(tel?.disk_free_bytes)}
        </p>
        <TelemetryBar
          percent={diskPct}
          tone={diskCritical ? "rose" : diskHigh ? "amber" : "sky"}
        />
        <p className="mt-1.5 text-xs text-slate-400">
          {diskPct != null ? `${diskPct}% used` : "—"}
          {tel?.disk_total_bytes ? ` of ${formatBytes(tel.disk_total_bytes)}` : ""}
        </p>
      </SpotlightCard>

      <SpotlightCard
        theme="dark"
        spotlightColor="rgba(129, 140, 248, 0.14)"
        className="rounded-xl border border-slate-400/15 bg-[#0b1222]/80 p-5"
      >
        <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">
          Workspace
        </p>
        <p className="mt-1.5 font-display text-3xl tabular-nums text-slate-50">
          {overview ? overview.tasks_total : "—"}
        </p>
        <p className="mt-1.5 text-xs text-slate-400">
          {overview
            ? `${overview.projects_total} projects · ${overview.memory_entries} memories`
            : "Database stats offline"}
        </p>
        {tel?.machine ? (
          <p className="mt-0.5 font-mono text-[11px] text-slate-500">
            {tel.platform} · {tel.machine}
          </p>
        ) : null}
      </SpotlightCard>
    </div>
  );

  const handleApproval = async (item: HermesApprovalItem, choice: "once" | "deny") => {
    setActionBusyId(item.id);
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
      setActionBusyId(null);
    }
  };

  const handleDismissAlert = async (id: string) => {
    setActionBusyId(id);
    try {
      await api.proactive.dismissNotification(id);
      setUnreadAlerts((prev) => prev.filter((n) => n.id !== id));
    } catch {
      void refreshContextual();
    } finally {
      setActionBusyId(null);
    }
  };

  const latestAgentEv = recentEvents.find((ev) => ev.event.startsWith("agent."));
  const activeRunEvent =
    latestAgentEv &&
    (latestAgentEv.event === "agent.started" ||
      latestAgentEv.event === "agent.reasoning" ||
      latestAgentEv.event === "agent.tool_started" ||
      latestAgentEv.event === "agent.thinking")
      ? latestAgentEv
      : null;

  const showContextualStrip =
    pendingApprovals.length > 0 || activeRunEvent !== null || unreadAlerts.length > 0;

  return (
    <div className="space-y-6">
      {/* Central Assistant Hero */}
      <SpotlightCard
        theme="dark"
        spotlightColor="rgba(56, 189, 248, 0.12)"
        className="rounded-xl border border-slate-400/15 bg-[#0a1120]/80 p-6 backdrop-blur-xl"
      >
        <div className="grid items-center gap-8 lg:grid-cols-[240px_1fr]">
          <JarvisOrb
            state={effectiveOrbState}
            audioLevel={audioLevel}
            detail={detail ?? (health?.active_model ? `Model: ${health.active_model}` : null)}
            onClick={() => router.push("/assistant")}
          />

          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={connected ? "success" : "muted"}>
                {connected ? (
                  <span className="inline-flex items-center gap-1">
                    <Wifi className="h-3 w-3" /> Stream Live
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1">
                    <WifiOff className="h-3 w-3" /> Stream Offline
                  </span>
                )}
              </Badge>
              {health?.active_runtime ? (
                <Link href="/agents">
                  <Badge variant={health.active_runtime === "hermes" ? "info" : "muted"}>
                    Runtime: {health.active_runtime}
                  </Badge>
                </Link>
              ) : null}
              {health?.active_model ? (
                <Badge variant="violet">{health.active_model}</Badge>
              ) : (
                <Badge variant="muted">No active local model</Badge>
              )}
              {installedCount !== null ? (
                <Link href="/usage">
                  <Badge variant={installedCount > 0 ? "info" : "muted"}>
                    Ollama: {installedCount} {installedCount === 1 ? "model" : "models"}
                  </Badge>
                </Link>
              ) : null}
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void refresh()}
                disabled={refreshing}
                className="ml-auto"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
                Refresh
              </Button>
            </div>

            <div>
              {reduced ? (
                <h1 className="font-display text-3xl text-slate-50">Command Center</h1>
              ) : (
                <BlurText
                  text="Command Center"
                  animateBy="words"
                  trigger="load"
                  delay={60}
                  className="font-display text-3xl text-slate-50"
                />
              )}
              <p className="mt-1.5 max-w-xl text-sm text-slate-400">
                Single control plane over DevOS, Hermes agent execution (with OpenJarvis legacy
                rollback), shared Ollama runtime, and voice. Every status below reflects live
                backend probes.
              </p>
            </div>

            {error ? (
              <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                {error}
              </p>
            ) : null}

            <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2.5">
              <Input
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Ask JARVIS or launch a task in the assistant..."
                className="min-w-[240px] flex-1"
              />
              <Magnet padding={24} magnetStrength={4} disabled={reduced}>
                <Button type="submit">
                  Open Assistant <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </Magnet>
              <Link href="/voice">
                <Button type="button" variant="secondary" title="Push-to-talk & Voice">
                  <Mic className="h-3.5 w-3.5" /> Voice
                </Button>
              </Link>
              <Button
                type="button"
                variant="danger"
                onClick={() => void handleInterrupt()}
                disabled={interrupting}
                title="Interrupt active generation"
              >
                <Square className="h-3 w-3" /> Interrupt
              </Button>
            </form>
          </div>
        </div>
      </SpotlightCard>

      {/* Contextual Attention Strip (only rendered when approvals, runs, or alerts exist) */}
      {showContextualStrip ? (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {pendingApprovals.length > 0 ? (
            <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-4 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-amber-300">
                  <ShieldAlert className="h-3.5 w-3.5" /> {pendingApprovals.length} Pending Approval
                  {pendingApprovals.length === 1 ? "" : "s"}
                </span>
                <Link href="/agents" className="font-mono text-[10px] text-amber-200 hover:underline">
                  Review all
                </Link>
              </div>
              <p className="mt-1.5 truncate font-mono text-xs text-amber-100">
                {pendingApprovals[0].tool_name ?? pendingApprovals[0].action ?? "Approval required"}
              </p>
              {pendingApprovals[0].command_preview ? (
                <p className="mt-0.5 truncate font-mono text-[11px] text-amber-200/80">
                  {pendingApprovals[0].command_preview}
                </p>
              ) : null}
              <div className="mt-2.5 flex gap-2">
                <Button
                  type="button"
                  size="sm"
                  disabled={actionBusyId === pendingApprovals[0].id}
                  onClick={() => void handleApproval(pendingApprovals[0], "once")}
                >
                  <Check className="h-3 w-3" /> Approve once
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="danger"
                  disabled={actionBusyId === pendingApprovals[0].id}
                  onClick={() => void handleApproval(pendingApprovals[0], "deny")}
                >
                  <X className="h-3 w-3" /> Deny
                </Button>
              </div>
            </div>
          ) : null}

          {activeRunEvent ? (
            <div className="rounded-xl border border-[#53DFFF]/30 bg-[#53DFFF]/10 p-4 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#53DFFF]">
                  <Activity className="h-3.5 w-3.5" /> Active Run
                </span>
                <Link href="/agents" className="font-mono text-[10px] text-[#D8F6FF] hover:underline">
                  Inspect
                </Link>
              </div>
              <p className="mt-1.5 truncate font-mono text-xs text-[#EAF6FF]">
                {activeRunEvent.event}
              </p>
              <p className="mt-0.5 truncate text-[11px] text-[#8295A8]">
                {summarizeEvent(activeRunEvent) ?? "Executing via Hermes runtime"}
              </p>
            </div>
          ) : null}

          {unreadAlerts.length > 0 ? (
            <div className="rounded-xl border border-violet-400/30 bg-violet-500/10 p-4 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-violet-300">
                  <Bell className="h-3.5 w-3.5" /> {unreadAlerts.length} Proactive Alert
                  {unreadAlerts.length === 1 ? "" : "s"}
                </span>
                <Link href="/proactive" className="font-mono text-[10px] text-violet-200 hover:underline">
                  Open
                </Link>
              </div>
              <p className="mt-1.5 truncate text-xs font-medium text-slate-100">
                {unreadAlerts[0].title}
              </p>
              <p className="mt-0.5 truncate text-[11px] text-slate-300/80">
                {unreadAlerts[0].body}
              </p>
              <div className="mt-2.5">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={actionBusyId === unreadAlerts[0].id}
                  onClick={() => void handleDismissAlert(unreadAlerts[0].id)}
                >
                  <X className="h-3 w-3" /> Dismiss
                </Button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Real System Telemetry */}
      {reduced ? (
        telemetryGrid
      ) : (
        <AnimatedContent distance={16} duration={0.45} trigger="mount">
          {telemetryGrid}
        </AnimatedContent>
      )}

      {/* Service Health + Live Event Feed */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Runtime Services"
            description="DevOS backend probes (browser never connects directly to Hermes, OpenJarvis, or Ollama)."
            action={
              <Badge variant={statusVariant(health?.status ?? "offline")}>
                {health?.status ?? "offline"}
              </Badge>
            }
          />
          <CardBody>
            {services.length === 0 ? (
              <p className="text-sm text-slate-400">No health snapshot received yet.</p>
            ) : (
              <div className="divide-y divide-slate-400/10">
                {services.map((svc) => (
                  <div
                    key={svc.name}
                    className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm"
                  >
                    <div className="min-w-0">
                      <p className="font-mono text-xs font-medium text-slate-100">{svc.name}</p>
                      {svc.detail ? (
                        <p className="truncate text-xs text-slate-400">{svc.detail}</p>
                      ) : svc.endpoint ? (
                        <p className="font-mono text-[11px] text-slate-500">{svc.endpoint}</p>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-2">
                      {svc.latency_ms != null ? (
                        <span className="font-mono text-[11px] tabular-nums text-slate-400">
                          {svc.latency_ms} ms
                        </span>
                      ) : null}
                      <Badge variant={statusVariant(svc.status)}>{svc.status}</Badge>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Live Events"
            description="Multiplexed SSE stream (/api/v1/jarvis/stream)."
            action={
              <Badge variant="muted">{recentEvents.length}</Badge>
            }
          />
          <CardBody>
            {recentEvents.length === 0 ? (
              <p className="text-xs text-slate-400">
                Listening for voice, agent, tool, and state events.
              </p>
            ) : (
              <ul className="max-h-72 space-y-2 overflow-y-auto pr-1 text-xs">
                {recentEvents.slice(0, 12).map((ev) => {
                  const summary = summarizeEvent(ev);
                  return (
                    <li
                      key={`${ev.id}-${ev.event}`}
                      className="rounded-lg border border-slate-400/10 bg-slate-950/60 px-2.5 py-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className={`font-mono text-[11px] ${eventTone(ev.event)}`}>
                          {ev.event}
                        </span>
                        <span className="font-mono text-[10px] tabular-nums text-slate-500">
                          {formatEventTime(ev.timestamp)}
                        </span>
                      </div>
                      {summary ? (
                        <p className="mt-0.5 truncate text-[11px] text-slate-400">{summary}</p>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
