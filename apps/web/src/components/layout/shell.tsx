"use client";

import { useState } from "react";
import Link from "next/link";
import { Mic, MicOff } from "lucide-react";
import { AmbientAurora } from "@/components/ambient-aurora";
import { JarvisLogo } from "@/components/jarvis-logo";
import { ContextPanelToggle, JarvisContextPanel } from "@/components/layout/context-panel";
import { JarvisDock } from "@/components/layout/jarvis-dock";
import { Sidebar } from "@/components/layout/sidebar";
import { useWakeWord } from "@/lib/use-wake-word";

export function Shell({
  title,
  description,
  children,
  actions,
  defaultContextOpen = false,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
  defaultContextOpen?: boolean;
}) {
  const [contextOpen, setContextOpen] = useState(defaultContextOpen);
  const wake = useWakeWord();

  return (
    <div className="devos-canvas relative flex min-h-screen text-[#EAF6FF]">
      <AmbientAurora />
      <Sidebar />
      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-[#8295A8]/14 bg-[#05070B]/78 px-6 py-4 backdrop-blur-xl">
          <div className="flex items-start justify-between gap-4">
            <div className="devos-enter flex min-w-0 items-center gap-3">
              <Link href="/" className="shrink-0 lg:hidden" title="J.A.R.V.I.S. Overview">
                <JarvisLogo variant="symbol" size={30} priority />
              </Link>
              <div className="min-w-0">
                <h1 className="font-display text-2xl leading-tight text-[#EAF6FF]">{title}</h1>
                {description ? (
                  <p className="mt-1 max-w-2xl text-xs leading-relaxed text-[#8295A8] sm:text-sm">
                    {description}
                  </p>
                ) : null}
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-2 pt-0.5">
              {wake.enabled ? (
                <button
                  type="button"
                  onClick={() => void wake.toggle()}
                  title='Stop local "Hey Jarvis" wake-word listener'
                  aria-label="Stop wake-word listener"
                  className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 font-mono text-[11px] transition ${
                    wake.awaitingCommand
                      ? "border-emerald-400/45 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25"
                      : "border-[#53DFFF]/35 bg-[#53DFFF]/12 text-[#D8F6FF] hover:bg-[#53DFFF]/20"
                  }`}
                >
                  <Mic className="h-3.5 w-3.5 animate-pulse" />
                  <span className="hidden sm:inline">
                    {wake.awaitingCommand ? "Listening…" : "Hey Jarvis"}
                  </span>
                  <MicOff className="h-3 w-3 opacity-75" />
                </button>
              ) : null}
              {actions}
              <ContextPanelToggle open={contextOpen} onToggle={() => setContextOpen((v) => !v)} />
            </div>
          </div>
        </header>
        <main className="devos-enter flex-1 p-6 pb-24 [animation-delay:40ms]">{children}</main>
      </div>
      <JarvisContextPanel open={contextOpen} />
      <JarvisDock />
    </div>
  );
}
