import { Shell } from "@/components/layout/shell";
import { MemoryForm } from "@/components/memory-form";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type MemoryEntry, type Project } from "@/lib/api";
import { formatDate } from "@/lib/status";


export default async function MemoryPage() {
  let entries: MemoryEntry[] = [];
  let projects: Project[] = [];
  let error: string | null = null;

  try {
    [entries, projects] = await Promise.all([api.memory.list(), api.projects.list()]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load memory";
  }

  const projectName = Object.fromEntries(projects.map((p) => [p.id, p.name]));

  return (
    <Shell
      title="Project Memory"
      description="Persistent decisions and conventions — avoids re-sending entire repos to models."
    >
      <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
        <Card>
          <CardHeader title="Add memory" />
          <CardBody>
            <MemoryForm projects={projects} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Entries" description={`${entries.length} stored`} />
          <CardBody className="space-y-3">
            {error ? <p className="text-sm text-rose-600">{error}</p> : null}
            {entries.map((entry) => (
              <div key={entry.id} className="rounded-md border border-slate-200 p-3">
                <div className="flex items-center gap-2">
                  <Badge variant="info">{entry.category}</Badge>
                  <span className="text-sm font-medium">{entry.title}</span>
                </div>
                <p className="mt-2 text-sm text-slate-700 whitespace-pre-wrap">{entry.content}</p>
                <p className="mt-2 text-[11px] text-slate-500">
                  {projectName[entry.project_id] ?? entry.project_id} · {formatDate(entry.created_at)}
                </p>
              </div>
            ))}
            {entries.length === 0 && !error ? (
              <p className="text-sm text-slate-500">No memory entries yet.</p>
            ) : null}
          </CardBody>
        </Card>
      </div>
    </Shell>
  );
}
