import Link from "next/link";
import { Shell } from "@/components/layout/shell";
import { StatCard } from "@/components/stat-card";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import {
  api,
  type AIStatus,
  type OverviewStats,
  type Project,
  type Task,
} from "@/lib/api";
import { formatDate, taskStatusVariant } from "@/lib/status";

export default async function OverviewPage() {
  let overviewError: string | null = null;
  let overview: OverviewStats | null = null;
  let tasks: Task[] = [];
  let projects: Project[] = [];
  let ai: AIStatus | null = null;

  try {
    [overview, tasks, projects, ai] = await Promise.all([
      api.overview(),
      api.tasks.list(),
      api.projects.list(),
      api.aiStatus(),
    ]);
  } catch (error) {
    overviewError =
      error instanceof Error
        ? error.message
        : "Unable to reach DevOS API. Start the backend on port 8100.";
  }

  return (
    <Shell
      title="Overview"
      description="Live control-plane metrics from PostgreSQL — no simulated agent activity."
      actions={
        <Link
          href="/assistant"
          className="inline-flex h-9 items-center rounded-xl bg-teal-700 px-3.5 text-sm font-medium text-white shadow-sm hover:bg-teal-800"
        >
          Open Assistant
        </Link>
      }
    >
      {overviewError ? (
        <Card>
          <CardBody>
            <p className="text-sm text-rose-700">API unreachable: {overviewError}</p>
            <p className="mt-2 text-xs text-stone-500">
              Run <code className="font-mono">docker compose up -d postgres redis</code> and{" "}
              <code className="font-mono">uvicorn app.main:app --reload</code> from{" "}
              <code className="font-mono">apps/api</code>.
            </p>
          </CardBody>
        </Card>
      ) : overview ? (
        <div className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Projects"
              value={overview.projects_total}
              hint={`${overview.projects_active} active`}
            />
            <StatCard
              label="Tasks"
              value={overview.tasks_total}
              hint={
                Object.entries(overview.tasks_by_status)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(" · ") || "none yet"
              }
            />
            <StatCard
              label="Agents defined"
              value={overview.agents_defined}
              hint="Catalog only in Phase 1"
            />
            <StatCard
              label="AI spend"
              value={`$${Number(overview.usage_cost_usd).toFixed(4)}`}
              hint={`${overview.usage_tokens_total} tokens recorded`}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader
                title="Recent tasks"
                description="Persisted task records"
                action={
                  <Link
                    href="/tasks"
                    className="text-xs font-medium text-teal-700 hover:underline"
                  >
                    View all
                  </Link>
                }
              />
              <CardBody className="p-0">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-stone-100 bg-stone-50/80 text-[11px] uppercase tracking-wide text-stone-500">
                    <tr>
                      <th className="px-5 py-2.5 font-medium">Title</th>
                      <th className="px-5 py-2.5 font-medium">Status</th>
                      <th className="px-5 py-2.5 font-medium">Agent</th>
                      <th className="px-5 py-2.5 font-medium">Updated</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tasks.slice(0, 8).map((task) => (
                      <tr key={task.id} className="border-b border-stone-50 last:border-0">
                        <td className="px-5 py-3 font-medium text-stone-900">{task.title}</td>
                        <td className="px-5 py-3">
                          <Badge variant={taskStatusVariant(task.status)}>{task.status}</Badge>
                        </td>
                        <td className="px-5 py-3 font-mono text-xs text-stone-600">
                          {task.assigned_agent ?? "—"}
                        </td>
                        <td className="px-5 py-3 text-xs text-stone-500">
                          {formatDate(task.updated_at)}
                        </td>
                      </tr>
                    ))}
                    {tasks.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="px-5 py-8 text-center text-sm text-stone-500">
                          No tasks yet. Register a project, then create a task.
                        </td>
                      </tr>
                    ) : null}
                  </tbody>
                </table>
              </CardBody>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader title="Infrastructure" description="Readiness probes" />
                <CardBody className="space-y-2 text-sm">
                  <div className="flex items-center justify-between">
                    <span>PostgreSQL</span>
                    <Badge variant={overview.database_ok ? "success" : "danger"}>
                      {overview.database_ok ? "ok" : "down"}
                    </Badge>
                  </div>
                  <div className="flex items-center justify-between">
                    <span>Redis</span>
                    <Badge variant={overview.redis_ok ? "success" : "danger"}>
                      {overview.redis_ok ? "ok" : "down"}
                    </Badge>
                  </div>
                </CardBody>
              </Card>

              <Card>
                <CardHeader title="AI providers" description="Optional configuration" />
                <CardBody className="space-y-3 text-sm">
                  {ai?.providers.map((provider) => (
                    <div key={provider.provider} className="space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-medium capitalize">{provider.provider}</span>
                        <Badge variant={provider.configured ? "success" : "warning"}>
                          {provider.configured ? "configured" : "missing key"}
                        </Badge>
                      </div>
                      <p className="text-xs text-stone-500">{provider.message}</p>
                    </div>
                  ))}
                  <p className="text-xs text-stone-500">{ai?.note}</p>
                </CardBody>
              </Card>

              <Card>
                <CardHeader title="Connected projects" />
                <CardBody className="space-y-2">
                  {projects.slice(0, 5).map((project) => (
                    <div key={project.id} className="flex items-center justify-between text-sm">
                      <span className="font-medium">{project.name}</span>
                      <Badge variant="info">L{project.autonomy_level}</Badge>
                    </div>
                  ))}
                  {projects.length === 0 ? (
                    <p className="text-sm text-stone-500">No projects registered.</p>
                  ) : null}
                </CardBody>
              </Card>
            </div>
          </div>
        </div>
      ) : null}
    </Shell>
  );
}
