import { Shell } from "@/components/layout/shell";
import { AssistantConsole } from "@/components/assistant-console";
import { api, type Project } from "@/lib/api";

export default async function AssistantPage() {
  let projects: Project[] = [];
  let error: string | null = null;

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
      {error ? <p className="mb-4 text-sm text-rose-600">{error}</p> : null}
      <AssistantConsole projects={projects} />
    </Shell>
  );
}
