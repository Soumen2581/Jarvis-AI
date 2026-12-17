import { Shell } from "@/components/layout/shell";
import { AssistantConsole } from "@/components/assistant-console";
import { JarvisStatusStrip } from "@/components/jarvis-status-strip";
import { api, type Project } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function AssistantPage({
  searchParams,
}: {
  searchParams?: Promise<{ prompt?: string | string[]; c?: string | string[] }>;
}) {
  let projects: Project[] = [];
  let error: string | null = null;
  const resolved = searchParams ? await searchParams : {};
  const rawPrompt = resolved?.prompt;
  const initialPrompt = Array.isArray(rawPrompt) ? rawPrompt[0] : rawPrompt;
  const rawConv = resolved?.c;
  const initialConversationId = Array.isArray(rawConv) ? rawConv[0] : rawConv;

  try {
    projects = await api.projects.list();
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load assistant";
  }

  return (
    <Shell
      title="Assistant"
      description="Unified conversational entry into DevOS — history, streaming turns, approvals, and links to existing engines. Chat text is never authorization."
    >
      <JarvisStatusStrip />
      {error ? <p className="mb-4 text-sm text-rose-300">{error}</p> : null}
      <AssistantConsole
        projects={projects}
        initialPrompt={initialPrompt}
        initialConversationId={initialConversationId}
      />
    </Shell>
  );
}
