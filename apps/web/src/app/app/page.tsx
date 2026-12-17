import { Suspense } from "react";
import Link from "next/link";
import { CommandOverview } from "@/components/command-overview";
import { JarvisBootSequence } from "@/components/jarvis-boot-sequence";
import { Shell } from "@/components/layout/shell";
import { api, type JarvisRuntimeHealth, type OverviewStats } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function CommandCenterPage() {
  let health: JarvisRuntimeHealth | null = null;
  let overview: OverviewStats | null = null;
  let error: string | null = null;

  try {
    [health, overview] = await Promise.all([
      api.jarvis.health(),
      api.overview().catch(() => null),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Unable to reach DevOS API";
  }

  return (
    <Shell
      title="JARVIS Command Center"
      description="Real-time local runtime overview, assistant state, and workspace status."
      defaultContextOpen
      actions={
        <Link
          href="/app?boot=1"
          className="rounded-lg border border-[#8295A8]/20 bg-[#0C1420]/80 px-2.5 py-1.5 font-mono text-[11px] text-[#8295A8] transition hover:border-[#53DFFF]/35 hover:text-[#EAF6FF]"
        >
          Run Diagnostics
        </Link>
      }
    >
      <Suspense fallback={null}>
        <JarvisBootSequence />
      </Suspense>
      <CommandOverview
        initialHealth={health}
        initialOverview={overview}
        initialError={error}
      />
    </Shell>
  );
}
