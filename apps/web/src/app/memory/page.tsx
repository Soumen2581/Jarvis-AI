import { Shell } from "@/components/layout/shell";
import { MemoryCenter } from "@/components/memory-center";
import { api, type MemoryEntry, type Project } from "@/lib/api";

export default async function MemoryPage() {
  let entries: MemoryEntry[] = [];
  let projects: Project[] = [];
  let error: string | null = null;

  try {
    [entries, projects] = await Promise.all([
      api.memory.list({ includeGlobal: true }),
      api.projects.list(),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load memory";
  }

  return (
    <Shell
      title="Memory Center"
      description="Persistent personal and project intelligence — preferences, decisions, history, and provenance."
    >
      {error ? <p className="mb-4 text-sm text-rose-600">{error}</p> : null}
      <MemoryCenter initialEntries={entries} projects={projects} />
    </Shell>
  );
}
