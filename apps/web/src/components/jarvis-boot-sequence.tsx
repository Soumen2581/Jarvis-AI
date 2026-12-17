"use client";

import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useRouter, useSearchParams } from "next/navigation";
import { ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import { useReducedMotion } from "@/lib/use-jarvis-stream";
import { JarvisLogo } from "@/components/jarvis-logo";
import { JarvisOrb } from "@/components/jarvis-orb";
import { Button } from "@/components/ui/button";

const STORAGE_KEY = "jarvis.boot.completed";

type CheckStatus = "pending" | "ok" | "disabled" | "error";

type BootCheck = {
  id: string;
  label: string;
  status: CheckStatus;
  detail: string;
};

const INITIAL_CHECKS: BootCheck[] = [
  { id: "devos", label: "DEVOS CORE", status: "pending", detail: "Checking API..." },
  { id: "runtime", label: "HERMES RUNTIME", status: "pending", detail: "Probing..." },
  { id: "ollama", label: "INFERENCE RUNTIME", status: "pending", detail: "Probing Ollama..." },
  { id: "agents", label: "AGENT REGISTRY", status: "pending", detail: "Loading catalog..." },
  { id: "mcp", label: "MCP SERVICES", status: "pending", detail: "Checking registry..." },
  { id: "voice", label: "VOICE INTERFACE", status: "pending", detail: "Checking voice stack..." },
];

function greetingForHour(): string {
  const h = new Date().getHours();
  if (h < 12) return "GOOD MORNING. HOW MAY I ASSIST?";
  if (h < 18) return "GOOD AFTERNOON. HOW MAY I ASSIST?";
  return "GOOD EVENING. HOW MAY I ASSIST?";
}

function statusTag(status: CheckStatus): { text: string; cls: string } {
  if (status === "ok") return { text: "[OK]", cls: "text-emerald-400" };
  if (status === "disabled") return { text: "[--]", cls: "text-[#8295A8]" };
  if (status === "error") return { text: "[ER]", cls: "text-rose-400" };
  return { text: "[..]", cls: "text-[#53DFFF]" };
}

export function JarvisBootSequence() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const reduced = useReducedMotion();
  const forceBoot = searchParams.get("boot") === "1";

  const [open, setOpen] = useState(false);
  const [checks, setChecks] = useState<BootCheck[]>(INITIAL_CHECKS);
  const [done, setDone] = useState(false);
  const [showDiag, setShowDiag] = useState(false);
  const [running, setRunning] = useState(false);

  const runChecks = useCallback(async () => {
    setRunning(true);
    setDone(false);
    setChecks(INITIAL_CHECKS);

    const [healthRes, agentsRes, mcpRes, voiceRes, specialistsRes, skillsRes] =
      await Promise.allSettled([
        api.jarvis.health(),
        api.jarvis.agents(),
        api.jarvis.mcp(),
        api.voice.status(),
        api.jarvis.hermes.specialists(),
        api.jarvis.hermes.skills(),
      ]);

    const next: BootCheck[] = [];

    if (healthRes.status === "fulfilled") {
      const h = healthRes.value;
      const svc = (name: string) => h.services.find((s) => s.name === name);
      const useOpenJarvis = h.active_runtime === "openjarvis";
      const runtimeSvc = useOpenJarvis ? svc("openjarvis") : (svc("hermes") ?? svc("openjarvis"));
      const ollama = svc("ollama");
      const voiceDaemon = svc("voice_daemon");

      next.push({
        id: "devos",
        label: "DEVOS CORE",
        status: h.status === "offline" ? "error" : "ok",
        detail: `API reachable · overall status: ${h.status}`,
      });
      next.push({
        id: "runtime",
        label: useOpenJarvis ? "OPENJARVIS CONNECTION" : "HERMES RUNTIME",
        status:
          runtimeSvc?.status === "ok"
            ? "ok"
            : runtimeSvc?.status === "disabled"
              ? "disabled"
              : "error",
        detail: runtimeSvc?.detail ?? runtimeSvc?.endpoint ?? runtimeSvc?.status ?? "not reported",
      });
      next.push({
        id: "ollama",
        label: "INFERENCE RUNTIME",
        status:
          ollama?.status === "ok" ? "ok" : ollama?.status === "disabled" ? "disabled" : "error",
        detail: ollama?.detail ?? ollama?.endpoint ?? ollama?.status ?? "not reported",
      });

      if (!useOpenJarvis && specialistsRes.status === "fulfilled") {
        const specCount = specialistsRes.value.specialists.length;
        const skillInfo =
          skillsRes.status === "fulfilled"
            ? `${skillsRes.value.curated_count} curated skills (${skillsRes.value.count} total)`
            : "skills loaded";
        next.push({
          id: "agents",
          label: "AGENT REGISTRY",
          status: runtimeSvc?.status === "ok" ? "ok" : "error",
          detail: `${specCount} specialists · ${skillInfo} (hermes)`,
        });
      } else {
        next.push({
          id: "agents",
          label: "AGENT REGISTRY",
          status: agentsRes.status === "fulfilled" ? "ok" : "error",
          detail:
            agentsRes.status === "fulfilled"
              ? `${agentsRes.value.agents.length} registered entries (${agentsRes.value.openjarvis_status})`
              : agentsRes.reason instanceof Error
                ? agentsRes.reason.message
                : "Failed to query agents",
        });
      }

      if (mcpRes.status === "fulfilled") {
        const mcp = mcpRes.value;
        const ownerIsHermes = mcp.active_runtime === "hermes";
        const mcpState = ownerIsHermes
          ? (mcp.hermes_status ?? "offline")
          : mcp.openjarvis_status;
        const owner = ownerIsHermes ? "Hermes" : "OpenJarvis";
        const sCount = mcp.config.servers.length;
        const tCount = mcp.tools.length;
        next.push({
          id: "mcp",
          label: "MCP SERVICES",
          status: mcpState === "ok" ? "ok" : mcpState === "disabled" ? "disabled" : "error",
          detail: `${sCount} ${sCount === 1 ? "server" : "servers"} · ${tCount} ${tCount === 1 ? "tool" : "tools"} (via ${owner})`,
        });
      } else {
        next.push({
          id: "mcp",
          label: "MCP SERVICES",
          status: "error",
          detail: mcpRes.reason instanceof Error ? mcpRes.reason.message : "Failed to query MCP",
        });
      }

      if (h.flags.voice_daemon_enabled) {
        next.push({
          id: "voice",
          label: "VOICE INTERFACE",
          status: voiceDaemon?.status === "ok" ? "ok" : "error",
          detail: voiceDaemon?.detail ?? "Desktop daemon enabled",
        });
      } else if (voiceRes.status === "fulfilled" && voiceRes.value.voice_enabled) {
        const v = voiceRes.value;
        const tts = v.tts_configured ? v.tts_provider : "off";
        const stt = v.stt_configured ? v.stt_provider : "off";
        next.push({
          id: "voice",
          label: "VOICE INTERFACE",
          status: "ok",
          detail: `Push-to-talk ready · TTS: ${tts} · STT: ${stt}`,
        });
      } else {
        next.push({
          id: "voice",
          label: "VOICE INTERFACE",
          status: "disabled",
          detail: "Voice disabled; desktop daemon off by default",
        });
      }
    } else {
      const msg =
        healthRes.reason instanceof Error ? healthRes.reason.message : "DevOS API unreachable";
      next.push(
        { id: "devos", label: "DEVOS CORE", status: "error", detail: msg },
        { id: "runtime", label: "HERMES RUNTIME", status: "disabled", detail: "Skipped (API offline)" },
        { id: "ollama", label: "INFERENCE RUNTIME", status: "disabled", detail: "Skipped (API offline)" },
        { id: "agents", label: "AGENT REGISTRY", status: "disabled", detail: "Skipped (API offline)" },
        { id: "mcp", label: "MCP SERVICES", status: "disabled", detail: "Skipped (API offline)" },
        { id: "voice", label: "VOICE INTERFACE", status: "disabled", detail: "Skipped (API offline)" },
      );
    }

    setChecks(next);
    setRunning(false);
    setDone(true);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const completed = window.localStorage.getItem(STORAGE_KEY) === "1";
    if (!forceBoot && completed) return;
    const timer = window.setTimeout(() => {
      setOpen(true);
      void runChecks();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [forceBoot, runChecks]);

  const dismiss = useCallback(() => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(STORAGE_KEY, "1");
    }
    setOpen(false);
    if (forceBoot) {
      router.replace("/app", { scroll: false });
    }
  }, [forceBoot, router]);

  if (!open || typeof document === "undefined") return null;

  const hasError = checks.some((c) => c.status === "error");
  const allChecked = done && !running;

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="JARVIS System Initialization"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#05070B]/96 p-6 backdrop-blur-2xl"
    >
      <div className="jarvis-grid pointer-events-none absolute inset-0 opacity-70" aria-hidden />
      <div className="relative flex w-full max-w-xl flex-col items-center rounded-2xl border border-[#53DFFF]/22 bg-[#090E17]/92 p-7 shadow-[0_0_80px_rgba(37,137,255,0.16)] sm:p-9">
        <JarvisLogo variant="horizontal" size={30} priority className="mb-2" />
        <p className="font-mono text-[10px] uppercase tracking-[0.28em] text-[#53DFFF]/85">
          SYSTEM INITIALIZATION
        </p>

        <div className="my-5">
          <JarvisOrb
            state={running ? "initializing" : hasError ? "interrupted" : "idle"}
            size={reduced ? 124 : 156}
            showRings={!reduced}
            hideBadge
          />
        </div>

        <div className="w-full space-y-1.5 rounded-xl border border-[#8295A8]/15 bg-[#05070B]/80 p-4 font-mono text-xs">
          {checks.map((c) => {
            const tag = statusTag(c.status);
            return (
              <div key={c.id} className="space-y-0.5">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <span className={tag.cls}>{tag.text}</span>
                    <span className="text-[#EAF6FF]">{c.label}</span>
                  </div>
                  <span className="text-[11px] uppercase text-[#8295A8]">{c.status}</span>
                </div>
                {showDiag ? (
                  <p className="pl-10 text-[11px] text-[#8295A8]/85">{c.detail}</p>
                ) : null}
              </div>
            );
          })}
        </div>

        <button
          type="button"
          onClick={() => setShowDiag((v) => !v)}
          className="mt-3 inline-flex items-center gap-1 self-start font-mono text-[11px] text-[#8295A8] transition hover:text-[#EAF6FF]"
        >
          {showDiag ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          {showDiag ? "Hide diagnostics" : "Show diagnostics"}
        </button>

        {allChecked ? (
          <div className="mt-4 text-center">
            <p className="font-mono text-[11px] tracking-[0.18em] text-[#8295A8]">
              {hasError ? "AVAILABLE SYSTEMS VERIFIED (DEGRADED)." : "ALL AVAILABLE SYSTEMS VERIFIED."}
            </p>
            <p className="mt-1.5 font-display text-lg tracking-tight text-[#EAF6FF]">
              &ldquo;{greetingForHour()}&rdquo;
            </p>
          </div>
        ) : (
          <p className="mt-4 font-mono text-[11px] tracking-[0.18em] text-[#53DFFF]/80">
            RUNNING LIVE BACKEND PROBES...
          </p>
        )}

        <div className="mt-6 flex w-full flex-wrap items-center justify-end gap-2.5">
          {hasError ? (
            <Button variant="secondary" size="sm" onClick={() => void runChecks()} disabled={running}>
              <RefreshCw className={`h-3.5 w-3.5 ${running ? "animate-spin" : ""}`} />
              Retry
            </Button>
          ) : null}
          <Button variant="ghost" size="sm" onClick={dismiss}>
            Skip
          </Button>
          <Button size="sm" onClick={dismiss} disabled={running}>
            Enter Command Center
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
