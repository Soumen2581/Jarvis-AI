import Link from "next/link";
import { Shell } from "@/components/layout/shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type ExecutionSession, type Project } from "@/lib/api";
import { formatDate, taskStatusVariant } from "@/lib/status";

export default async function HistoryPage() {
  let executions: ExecutionSession[] = [];
  let projects: Project[] = [];
  let error: string | null = null;

  try {
    [executions, projects] = await Promise.all([
      api.executions.list(),
      api.projects.list(),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load history";
  }

  const projectName = Object.fromEntries(projects.map((p) => [p.id, p.name]));
  const finished = executions.filter((e) =>
    ["completed", "failed", "cancelled", "rejected"].includes(e.status),
  );

  return (
    <Shell
      title="Workflow History"
      description="Previous execution sessions from PostgreSQL — survives restarts."
    >
      <Card>
        <CardHeader title="Completed sessions" description={`${finished.length} finished`} />
        <CardBody className="p-0">
          {error ? <p className="p-4 text-sm text-rose-300">{error}</p> : null}
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-400/15 bg-slate-900/70 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2 font-medium">Request</th>
                <th className="px-4 py-2 font-medium">Project</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">Duration window</th>
              </tr>
            </thead>
            <tbody>
              {finished.map((session) => (
                <tr key={session.id} className="border-b border-slate-50 last:border-0">
                  <td className="px-4 py-3">
                    <Link
                      href={`/execution/${session.id}`}
                      className="font-medium text-teal-800 hover:underline"
                    >
                      {session.request_text.slice(0, 90)}
                      {session.request_text.length > 90 ? "…" : ""}
                    </Link>
                  </td>
                  <td className="px-4 py-3">
                    {projectName[session.project_id] ?? session.project_id.slice(0, 8)}
                  </td>
                  <td className="px-4 py-3">
                    <Badge variant={taskStatusVariant(session.status)}>{session.status}</Badge>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {formatDate(session.started_at)} → {formatDate(session.completed_at)}
                  </td>
                </tr>
              ))}
              {finished.length === 0 && !error ? (
                <tr>
                  <td colSpan={4} className="px-4 py-10 text-center text-slate-500">
                    No finished executions yet.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </CardBody>
      </Card>
    </Shell>
  );
}
