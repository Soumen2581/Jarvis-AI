"use client";

import { useState } from "react";
import Link from "next/link";
import { Bot, Cpu, Mic, Square } from "lucide-react";
import { api } from "@/lib/api";
import { useJarvisStream } from "@/lib/use-jarvis-stream";
import { AudioWaveform, JarvisOrb, ORB_STATE_META } from "@/components/jarvis-orb";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export function JarvisStatusStrip() {
  const { connected, orbState, audioLevel, detail } = useJarvisStream();
  const [busy, setBusy] = useState(false);

  const effectiveState = connected ? orbState : "offline";
  const meta = ORB_STATE_META[effectiveState] ?? ORB_STATE_META.idle;
  const activeWave =
    effectiveState === "listening" || effectiveState === "speaking" || audioLevel > 0.02;

  const interrupt = async () => {
    setBusy(true);
    try {
      await api.jarvis.interrupt();
    } catch {
      // handled via stream/error state
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-400/15 bg-[#0a1120]/80 px-4 py-2.5 backdrop-blur-md">
      <div className="flex min-w-0 items-center gap-3">
        <JarvisOrb state={effectiveState} audioLevel={audioLevel} size={42} compact />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={meta.badgeVariant}>{meta.label}</Badge>
            <Badge variant={connected ? "success" : "muted"}>
              {connected ? "SSE Live" : "Disconnected"}
            </Badge>
            <AudioWaveform level={audioLevel || 0.22} active={activeWave} bars={7} />
          </div>
          {detail ? <p className="mt-0.5 truncate text-xs text-slate-400">{detail}</p> : null}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Link href="/agents">
          <Button variant="ghost" size="sm">
            <Bot className="h-3.5 w-3.5" /> Agents
          </Button>
        </Link>
        <Link href="/usage">
          <Button variant="ghost" size="sm">
            <Cpu className="h-3.5 w-3.5" /> Models
          </Button>
        </Link>
        <Link href="/voice">
          <Button variant="secondary" size="sm">
            <Mic className="h-3.5 w-3.5" /> Voice
          </Button>
        </Link>
        <Button variant="danger" size="sm" onClick={() => void interrupt()} disabled={busy}>
          <Square className="h-3 w-3" /> Stop
        </Button>
      </div>
    </div>
  );
}
