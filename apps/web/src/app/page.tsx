import { CommandOverview } from "@/components/command-overview";
import { Shell } from "@/components/layout/shell";
import { api, type JarvisRuntimeHealth, type OverviewStats } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function HomePage() {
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
    >
      <CommandOverview
        initialHealth={health}
        initialOverview={overview}
        initialError={error}
      />
    </Shell>
  );
}
