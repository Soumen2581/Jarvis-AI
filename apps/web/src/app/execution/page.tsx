import Link from "next/link";
import { Shell } from "@/components/layout/shell";
import { ExecutionRequestForm } from "@/components/execution-request-form";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type ExecutionSession, type Project } from "@/lib/api";
import { formatDate, taskStatusVariant } from "@/lib/status";

export default async function ExecutionPage() {
  let projects: Project[] = [];
  let executions: ExecutionSession[] = [];
  let aiNote: string | null = null;
  let error: string | null = null;

  try {
    const [projectList, executionList, ai] = await Promise.all([
      api.projects.list(),
      api.executions.list(),
      api.aiStatus(),
    ]);
    projects = projectList;
    executions = executionList;
    if (!ai.any_configured) {
      aiNote = ai.note;
    }
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load executions";
  }

  const active = executions.filter((e) =>
    [
      "planning",
      "awaiting_approval",
      "approved",
      "running",
      "awaiting_change_review",
    ].includes(e.status),
  );

  return (
    <Shell
      title="Autonomous Development"
      description="Plan → isolated worktree → real agent file changes → diff/review → approve or rollback. Original repos stay untouched until an explicit integration step."
    >
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <Card>
          <CardHeader
            title="New execution"
            description="Requires a configured AI provider for planning"
          />
          <CardBody className="space-y-3">
            {aiNote ? (
              <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                {aiNote}
              </p>
            ) : null}
            <ExecutionRequestForm projects={projects} />
          </CardBody>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Active sessions" description="Real persisted orchestration state" />
            <CardBody className="p-0">
              {error ? <p className="p-4 text-sm text-rose-300">{error}</p> : null}
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-400/15 bg-slate-900/70 text-[11px] uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2 font-medium">Request</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 font-medium">Mode</th>
                    <th className="px-4 py-2 font-medium">Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {active.map((session) => (
                    <tr key={session.id} className="border-b border-slate-50 last:border-0">
                      <td className="px-4 py-3">
                        <Link
                          href={`/execution/${session.id}`}
                          className="font-medium text-teal-800 hover:underline"
                        >
                          {session.request_text.slice(0, 80)}
                          {session.request_text.length > 80 ? "…" : ""}
                        </Link>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={taskStatusVariant(session.status)}>{session.status}</Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs">{session.mode}</td>
                      <td className="px-4 py-3 text-xs text-slate-500">
                        {formatDate(session.updated_at)}
                      </td>
                    </tr>
                  ))}
                  {active.length === 0 && !error ? (
                    <tr>
                      <td colSpan={4} className="px-4 py-8 text-center text-slate-500">
                        No active executions.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Worker reminder" />
            <CardBody className="text-sm text-slate-400">
              <p>Agent jobs run in the background worker. Start it with:</p>
              <code className="mt-2 block rounded bg-slate-950 px-3 py-2 font-mono text-xs text-teal-200">
                cd apps/api && source .venv/bin/activate && python -m app.workers.runner
              </code>
            </CardBody>
          </Card>
        </div>
      </div>
    </Shell>
  );
}
