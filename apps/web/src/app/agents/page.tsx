import { AgentCenter } from "@/components/agent-center";
import { Shell } from "@/components/layout/shell";
import {
  api,
  type AgentDefinition,
  type JarvisAgentsCatalog,
  type JarvisTracesResponse,
} from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function AgentsPage() {
  let catalog: JarvisAgentsCatalog | null = null;
  let traces: JarvisTracesResponse | null = null;
  let engineeringAgents: AgentDefinition[] = [];
  let error: string | null = null;

  try {
    [catalog, traces, engineeringAgents] = await Promise.all([
      api.jarvis.agents(),
      api.jarvis.traces(20).catch(() => null),
      api.agents.list().catch(() => []),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load agents";
  }

  return (
    <Shell
      title="Agent Center"
      description="Hermes Agent skills, scoped specialist workflows, and the DevOS engineering catalog."
    >
      <AgentCenter
        initialCatalog={catalog}
        initialTraces={traces}
        engineeringAgents={engineeringAgents}
        error={error}
      />
    </Shell>
  );
}
