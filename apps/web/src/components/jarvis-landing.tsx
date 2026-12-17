"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowRight,
  Bot,
  Brain,
  Cpu,
  Database,
  Layers,
  Lock,
  Mic,
  Monitor,
  ShieldCheck,
  SlidersHorizontal,
  Workflow,
} from "lucide-react";
import type { JarvisModelCatalog, JarvisRuntimeHealth } from "@/lib/api";
import { JarvisLogo } from "@/components/jarvis-logo";
import { useReducedMotion } from "@/lib/use-jarvis-stream";
import { AmbientAurora } from "@/components/ambient-aurora";
import { JarvisOrb } from "@/components/jarvis-orb";
import AnimatedContent from "@/components/reactbits/AnimatedContent";
import BlurText from "@/components/reactbits/BlurText";
import Magnet from "@/components/reactbits/Magnet";
import SpotlightCard from "@/components/reactbits/SpotlightCard";
import TiltedCard from "@/components/reactbits/TiltedCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const PILLARS = [
  {
    num: "01",
    title: "PERCEPTION",
    copy: "Natural voice interaction via push-to-talk or an opt-in desktop voice adapter, alongside rapid keyboard command input.",
  },
  {
    num: "02",
    title: "REASONING",
    copy: "Dynamic three-tier model routing (Fast, Standard, Reasoning) paired with bounded specialist delegation inside Hermes Agent.",
  },
  {
    num: "03",
    title: "EXECUTION",
    copy: "Centralized MCP tool execution with four-level risk classification, fail-closed allow-lists, and explicit user approvals.",
  },
  {
    num: "04",
    title: "MEMORY",
    copy: "PostgreSQL-backed conversations and approved contextual memory owned strictly by the DevOS control plane.",
  },
];

function serviceBadgeVariant(status?: string): "success" | "warning" | "danger" | "muted" {
  if (status === "ok") return "success";
  if (status === "degraded") return "warning";
  if (status === "disabled" || !status) return "muted";
  return "danger";
}

function formatGiB(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes)) return "—";
  return `${(bytes / 1024 ** 3).toFixed(1)} GiB`;
}

/** Pure CSS/SVG orbital emblem for the final CTA so the page keeps strictly 1 WebGL orb. */
function HolographicEmblem({ reduced }: { reduced: boolean }) {
  const pause = reduced ? "jarvis-paused" : "";
  return (
    <div className="relative flex h-28 w-28 items-center justify-center" aria-hidden>
      <div className="absolute inset-2 rounded-full bg-[#53DFFF]/18 blur-2xl" />
      <svg viewBox="0 0 120 120" className={`jarvis-orbit-cw absolute inset-0 h-full w-full ${pause}`}>
        <circle
          cx="60"
          cy="60"
          r="54"
          fill="none"
          stroke="rgba(83,223,255,0.45)"
          strokeWidth="1"
          strokeDasharray="24 18 8 24"
          strokeLinecap="round"
        />
      </svg>
      <svg
        viewBox="0 0 120 120"
        className={`jarvis-orbit-ccw absolute inset-0 h-full w-full ${pause}`}
      >
        <circle
          cx="60"
          cy="60"
          r="42"
          fill="none"
          stroke="rgba(146,117,255,0.55)"
          strokeWidth="1"
          strokeDasharray="12 10"
        />
      </svg>
      <JarvisLogo variant="symbol" size={58} className="relative z-10" />
    </div>
  );
}

export function JarvisLanding({
  initialHealth,
  initialModels,
}: {
  initialHealth: JarvisRuntimeHealth | null;
  initialModels: JarvisModelCatalog | null;
}) {
  const reduced = useReducedMotion();
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const svc = (name: string) => initialHealth?.services.find((s) => s.name === name);
  const devosSvc = svc("devos_api");
  const hermesSvc = svc("hermes");
  const ojSvc = svc("openjarvis");
  const useOpenJarvis = initialHealth?.active_runtime === "openjarvis";
  const agentSvc = useOpenJarvis ? ojSvc : (hermesSvc ?? ojSvc);
  const agentLabel = useOpenJarvis ? "OpenJarvis" : "Hermes";
  const ollamaSvc = svc("ollama");
  const voiceSvc = svc("voice_daemon");
  const apiOnline = Boolean(initialHealth && devosSvc?.status === "ok");

  const archLayers = [
    {
      label: "USER INPUT",
      sub: "Web Command Center · Keyboard · Optional Voice Adapter",
      status: apiOnline ? "ready" : "client",
      variant: (apiOnline ? "info" : "muted") as "info" | "muted",
    },
    {
      label: "DEVOS CONTROL PLANE",
      sub: "FastAPI (:8100) · Auth · Approvals · PostgreSQL · Memory · Policy",
      status: devosSvc?.status ?? "offline",
      variant: serviceBadgeVariant(devosSvc?.status),
    },
    {
      label: useOpenJarvis ? "OPENJARVIS AGENT ENGINE" : "HERMES AGENT ENGINE",
      sub: useOpenJarvis
        ? "Intelligence Plane (:8000) · Multi-Agent Registry · Traces · Central MCP"
        : "Autonomous Runtime (:8642) · Curated Skills · Bounded Delegation · MCP",
      status: agentSvc?.status ?? "disabled",
      variant: serviceBadgeVariant(agentSvc?.status),
    },
    {
      label: "OLLAMA RUNTIME",
      sub: "Single Shared Daemon (127.0.0.1:11434) · Unified Memory Residency",
      status: ollamaSvc?.status ?? "offline",
      variant: serviceBadgeVariant(ollamaSvc?.status),
    },
    {
      label: "LOCAL MODELS & TOOLS",
      sub:
        initialModels && initialModels.models.length > 0
          ? `${initialModels.models.length} discovered models · Gated MCP tool schemas`
          : "Dynamic model discovery · Zero hardcoded model weights",
      status:
        initialModels && initialModels.models.length > 0
          ? `${initialModels.models.length} installed`
          : "0 installed",
      variant: (initialModels && initialModels.models.length > 0 ? "success" : "muted") as
        | "success"
        | "muted",
    },
  ];

  return (
    <div className="relative min-h-screen overflow-x-clip bg-[#05070B] text-[#EAF6FF]">
      <AmbientAurora />

      {/* Section A — Floating Navigation */}
      <header
        className={`fixed inset-x-0 top-0 z-40 transition-all duration-300 ${
          scrolled
            ? "border-b border-[#8295A8]/16 bg-[#05070B]/88 backdrop-blur-xl"
            : "border-b border-transparent bg-transparent"
        }`}
      >
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-8">
          <Link href="/" className="flex shrink-0 items-center gap-2">
            <JarvisLogo variant="horizontal" size={28} priority />
            <span
              className={`ml-0.5 h-2 w-2 shrink-0 rounded-full ${
                apiOnline ? "bg-[#53DFFF] shadow-[0_0_8px_#53DFFF]" : "bg-[#8295A8]/60"
              }`}
              title={apiOnline ? "DevOS API reachable" : "DevOS API offline"}
            />
          </Link>

          <nav
            aria-label="Landing sections"
            className="hidden items-center gap-7 text-xs font-medium tracking-wide text-[#8295A8] md:flex"
          >
            <a href="#overview" className="transition hover:text-[#EAF6FF]">
              Overview
            </a>
            <a href="#capabilities" className="transition hover:text-[#EAF6FF]">
              Capabilities
            </a>
            <a href="#architecture" className="transition hover:text-[#EAF6FF]">
              Architecture
            </a>
            <a href="#privacy" className="transition hover:text-[#EAF6FF]">
              Privacy
            </a>
          </nav>

          <div className="flex shrink-0 items-center gap-2">
            <Link href="/settings" className="hidden sm:inline-flex">
              <Button variant="ghost" size="sm" className="whitespace-nowrap">
                Sign In
              </Button>
            </Link>
            <Link href="/app">
              <Button size="sm" className="whitespace-nowrap">
                Launch JARVIS <ArrowRight className="h-3.5 w-3.5 shrink-0" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main className="relative z-10">
        {/* Section B — Cinematic Hero */}
        <section className="relative flex min-h-screen flex-col items-center justify-center px-5 pb-16 pt-28 text-center sm:px-8">
          <div className="jarvis-light-ray pointer-events-none absolute inset-x-0 top-0 h-[680px]" aria-hidden />
          <div className="jarvis-grid pointer-events-none absolute inset-0" aria-hidden />

          <div className="relative mx-auto flex max-w-4xl flex-col items-center">
            <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-[#53DFFF]/25 bg-[#0C1420]/70 px-3.5 py-1 font-mono text-[10px] uppercase tracking-[0.26em] text-[#53DFFF]">
              Personal Intelligence System
            </p>

            {reduced ? (
              <h1 className="font-display text-4xl leading-[0.98] tracking-tight text-[#EAF6FF] sm:text-6xl lg:text-7xl">
                INTELLIGENCE.
                <br />
                <span className="bg-gradient-to-r from-[#EAF6FF] via-[#53DFFF] to-[#9275FF] bg-clip-text text-transparent">
                  WITHOUT LIMITS.
                </span>
              </h1>
            ) : (
              <h1 className="font-display flex flex-col items-center text-4xl leading-[0.98] tracking-tight text-[#EAF6FF] sm:text-6xl lg:text-7xl">
                <BlurText text="INTELLIGENCE." animateBy="words" trigger="load" delay={70} />
                <span className="mt-1 bg-gradient-to-r from-[#EAF6FF] via-[#53DFFF] to-[#9275FF] bg-clip-text text-transparent">
                  WITHOUT LIMITS.
                </span>
              </h1>
            )}

            <p className="mt-5 max-w-xl text-sm leading-relaxed text-[#8295A8] sm:text-base">
              Your personal intelligence system. Local-first. Agent-powered. Always yours.
            </p>

            {/* Central Holographic Intelligence Core */}
            <div className="my-8 sm:my-10">
              <JarvisOrb
                state={apiOnline ? "idle" : "initializing"}
                size={272}
                hideBadge
                showRings
              />
            </div>

            <div className="flex flex-wrap items-center justify-center gap-3">
              <Magnet padding={28} magnetStrength={4} disabled={reduced}>
                <Link href="/app?boot=1">
                  <Button className="h-11 bg-[#53DFFF] px-6 font-display text-xs uppercase tracking-[0.14em] text-[#05070B] shadow-[0_0_32px_rgba(83,223,255,0.28)] hover:bg-[#7CE8FF]">
                    Initialize JARVIS <ArrowRight className="h-4 w-4" />
                  </Button>
                </Link>
              </Magnet>
              <a href="#overview">
                <Button
                  variant="secondary"
                  className="h-11 border-[#8295A8]/25 bg-[#0C1420]/75 px-6 font-display text-xs uppercase tracking-[0.14em] text-[#EAF6FF] hover:border-[#53DFFF]/40"
                >
                  Explore System <ArrowDown className="h-3.5 w-3.5" />
                </Button>
              </a>
            </div>
          </div>
        </section>

        {/* Section C — System Introduction */}
        <section id="overview" className="mx-auto max-w-6xl px-5 py-24 sm:px-8">
          <div className="max-w-2xl">
            <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#53DFFF]">
              Core Architecture
            </p>
            <h2 className="mt-3 font-display text-3xl text-[#EAF6FF] sm:text-5xl">
              MORE THAN AN ASSISTANT.
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-[#8295A8] sm:text-base">
              Built inside the existing DevOS control plane — unifying perception, multi-agent
              reasoning, permissioned tool execution, and persistent memory under one roof.
            </p>
          </div>

          <div className="mt-12 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {PILLARS.map((p, idx) => {
              const card = (
                <div className="jarvis-glass h-full rounded-2xl p-6 transition hover:border-[#53DFFF]/35">
                  <span className="font-mono text-xs tracking-[0.2em] text-[#53DFFF]">{p.num}</span>
                  <h3 className="mt-4 font-display text-lg tracking-wide text-[#EAF6FF]">
                    {p.title}
                  </h3>
                  <p className="mt-2.5 text-xs leading-relaxed text-[#8295A8]">{p.copy}</p>
                </div>
              );
              return reduced ? (
                <div key={p.num}>{card}</div>
              ) : (
                <AnimatedContent
                  key={p.num}
                  distance={20}
                  duration={0.5}
                  delay={idx * 0.08}
                  trigger="scroll"
                >
                  {card}
                </AnimatedContent>
              );
            })}
          </div>
        </section>

        {/* Section D — Command Center Preview (Honest Live / Labeled Preview) */}
        <section className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
          <div className="jarvis-glass-elevated overflow-hidden rounded-2xl shadow-[0_24px_90px_rgba(0,0,0,0.55)]">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#8295A8]/16 bg-[#05070B]/80 px-5 py-3">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-[#8295A8]/40" />
                <span className="h-2.5 w-2.5 rounded-full bg-[#8295A8]/40" />
                <span className="h-2.5 w-2.5 rounded-full bg-[#8295A8]/40" />
                <span className="ml-2 font-mono text-[11px] text-[#8295A8]">
                  devos://localhost:3100/app
                </span>
              </div>
              <Badge variant={apiOnline ? "info" : "muted"}>
                {apiOnline
                  ? "Live Runtime Snapshot"
                  : "Illustrative Preview · API Offline"}
              </Badge>
            </div>

            <div className="grid gap-4 bg-[#090E17]/90 p-5 lg:grid-cols-12">
              {/* Left telemetry */}
              <div className="space-y-3 lg:col-span-4">
                <div className="rounded-xl border border-[#8295A8]/14 bg-[#0C1420]/85 p-4">
                  <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8295A8]">
                    Runtime Services
                  </p>
                  <div className="mt-3 space-y-2 text-xs">
                    {[
                      { label: "DevOS API", s: devosSvc },
                      { label: agentLabel, s: agentSvc },
                      { label: "Ollama", s: ollamaSvc },
                      { label: "Voice Daemon", s: voiceSvc },
                    ].map((row) => (
                      <div key={row.label} className="flex items-center justify-between">
                        <span className="text-[#EAF6FF]">{row.label}</span>
                        <Badge variant={serviceBadgeVariant(row.s?.status)}>
                          {row.s?.status ?? "offline"}
                        </Badge>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl border border-[#8295A8]/14 bg-[#0C1420]/85 p-4">
                  <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8295A8]">
                    Host Telemetry
                  </p>
                  {initialHealth?.telemetry ? (
                    <div className="mt-2.5 space-y-1 font-mono text-xs text-[#EAF6FF]">
                      <p>
                        CPU:{" "}
                        <span className="text-[#53DFFF]">
                          {initialHealth.telemetry.cpu_percent != null
                            ? `${initialHealth.telemetry.cpu_percent}%`
                            : "—"}
                        </span>
                      </p>
                      <p>
                        Memory:{" "}
                        <span className="text-[#9275FF]">
                          {formatGiB(initialHealth.telemetry.memory_used_bytes)} /{" "}
                          {formatGiB(initialHealth.telemetry.memory_total_bytes)}
                        </span>
                      </p>
                      <p className="text-[11px] text-[#8295A8]">
                        {initialHealth.telemetry.platform} · {initialHealth.telemetry.machine}
                      </p>
                    </div>
                  ) : (
                    <p className="mt-2 text-xs text-[#8295A8]">
                      Start DevOS API on :8100 to stream live host metrics.
                    </p>
                  )}
                </div>
              </div>

              {/* Center command preview */}
              <div className="flex flex-col items-center justify-between rounded-xl border border-[#53DFFF]/18 bg-[#05070B]/85 p-6 text-center lg:col-span-4">
                <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-[#53DFFF]">
                  Central Core
                </p>
                <div className="my-4">
                  <HolographicEmblem reduced={reduced} />
                </div>
                <div className="space-y-1.5">
                  <p className="font-display text-sm text-[#EAF6FF]">
                    State: {initialHealth?.orb_state ?? "offline"}
                  </p>
                  <p className="font-mono text-[11px] text-[#8295A8]">
                    {initialHealth?.active_model ?? "No active local model"}
                  </p>
                  <div className="pt-2">
                    <Link href="/app">
                      <Button size="sm" variant="secondary">
                        Open Live Command Center <ArrowRight className="h-3.5 w-3.5" />
                      </Button>
                    </Link>
                  </div>
                </div>
              </div>

              {/* Right routing tiers */}
              <div className="space-y-3 lg:col-span-4">
                <div className="rounded-xl border border-[#8295A8]/14 bg-[#0C1420]/85 p-4">
                  <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8295A8]">
                    Routing Tiers
                  </p>
                  <div className="mt-3 space-y-2 font-mono text-xs">
                    {(["fast", "standard", "reasoning"] as const).map((tier) => (
                      <div
                        key={tier}
                        className="flex items-center justify-between rounded-lg border border-[#8295A8]/12 bg-[#05070B]/70 px-3 py-2"
                      >
                        <span className="uppercase text-[#8295A8]">{tier}</span>
                        <span className="truncate text-[#EAF6FF]">
                          {initialModels?.resolved_tiers?.[tier] ?? "auto / unassigned"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl border border-[#8295A8]/14 bg-[#0C1420]/85 p-4">
                  <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8295A8]">
                    Agent Roster
                  </p>
                  <p className="mt-2 text-xs leading-relaxed text-[#8295A8]">
                    7 custom JARVIS agents (Assistant, Orchestrator, Reasoning, Research, Coding,
                    System, Memory) plus 13 DevOS engineering specialists.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Section E — Asymmetric Capabilities Bento */}
        <section id="capabilities" className="mx-auto max-w-6xl px-5 py-24 sm:px-8">
          <div className="max-w-2xl">
            <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#53DFFF]">
              Capabilities
            </p>
            <h2 className="mt-3 font-display text-3xl text-[#EAF6FF] sm:text-5xl">
              ENGINEERED FOR REAL WORK.
            </h2>
          </div>

          <div className="mt-12 grid gap-4 md:grid-cols-12">
            {/* Large feature — TiltedCard */}
            <div className="min-h-[260px] md:col-span-7">
              <TiltedCard
                containerHeight={268}
                containerWidth="100%"
                imageHeight="100%"
                imageWidth="100%"
                rotateAmplitude={reduced ? 0 : 6}
                scaleOnHover={reduced ? 1 : 1.01}
                showTooltip={false}
                displayOverlayContent={false}
                glare={reduced ? 0 : 0.14}
                glareColor="#53DFFF"
                radius={16}
                className="h-full min-h-[268px]"
              >
                <div className="jarvis-glass flex h-full flex-col justify-between rounded-2xl p-7">
                  <div>
                    <Bot className="h-6 w-6 text-[#53DFFF]" />
                    <h3 className="mt-4 font-display text-2xl text-[#EAF6FF]">
                      Multi-Agent Orchestration
                    </h3>
                    <p className="mt-2 max-w-lg text-sm leading-relaxed text-[#8295A8]">
                      Run curated skills and scoped specialist workflows via Hermes Agent. Inspect live
                      run events relayed over SSE, trace every step, interrupt active runs, and enforce
                      per-agent approval policies from DevOS.
                    </p>
                  </div>
                  <div className="mt-6 flex flex-wrap gap-1.5 font-mono text-[11px]">
                    {["orchestrator", "assistant", "reasoning", "research", "coding", "system", "memory"].map(
                      (a) => (
                        <span
                          key={a}
                          className="rounded-md border border-[#53DFFF]/20 bg-[#53DFFF]/8 px-2 py-0.5 text-[#53DFFF]"
                        >
                          {a}
                        </span>
                      ),
                    )}
                  </div>
                </div>
              </TiltedCard>
            </div>

            <div className="md:col-span-5">
              <SpotlightCard
                theme="dark"
                spotlightColor="rgba(146, 117, 255, 0.18)"
                className="jarvis-glass flex h-full flex-col justify-between rounded-2xl p-7"
              >
                <div>
                  <Cpu className="h-6 w-6 text-[#9275FF]" />
                  <h3 className="mt-4 font-display text-xl text-[#EAF6FF]">
                    Single Shared Local Inference
                  </h3>
                  <p className="mt-2 text-xs leading-relaxed text-[#8295A8]">
                    One Ollama daemon on <span className="font-mono">127.0.0.1:11434</span>. No
                    duplicate model downloads or competing runtimes — tuned for single-model
                    residency on 16 GB Apple Silicon.
                  </p>
                </div>
                <p className="mt-6 font-mono text-[11px] text-[#9275FF]">
                  OLLAMA_MAX_LOADED_MODELS=1
                </p>
              </SpotlightCard>
            </div>

            <div className="md:col-span-4">
              <SpotlightCard
                theme="dark"
                spotlightColor="rgba(83, 223, 255, 0.14)"
                className="jarvis-glass h-full rounded-2xl p-6"
              >
                <Mic className="h-5 w-5 text-[#53DFFF]" />
                <h3 className="mt-3 font-display text-lg text-[#EAF6FF]">Voice Intelligence</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#8295A8]">
                  Push-to-talk REST endpoint plus optional <span className="font-mono">isair/jarvis</span>{" "}
                  desktop adapter (disabled by default; wake-word opt-in).
                </p>
              </SpotlightCard>
            </div>

            <div className="md:col-span-4">
              <SpotlightCard
                theme="dark"
                spotlightColor="rgba(83, 223, 255, 0.14)"
                className="jarvis-glass h-full rounded-2xl p-6"
              >
                <Workflow className="h-5 w-5 text-[#53DFFF]" />
                <h3 className="mt-3 font-display text-lg text-[#EAF6FF]">Centralized MCP Tools</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#8295A8]">
                  Hermes connects through a centralized DevOS MCP bridge. DevOS classifies tools as read-only,
                  reversible, external, or destructive.
                </p>
              </SpotlightCard>
            </div>

            <div className="md:col-span-4">
              <SpotlightCard
                theme="dark"
                spotlightColor="rgba(146, 117, 255, 0.16)"
                className="jarvis-glass h-full rounded-2xl p-6"
              >
                <SlidersHorizontal className="h-5 w-5 text-[#9275FF]" />
                <h3 className="mt-3 font-display text-lg text-[#EAF6FF]">Intelligent Routing</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#8295A8]">
                  Deterministic-first complexity classifier routes prompts across Fast, Standard,
                  and Reasoning tiers with loaded-model tie-breaking.
                </p>
              </SpotlightCard>
            </div>

            <div className="md:col-span-5">
              <SpotlightCard
                theme="dark"
                spotlightColor="rgba(83, 223, 255, 0.14)"
                className="jarvis-glass h-full rounded-2xl p-6"
              >
                <Database className="h-5 w-5 text-[#53DFFF]" />
                <h3 className="mt-3 font-display text-lg text-[#EAF6FF]">Contextual Memory</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#8295A8]">
                  Agents can search approved memory and propose new entries, while approval and
                  persistence stay inside DevOS PostgreSQL.
                </p>
              </SpotlightCard>
            </div>

            <div className="md:col-span-4">
              <SpotlightCard
                theme="dark"
                spotlightColor="rgba(83, 223, 255, 0.14)"
                className="jarvis-glass h-full rounded-2xl p-6"
              >
                <Monitor className="h-5 w-5 text-[#53DFFF]" />
                <h3 className="mt-3 font-display text-lg text-[#EAF6FF]">Desktop Integration</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#8295A8]">
                  Isolated behind <span className="font-mono">DESKTOP_ACTIONS_ENABLED=false</span>{" "}
                  and explicit operator policy until you opt in.
                </p>
              </SpotlightCard>
            </div>

            <div className="md:col-span-3">
              <SpotlightCard
                theme="dark"
                spotlightColor="rgba(146, 117, 255, 0.16)"
                className="jarvis-glass h-full rounded-2xl p-6"
              >
                <Brain className="h-5 w-5 text-[#9275FF]" />
                <h3 className="mt-3 font-display text-lg text-[#EAF6FF]">Zero Direct Leaks</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#8295A8]">
                  The browser never connects directly to Hermes or Ollama.
                </p>
              </SpotlightCard>
            </div>
          </div>
        </section>

        {/* Section F — Architecture Flow */}
        <section id="architecture" className="mx-auto max-w-4xl px-5 py-24 sm:px-8">
          <div className="text-center">
            <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#53DFFF]">
              System Topology
            </p>
            <h2 className="mt-3 font-display text-3xl text-[#EAF6FF] sm:text-5xl">
              ONE UNIFIED PIPELINE.
            </h2>
            <p className="mx-auto mt-3 max-w-xl text-sm text-[#8295A8]">
              Clear separation between control plane, intelligence engine, and shared inference.
              Status pills below reflect live backend probes when DevOS API is running.
            </p>
          </div>

          <div className="mt-12 flex flex-col items-center">
            {archLayers.map((layer, i) => (
              <div key={layer.label} className="flex w-full flex-col items-center">
                <div className="jarvis-glass flex w-full flex-wrap items-center justify-between gap-3 rounded-2xl px-6 py-4 transition hover:border-[#53DFFF]/35">
                  <div className="flex items-center gap-3">
                    <Layers className="h-4 w-4 shrink-0 text-[#53DFFF]" />
                    <div>
                      <p className="font-display text-sm tracking-wide text-[#EAF6FF]">
                        {layer.label}
                      </p>
                      <p className="text-xs text-[#8295A8]">{layer.sub}</p>
                    </div>
                  </div>
                  <Badge variant={layer.variant}>{layer.status}</Badge>
                </div>
                {i < archLayers.length - 1 ? (
                  <div
                    className="h-7 w-px bg-gradient-to-b from-[#53DFFF]/60 to-[#9275FF]/50"
                    aria-hidden
                  />
                ) : null}
              </div>
            ))}
          </div>
        </section>

        {/* Section G — Privacy */}
        <section id="privacy" className="mx-auto max-w-6xl px-5 py-24 sm:px-8">
          <div className="jarvis-glass rounded-3xl p-8 sm:p-12">
            <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
              <div className="lg:col-span-6">
                <p className="font-mono text-[11px] uppercase tracking-[0.24em] text-[#53DFFF]">
                  Control & Governance
                </p>
                <h2 className="mt-3 font-display text-3xl leading-tight text-[#EAF6FF] sm:text-5xl">
                  YOUR INTELLIGENCE.
                  <br />
                  YOUR MACHINE.
                  <br />
                  YOUR CONTROL.
                </h2>
                <p className="mt-4 max-w-md text-sm leading-relaxed text-[#8295A8]">
                  Designed for loopback-first local operation. You choose which models run in
                  Ollama, which MCP servers Hermes connects to, and which sensitive actions are
                  allowed.
                </p>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 lg:col-span-6">
                {[
                  {
                    icon: Lock,
                    title: "Loopback Binding",
                    body: "DevOS API, Hermes, and Ollama default to 127.0.0.1 with strict CORS origins.",
                  },
                  {
                    icon: ShieldCheck,
                    title: "Fail-Closed Tools",
                    body: "Unknown or unapproved tools are denied by default before execution begins.",
                  },
                  {
                    icon: Cpu,
                    title: "Local Model Choice",
                    body: "Run local Ollama models with fail-closed pricing verification ($0 only when confirmed local).",
                  },
                  {
                    icon: Layers,
                    title: "Explicit Approvals",
                    body: "Chat text is never authorization. Destructive or autonomous actions require explicit approval.",
                  },
                ].map((item) => {
                  const Icon = item.icon;
                  return (
                    <div
                      key={item.title}
                      className="rounded-xl border border-[#8295A8]/14 bg-[#05070B]/75 p-5"
                    >
                      <Icon className="h-4 w-4 text-[#53DFFF]" />
                      <h3 className="mt-3 font-display text-sm text-[#EAF6FF]">{item.title}</h3>
                      <p className="mt-1.5 text-xs leading-relaxed text-[#8295A8]">{item.body}</p>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </section>

        {/* Section H — Final CTA */}
        <section className="mx-auto flex max-w-4xl flex-col items-center px-5 py-24 text-center sm:px-8">
          <JarvisLogo variant="lockup" size={148} />
          <h2 className="mt-7 font-display text-3xl text-[#EAF6FF] sm:text-5xl">
            THE FUTURE IS PERSONAL.
          </h2>
          <p className="mt-3 max-w-md text-sm text-[#8295A8]">
            Run live startup diagnostics or step directly into the DevOS · JARVIS command center.
          </p>
          <div className="mt-7 flex flex-wrap justify-center gap-3">
            <Link href="/app?boot=1">
              <Button className="h-11 bg-[#53DFFF] px-7 font-display text-xs uppercase tracking-[0.14em] text-[#05070B] shadow-[0_0_32px_rgba(83,223,255,0.28)] hover:bg-[#7CE8FF]">
                Enter JARVIS <ArrowRight className="h-4 w-4" />
              </Button>
            </Link>
            <Link href="/assistant">
              <Button variant="secondary" className="h-11 px-6">
                Open Conversations
              </Button>
            </Link>
          </div>
        </section>
      </main>

      {/* Section I — Footer */}
      <footer className="relative z-10 border-t border-[#8295A8]/14 bg-[#05070B]/90">
        <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-5 py-8 text-xs text-[#8295A8] sm:flex-row sm:px-8">
          <div className="flex items-center gap-3">
            <JarvisLogo variant="wordmark" size={20} className="opacity-90" />
            <span>·</span>
            <span className="font-mono text-[11px]">DevOS Control Plane</span>
          </div>
          <div className="flex flex-wrap items-center gap-5">
            <a href="#architecture" className="hover:text-[#EAF6FF]">
              Architecture
            </a>
            <a href="#privacy" className="hover:text-[#EAF6FF]">
              Privacy
            </a>
            <Link href="/app" className="hover:text-[#EAF6FF]">
              Command Center
            </Link>
            <Link href="/settings" className="hover:text-[#EAF6FF]">
              Settings
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
