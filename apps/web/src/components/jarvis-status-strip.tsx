"use client";

import { useState } from "react";
import Link from "next/link";
import { Mic, Square } from "lucide-react";
import { api } from "@/lib/api";
import { useJarvisStream } from "@/lib/use-jarvis-stream";
import { JarvisOrb } from "@/components/jarvis-orb";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export function JarvisStatusStrip() {
  const { connected, orbState, audioLevel, detail } = useJarvisStream("idle");
  const [busy, setBusy] = useState(false);

  const interrupt = async () => {
    setBusy(true);
    try {
      await api.jarvis.interrupt();
    } catch {
      // ignore
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-400/15 bg-[#0a1120]/80 px-4 py-2.5 backdrop-blur-md">
      <div className="flex items-center gap-3">
        <JarvisOrb state={connected ? orbState : "offline"} audioLevel={audioLevel} size={44} compact />
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs uppercase tracking-wider text-slate-200">
              {connected ? orbState : "offline"}
            </span>
            <Badge variant={connected ? "success" : "muted"}>
              {connected ? "SSE Live" : "Disconnected"}
            </Badge>
          </div>
          {detail ? <p className="text-xs text-slate-400">{detail}</p> : null}
        </div>
      </div>
      <div className="flex items-center gap-2">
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
