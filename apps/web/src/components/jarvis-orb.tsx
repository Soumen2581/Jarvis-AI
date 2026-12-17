"use client";

import dynamic from "next/dynamic";
import type { AssistantOrbState } from "@/lib/api";
import { usePageVisible, useReducedMotion } from "@/lib/use-jarvis-stream";
import DecryptedText from "@/components/reactbits/DecryptedText";
import { Badge } from "@/components/ui/badge";

const SignalOrb = dynamic(() => import("@/components/reactbits/SignalOrb"), {
  ssr: false,
  loading: () => (
    <div className="h-[180px] w-[180px] rounded-full border border-sky-400/20 bg-slate-900/60" />
  ),
});

type OrbVisual = {
  phase: "idle" | "listening" | "thinking" | "speaking";
  color: string;
  highlight: string;
  speed: number;
  intensity: number;
  label: string;
  badgeVariant: "info" | "success" | "warning" | "danger" | "violet" | "muted";
};

export const ORB_STATE_META: Record<AssistantOrbState, OrbVisual> = {
  offline: {
    phase: "idle",
    color: "#334155",
    highlight: "#64748b",
    speed: 0.15,
    intensity: 0.25,
    label: "Offline",
    badgeVariant: "muted",
  },
  initializing: {
    phase: "thinking",
    color: "#0284c7",
    highlight: "#7dd3fc",
    speed: 0.5,
    intensity: 0.55,
    label: "Initializing",
    badgeVariant: "info",
  },
  idle: {
    phase: "idle",
    color: "#0ea5e9",
    highlight: "#bae6fd",
    speed: 0.35,
    intensity: 0.65,
    label: "Standby",
    badgeVariant: "info",
  },
  listening: {
    phase: "listening",
    color: "#22d3ee",
    highlight: "#cffafe",
    speed: 0.9,
    intensity: 1.0,
    label: "Listening",
    badgeVariant: "success",
  },
  processing: {
    phase: "thinking",
    color: "#38bdf8",
    highlight: "#e0f2fe",
    speed: 0.85,
    intensity: 0.9,
    label: "Processing",
    badgeVariant: "info",
  },
  reasoning: {
    phase: "thinking",
    color: "#6366f1",
    highlight: "#c7d2fe",
    speed: 1.0,
    intensity: 1.0,
    label: "Reasoning",
    badgeVariant: "violet",
  },
  executing_tool: {
    phase: "thinking",
    color: "#06b6d4",
    highlight: "#a5f3fc",
    speed: 1.1,
    intensity: 1.0,
    label: "Executing Tool",
    badgeVariant: "warning",
  },
  speaking: {
    phase: "speaking",
    color: "#38bdf8",
    highlight: "#818cf8",
    speed: 1.0,
    intensity: 1.05,
    label: "Speaking",
    badgeVariant: "info",
  },
  interrupted: {
    phase: "idle",
    color: "#f59e0b",
    highlight: "#fde68a",
    speed: 0.4,
    intensity: 0.7,
    label: "Interrupted",
    badgeVariant: "warning",
  },
  error: {
    phase: "idle",
    color: "#f43f5e",
    highlight: "#fecdd3",
    speed: 0.35,
    intensity: 0.8,
    label: "Error",
    badgeVariant: "danger",
  },
};

const WAVE_WEIGHTS = [0.28, 0.52, 0.78, 0.45, 0.92, 1.0, 0.86, 0.56, 0.82, 0.48, 0.28];

/** GPU-composited audio waveform rendered strictly while listening/speaking or receiving mic audio. */
export function AudioWaveform({
  level,
  active,
  bars = 11,
  className = "",
}: {
  level: number;
  active: boolean;
  bars?: number;
  className?: string;
}) {
  if (!active) return null;
  const clamped = Math.max(0.18, Math.min(1, level));
  const weights = WAVE_WEIGHTS.slice(0, bars);
  return (
    <div
      className={`flex h-4 items-center gap-[3px] ${className}`}
      aria-label={`Audio level ${Math.round(Math.max(0, Math.min(1, level)) * 100)}%`}
    >
      {weights.map((weight, i) => (
        <span
          key={i}
          className="h-4 w-0.5 origin-center rounded-full bg-sky-300/85 transition-transform duration-100 will-change-transform"
          style={{ transform: `scaleY(${Math.max(0.16, clamped * weight)})` }}
        />
      ))}
    </div>
  );
}

export function JarvisOrb({
  state,
  audioLevel = 0,
  size = 188,
  detail,
  onClick,
  compact = false,
}: {
  state: AssistantOrbState;
  audioLevel?: number;
  size?: number;
  detail?: string | null;
  onClick?: () => void;
  compact?: boolean;
}) {
  const reduced = useReducedMotion();
  const visible = usePageVisible();
  const visual = ORB_STATE_META[state] ?? ORB_STATE_META.idle;
  const activeWave = state === "listening" || state === "speaking" || audioLevel > 0.02;
  const clampedLevel = Math.max(0, Math.min(1, audioLevel));

  return (
    <div className="flex flex-col items-center justify-center gap-3">
      <div
        className="relative flex items-center justify-center rounded-full"
        style={{ width: size, height: size }}
      >
        <div
          aria-hidden
          className="pointer-events-none absolute inset-3 rounded-full blur-2xl transition-colors duration-500"
          style={{ backgroundColor: visual.color, opacity: state === "offline" ? 0.08 : 0.22 }}
        />
        <SignalOrb
          state={visual.phase}
          level={activeWave ? Math.max(clampedLevel, state === "speaking" ? 0.4 : 0.2) : 0}
          size={size}
          color={visual.color}
          highlight={visual.highlight}
          speed={visual.speed}
          intensity={visual.intensity}
          followPointer={!reduced && visible && !compact}
          paused={reduced || !visible || state === "offline"}
          onClick={onClick}
          ariaLabel={`JARVIS state: ${visual.label}`}
        />
      </div>

      {!compact ? (
        <div className="flex flex-col items-center gap-1.5 text-center">
          <Badge variant={visual.badgeVariant}>
            {reduced ? (
              visual.label
            ) : (
              <DecryptedText
                key={state}
                text={visual.label}
                speed={35}
                maxIterations={8}
                sequential
                animateOn="view"
              />
            )}
          </Badge>
          {detail ? <p className="max-w-xs truncate text-xs text-slate-400">{detail}</p> : null}
          <AudioWaveform level={clampedLevel || 0.22} active={activeWave} className="mt-1" />
        </div>
      ) : null}
    </div>
  );
}
