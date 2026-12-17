import { Shell } from "@/components/layout/shell";
import { ModelCenter } from "@/components/model-center";
import {
  api,
  type AIStatus,
  type JarvisModelCatalog,
  type OverviewStats,
} from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function UsagePage() {
  let catalog: JarvisModelCatalog | null = null;
  let overview: OverviewStats | null = null;
  let aiStatus: AIStatus | null = null;
  let error: string | null = null;

  try {
    [catalog, overview, aiStatus] = await Promise.all([
      api.jarvis.models(),
      api.overview().catch(() => null),
      api.aiStatus().catch(() => null),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load model catalog";
  }

  return (
    <Shell
      title="Model Center & Usage"
      description="Shared Ollama models, complexity-based tier routing, and DB-backed spend accounting."
    >
      <ModelCenter
        initialCatalog={catalog}
        overview={overview}
        aiStatus={aiStatus}
        error={error}
      />
    </Shell>
  );
}
