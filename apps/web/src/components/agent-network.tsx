"use client";

import { useMemo } from "react";
import type { JarvisAgent } from "@/lib/api";
import type { JarvisStreamEvent } from "@/lib/use-jarvis-stream";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";

type NodeState = "running" | "completed" | "failed" | "idle" | "blueprint";

function resolveAgentState(agent: JarvisAgent, events: JarvisStreamEvent[]): NodeState {
  const latest = events.find((ev) => ev.agent_id === agent.id);
  if (latest) {
    if (
      latest.event === "agent.started" ||
      latest.event === "agent.inference_started" ||
      latest.event === "agent.tool_started"
    ) {
      return "running";
    }
    if (latest.event === "agent.error" || latest.event === "agent.security_block") {
      return "failed";
    }
    if (latest.event === "agent.completed") {
      return "completed";
    }
  }
  if (!agent.metadata?.live) return "blueprint";
  return "idle";
}

function stateStyle(state: NodeState): {
  dot: string;
  ring: string;
  label: string;
  badge: "success" | "info" | "danger" | "muted" | "violet";
} {
  if (state === "running") {
    return {
      dot: "bg-[#53DFFF] shadow-[0_0_10px_#53DFFF]",
      ring: "border-[#53DFFF]/55 bg-[#53DFFF]/10",
      label: "running",
      badge: "info",
    };
  }
  if (state === "completed") {
    return {
      dot: "bg-emerald-400",
      ring: "border-emerald-400/35 bg-emerald-500/8",
      label: "completed",
      badge: "success",
    };
  }
  if (state === "failed") {
    return {
      dot: "bg-rose-400",
      ring: "border-rose-400/45 bg-rose-500/10",
      label: "failed",
      badge: "danger",
    };
  }
  if (state === "idle") {
    return {
      dot: "bg-[#2589FF]",
      ring: "border-[#8295A8]/25 bg-[#0C1420]/90",
      label: "idle",
      badge: "violet",
    };
  }
  return {
    dot: "bg-[#8295A8]/60",
    ring: "border-[#8295A8]/16 bg-[#090E17]/80",
    label: "blueprint",
    badge: "muted",
  };
}

export function AgentNetwork({
  agents,
  events,
  selectedId,
  openjarvisOnline,
  activeRuntime,
  onSelect,
}: {
  agents: JarvisAgent[];
  events: JarvisStreamEvent[];
  selectedId: string;
  openjarvisOnline: boolean;
  activeRuntime?: string;
  onSelect: (id: string) => void;
}) {
  const { orchestrator, specialists } = useMemo(() => {
    const orch = agents.find((a) => a.id === "orchestrator_agent") ?? null;
    const rest = agents.filter((a) => a.id !== "orchestrator_agent");
    return { orchestrator: orch, specialists: rest };
  }, [agents]);

  if (agents.length === 0) return null;

  const isHermes = activeRuntime === "hermes";
  const runtimeLabel = isHermes
    ? "Hermes Agent Runtime"
    : activeRuntime === "openjarvis"
      ? "OpenJarvis (Legacy)"
      : "Agent Runtime (Standby)";
  const orchState = orchestrator ? resolveAgentState(orchestrator, events) : "blueprint";
  const orchStyle = stateStyle(orchState);

  return (
    <Card>
      <CardHeader
        title="Agent Topology"
        description={`Interactive view of DevOS → ${runtimeLabel} → Specialists → MCP Hub. Click any node to inspect.`}
        action={
          <Badge variant={openjarvisOnline ? "success" : "muted"}>
            {openjarvisOnline ? `${isHermes ? "Hermes" : "Legacy"} Live` : "Blueprint View"}
          </Badge>
        }
      />
      <CardBody>
        <div className="relative overflow-x-auto rounded-xl border border-[#8295A8]/12 bg-[#05070B]/85 p-5">
          <div className="jarvis-grid pointer-events-none absolute inset-0 opacity-60" aria-hidden />

          <div className="relative flex min-w-[640px] flex-col items-center gap-4">
            {/* Control Plane Root */}
            <div className="rounded-lg border border-[#53DFFF]/30 bg-[#0C1420]/90 px-4 py-2 text-center">
              <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-[#53DFFF]">
                DevOS Control Plane
              </p>
              <p className="text-[11px] text-[#8295A8]">Auth · Policy · Approvals · Memory</p>
            </div>

            <div className="h-5 w-px bg-gradient-to-b from-[#53DFFF]/60 to-[#9275FF]/60" aria-hidden />

            {/* Orchestrator Node */}
            {orchestrator ? (
              <button
                type="button"
                onClick={() => onSelect(orchestrator.id)}
                className={`flex min-w-[230px] items-center justify-between gap-3 rounded-xl border px-4 py-2.5 text-left transition hover:border-[#53DFFF]/50 ${
                  selectedId === orchestrator.id
                    ? "border-[#53DFFF]/70 bg-[#111D2B] shadow-[0_0_24px_rgba(83,223,255,0.16)]"
                    : orchStyle.ring
                }`}
              >
                <div className="flex items-center gap-2.5">
                  <span className={`h-2.5 w-2.5 rounded-full ${orchStyle.dot}`} />
                  <div>
                    <p className="text-xs font-semibold text-[#EAF6FF]">{orchestrator.name}</p>
                    <p className="font-mono text-[10px] text-[#8295A8]">{orchestrator.id}</p>
                  </div>
                </div>
                <Badge variant={orchStyle.badge}>{orchStyle.label}</Badge>
              </button>
            ) : null}

            {/* Connector fan */}
            <div className="relative h-6 w-full max-w-4xl" aria-hidden>
              <div className="absolute left-1/2 top-0 h-3 w-px -translate-x-1/2 bg-[#9275FF]/50" />
              <div className="absolute left-[10%] right-[10%] top-3 h-px bg-gradient-to-r from-transparent via-[#53DFFF]/45 to-transparent" />
              <div className="absolute bottom-0 left-[12%] h-3 w-px bg-[#53DFFF]/35" />
              <div className="absolute bottom-0 left-[50%] h-3 w-px bg-[#53DFFF]/35" />
              <div className="absolute bottom-0 right-[12%] h-3 w-px bg-[#53DFFF]/35" />
            </div>

            {/* Specialist Agents */}
            <div className="grid w-full max-w-4xl grid-cols-3 gap-2.5 lg:grid-cols-6">
              {specialists.map((agent) => {
                const st = resolveAgentState(agent, events);
                const sty = stateStyle(st);
                const selected = selectedId === agent.id;
                return (
                  <button
                    key={agent.id}
                    type="button"
                    onClick={() => onSelect(agent.id)}
                    className={`flex flex-col items-start gap-1.5 rounded-xl border p-2.5 text-left transition hover:border-[#53DFFF]/50 ${
                      selected
                        ? "border-[#53DFFF]/70 bg-[#111D2B] shadow-[0_0_18px_rgba(83,223,255,0.14)]"
                        : sty.ring
                    }`}
                  >
                    <div className="flex w-full items-center justify-between gap-1">
                      <span className={`h-2 w-2 rounded-full ${sty.dot}`} />
                      <span className="font-mono text-[9px] uppercase text-[#8295A8]">
                        {sty.label}
                      </span>
                    </div>
                    <p className="line-clamp-1 text-[11px] font-semibold text-[#EAF6FF]">
                      {agent.name.replace(" Agent", "")}
                    </p>
                    <p className="font-mono text-[9px] text-[#8295A8]">
                      {agent.tools.length} {agent.tools.length === 1 ? "tool" : "tools"}
                    </p>
                  </button>
                );
              })}
            </div>

            <div className="h-5 w-px bg-gradient-to-b from-[#53DFFF]/45 to-[#8295A8]/40" aria-hidden />

            {/* MCP Hub */}
            <div className="rounded-lg border border-[#8295A8]/22 bg-[#0C1420]/85 px-4 py-2 text-center">
              <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-[#9275FF]">
                {isHermes ? "Hermes MCP Hub & Ollama" : "MCP Hub & Shared Ollama"}
              </p>
              <p className="text-[11px] text-[#8295A8]">
                Single tool owner · Single shared inference daemon
              </p>
            </div>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}
