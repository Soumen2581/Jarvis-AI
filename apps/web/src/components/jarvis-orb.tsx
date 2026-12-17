"use client";

import type { CSSProperties } from "react";
import dynamic from "next/dynamic";
import type { AssistantOrbState } from "@/lib/api";
import { usePageVisible, useReducedMotion } from "@/lib/use-jarvis-stream";
import DecryptedText from "@/components/reactbits/DecryptedText";
import { Badge } from "@/components/ui/badge";

const SignalOrb = dynamic(() => import("@/components/reactbits/SignalOrb"), {
  ssr: false,
  loading: () => (
    <div className="h-[72%] w-[72%] rounded-full border border-[#53DFFF]/25 bg-[#0C1420]/70" />
  ),
});

type OrbVisual = {
  phase: "idle" | "listening" | "thinking" | "speaking";
  color: string;
  highlight: string;
  ringColor: string;
  speed: number;
  intensity: number;
  orbitSeconds: number;
  label: string;
  badgeVariant: "info" | "success" | "warning" | "danger" | "violet" | "muted";
};

export const ORB_STATE_META: Record<AssistantOrbState, OrbVisual> = {
  offline: {
    phase: "idle",
    color: "#334155",
    highlight: "#64748b",
    ringColor: "rgba(130, 149, 168, 0.24)",
    speed: 0.12,
    intensity: 0.25,
    orbitSeconds: 60,
    label: "Offline",
    badgeVariant: "muted",
  },
  initializing: {
    phase: "thinking",
    color: "#2589FF",
    highlight: "#53DFFF",
    ringColor: "rgba(83, 223, 255, 0.45)",
    speed: 0.55,
    intensity: 0.6,
    orbitSeconds: 18,
    label: "Initializing",
    badgeVariant: "info",
  },
  idle: {
    phase: "idle",
    color: "#2589FF",
    highlight: "#53DFFF",
    ringColor: "rgba(83, 223, 255, 0.36)",
    speed: 0.35,
    intensity: 0.72,
    orbitSeconds: 32,
    label: "Standby",
    badgeVariant: "info",
  },
  listening: {
    phase: "listening",
    color: "#53DFFF",
    highlight: "#CFFAFE",
    ringColor: "rgba(83, 223, 255, 0.72)",
    speed: 0.95,
    intensity: 1.0,
    orbitSeconds: 14,
    label: "Listening",
    badgeVariant: "success",
  },
  processing: {
    phase: "thinking",
    color: "#2589FF",
    highlight: "#BAE6FD",
    ringColor: "rgba(37, 137, 255, 0.62)",
    speed: 0.85,
    intensity: 0.92,
    orbitSeconds: 16,
    label: "Processing",
    badgeVariant: "info",
  },
  reasoning: {
    phase: "thinking",
    color: "#9275FF",
    highlight: "#DDD6FE",
    ringColor: "rgba(146, 117, 255, 0.68)",
    speed: 1.05,
    intensity: 1.0,
    orbitSeconds: 11,
    label: "Reasoning",
    badgeVariant: "violet",
  },
  executing_tool: {
    phase: "thinking",
    color: "#06B6D4",
    highlight: "#53DFFF",
    ringColor: "rgba(83, 223, 255, 0.66)",
    speed: 1.15,
    intensity: 1.0,
    orbitSeconds: 10,
    label: "Executing",
    badgeVariant: "warning",
  },
  speaking: {
    phase: "speaking",
    color: "#53DFFF",
    highlight: "#9275FF",
    ringColor: "rgba(83, 223, 255, 0.7)",
    speed: 1.0,
    intensity: 1.05,
    orbitSeconds: 15,
    label: "Speaking",
    badgeVariant: "info",
  },
  interrupted: {
    phase: "idle",
    color: "#F59E0B",
    highlight: "#FDE68A",
    ringColor: "rgba(245, 158, 11, 0.55)",
    speed: 0.35,
    intensity: 0.7,
    orbitSeconds: 36,
    label: "Interrupted",
    badgeVariant: "warning",
  },
  error: {
    phase: "idle",
    color: "#F43F5E",
    highlight: "#FECDD3",
    ringColor: "rgba(244, 63, 94, 0.62)",
    speed: 0.3,
    intensity: 0.82,
    orbitSeconds: 40,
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
          className="h-4 w-0.5 origin-center rounded-full bg-[#53DFFF]/90 transition-transform duration-100 will-change-transform"
          style={{ transform: `scaleY(${Math.max(0.16, clamped * weight)})` }}
        />
      ))}
    </div>
  );
}

/** Three GPU-composited SVG orbital rings surrounding the energy core (zero WebGL overhead). */
function OrbitalRings({
  color,
  secondary,
  orbitSeconds,
  paused,
}: {
  color: string;
  secondary: string;
  orbitSeconds: number;
  paused: boolean;
}) {
  const pauseCls = paused ? "jarvis-paused" : "";
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0">
      {/* Outer precision hairline + degree ticks */}
      <svg
        viewBox="0 0 240 240"
        className={`jarvis-orbit-cw absolute inset-0 h-full w-full ${pauseCls}`}
        style={{ "--orbit-duration": `${orbitSeconds}s` } as CSSProperties}
      >
        <circle
          cx="120"
          cy="120"
          r="114"
          fill="none"
          stroke={color}
          strokeWidth="0.75"
          strokeDasharray="2 6"
          opacity="0.75"
        />
        <circle
          cx="120"
          cy="120"
          r="114"
          fill="none"
          stroke={secondary}
          strokeWidth="1.5"
          strokeDasharray="44 135 20 160"
          strokeLinecap="round"
          opacity="0.65"
        />
      </svg>

      {/* Middle counter-rotating segmented holographic arc */}
      <svg
        viewBox="0 0 240 240"
        className={`jarvis-orbit-ccw absolute inset-0 h-full w-full ${pauseCls}`}
        style={{ "--orbit-duration": `${Math.max(7, Math.round(orbitSeconds * 0.68))}s` } as CSSProperties}
      >
        <circle
          cx="120"
          cy="120"
          r="101"
          fill="none"
          stroke={color}
          strokeWidth="1"
          strokeDasharray="72 54 18 42 52 78"
          strokeLinecap="round"
          opacity="0.85"
        />
        <circle cx="120" cy="19" r="2.2" fill={secondary} opacity="0.9" />
        <circle cx="120" cy="221" r="1.6" fill={secondary} opacity="0.6" />
      </svg>

      {/* Inner pulsing containment ring */}
      <svg
        viewBox="0 0 240 240"
        className={`jarvis-pulse-ring absolute inset-0 h-full w-full ${pauseCls}`}
      >
        <circle
          cx="120"
          cy="120"
          r="89"
          fill="none"
          stroke={color}
          strokeWidth="0.75"
          strokeDasharray="10 8"
          opacity="0.6"
        />
      </svg>
    </div>
  );
}

export function JarvisOrb({
  state,
  audioLevel = 0,
  size = 208,
  detail,
  onClick,
  compact = false,
  showRings = true,
  hideBadge = false,
}: {
  state: AssistantOrbState;
  audioLevel?: number;
  size?: number;
  detail?: string | null;
  onClick?: () => void;
  compact?: boolean;
  showRings?: boolean;
  hideBadge?: boolean;
}) {
  const reduced = useReducedMotion();
  const visible = usePageVisible();
  const visual = ORB_STATE_META[state] ?? ORB_STATE_META.idle;
  const activeWave = state === "listening" || state === "speaking" || audioLevel > 0.02;
  const clampedLevel = Math.max(0, Math.min(1, audioLevel));
  const paused = reduced || !visible || state === "offline";
  const coreSize = !compact && showRings ? Math.round(size * 0.72) : size;

  return (
    <div className="flex flex-col items-center justify-center gap-3">
      <div
        className="relative flex items-center justify-center rounded-full"
        style={{ width: size, height: size }}
      >
        {/* Controlled radial bloom */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-4 rounded-full blur-3xl transition-colors duration-500"
          style={{
            backgroundColor: visual.color,
            opacity: state === "offline" ? 0.09 : compact ? 0.22 : 0.28,
          }}
        />

        {!compact && showRings ? (
          <OrbitalRings
            color={visual.ringColor}
            secondary={visual.highlight}
            orbitSeconds={visual.orbitSeconds}
            paused={paused}
          />
        ) : null}

        <div
          className="relative flex items-center justify-center rounded-full"
          style={{ width: coreSize, height: coreSize }}
        >
          <SignalOrb
            state={visual.phase}
            level={activeWave ? Math.max(clampedLevel, state === "speaking" ? 0.42 : 0.22) : 0}
            size={coreSize}
            color={visual.color}
            highlight={visual.highlight}
            speed={visual.speed}
            intensity={visual.intensity}
            followPointer={!reduced && visible && !compact}
            paused={paused}
            onClick={onClick}
            ariaLabel={`JARVIS state: ${visual.label}`}
          />
        </div>
      </div>

      {!compact && !hideBadge ? (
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
          {detail ? <p className="max-w-xs truncate text-xs text-[#8295A8]">{detail}</p> : null}
          <AudioWaveform level={clampedLevel || 0.22} active={activeWave} className="mt-1" />
        </div>
      ) : null}
    </div>
  );
}
