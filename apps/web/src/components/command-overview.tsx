"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Mic, RefreshCw, Square, Wifi, WifiOff } from "lucide-react";
import {
  api,
  type JarvisRuntimeHealth,
  type JarvisServiceStatus,
  type OverviewStats,
} from "@/lib/api";
import { useJarvisStream } from "@/lib/use-jarvis-stream";
import { JarvisOrb } from "@/components/jarvis-orb";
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
  const [health, setHealth] = useState<JarvisRuntimeHealth | null>(initialHealth);
  const [overview, setOverview] = useState<OverviewStats | null>(initialOverview);
  const [error, setError] = useState<string | null>(initialError);
  const [refreshing, setRefreshing] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [interrupting, setInterrupting] = useState(false);

  const { connected, orbState, setOrbState, audioLevel, detail, recentEvents } = useJarvisStream(
    initialHealth?.orb_state ?? (initialHealth ? "idle" : "offline"),
  );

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
    } catch (err) {
      setError(err instanceof Error ? err.message : "DevOS API unreachable");
      setOrbState("offline");
    } finally {
      setRefreshing(false);
    }
  }, [setOrbState]);

  useEffect(() => {
    const id = setInterval(() => {
      void refresh();
    }, 30_000);
    return () => clearInterval(id);
  }, [refresh]);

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

  const effectiveOrbState = !connected
    ? (health ? health.orb_state : "offline")
    : orbState === "idle" && health && (health.orb_state === "offline" || health.orb_state === "error")
      ? health.orb_state
      : orbState;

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
              {health?.active_model ? (
                <Badge variant="violet">{health.active_model}</Badge>
              ) : (
                <Badge variant="muted">No active local model</Badge>
              )}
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
              <BlurText
                text="Command Center"
                animateBy="words"
                trigger="load"
                delay={60}
                className="font-display text-3xl text-slate-50"
              />
              <p className="mt-1.5 max-w-xl text-sm text-slate-400">
                Single control plane over DevOS, OpenJarvis orchestration, shared Ollama runtime,
                and the desktop voice adapter. All statuses below reflect live backend probes.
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
              <Magnet padding={24} magnetStrength={4}>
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

      {/* Real System Telemetry */}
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
          <p className="mt-1 text-xs text-slate-400">
            {tel?.cpu_count ? `${tel.cpu_count} cores` : "—"}
            {tel?.load_avg_1m != null ? ` · load ${tel.load_avg_1m}` : ""}
          </p>
        </SpotlightCard>

        <SpotlightCard
          theme="dark"
          spotlightColor="rgba(129, 140, 248, 0.14)"
          className="rounded-xl border border-slate-400/15 bg-[#0b1222]/80 p-5"
        >
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">Memory</p>
          <p className="mt-1.5 font-display text-3xl tabular-nums text-slate-50">
            {tel?.memory_percent != null ? (
              <>
                <CountUp to={tel.memory_percent} decimals={1} duration={0.6} trigger="load" />%
              </>
            ) : (
              "Unavailable"
            )}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            {tel?.memory_total_bytes
              ? `${formatBytes(tel.memory_used_bytes)} / ${formatBytes(tel.memory_total_bytes)}`
              : tel?.gpu_note ?? `source: ${tel?.source ?? "offline"}`}
          </p>
        </SpotlightCard>

        <SpotlightCard
          theme="dark"
          spotlightColor="rgba(56, 189, 248, 0.12)"
          className="rounded-xl border border-slate-400/15 bg-[#0b1222]/80 p-5"
        >
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">Disk Free</p>
          <p className="mt-1.5 font-display text-3xl tabular-nums text-slate-50">
            {formatBytes(tel?.disk_free_bytes)}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            {tel?.disk_percent != null ? `${tel.disk_percent}% used` : "—"}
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
          <p className="mt-1 text-xs text-slate-400">
            {overview
              ? `${overview.projects_total} projects · ${overview.memory_entries} memories`
              : "Database stats offline"}
          </p>
        </SpotlightCard>
      </div>

      {/* Service Health + Live Event Feed */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Runtime Services"
            description="DevOS backend probes (browser never connects directly to OpenJarvis or Ollama)."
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
          />
          <CardBody>
            {recentEvents.length === 0 ? (
              <p className="text-xs text-slate-400">
                Listening for voice, agent, and state events.
              </p>
            ) : (
              <ul className="space-y-2 text-xs">
                {recentEvents.slice(0, 8).map((ev) => (
                  <li
                    key={`${ev.id}-${ev.event}`}
                    className="rounded-lg border border-slate-400/10 bg-slate-950/60 px-2.5 py-1.5"
                  >
                    <span className="font-mono text-[11px] text-sky-300">{ev.event}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
