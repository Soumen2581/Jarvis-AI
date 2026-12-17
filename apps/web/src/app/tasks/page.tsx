import { Shell } from "@/components/layout/shell";
import { TaskForm } from "@/components/task-form";
import { TaskStatusActions } from "@/components/task-status-actions";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type AgentDefinition, type Project, type Task } from "@/lib/api";
import { formatDate, taskStatusVariant } from "@/lib/status";


export default async function TasksPage() {
  let tasks: Task[] = [];
  let projects: Project[] = [];
  let agents: AgentDefinition[] = [];
  let error: string | null = null;

  try {
    [tasks, projects, agents] = await Promise.all([
      api.tasks.list(),
      api.projects.list(),
      api.agents.list(),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load tasks";
  }

  const projectName = Object.fromEntries(projects.map((p) => [p.id, p.name]));

  return (
    <Shell
      title="Tasks"
      description="Create and track work units. Agent execution arrives in Phase 2."
    >
      <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
        <Card>
          <CardHeader title="New task" description="Stored immediately in the database" />
          <CardBody>
            <TaskForm projects={projects} agents={agents} />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Task queue" description={`${tasks.length} total`} />
          <CardBody className="p-0">
            {error ? (
              <p className="p-4 text-sm text-rose-300">{error}</p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-400/15 bg-slate-900/70 text-[11px] uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2 font-medium">Task</th>
                    <th className="px-4 py-2 font-medium">Project</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 font-medium">Agent</th>
                    <th className="px-4 py-2 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {tasks.map((task) => (
                    <tr key={task.id} className="border-b border-slate-50 align-top last:border-0">
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-100">{task.title}</div>
                        <div className="mt-0.5 text-xs text-slate-500">
                          {task.description || "No description"} · {formatDate(task.created_at)}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-300">
                        {projectName[task.project_id] ?? task.project_id.slice(0, 8)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={taskStatusVariant(task.status)}>{task.status}</Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs">
                        {task.assigned_agent ?? "—"}
                      </td>
                      <td className="px-4 py-3">
                        <TaskStatusActions taskId={task.id} current={task.status} />
                      </td>
                    </tr>
                  ))}
                  {tasks.length === 0 && !error ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-10 text-center text-slate-500">
                        No tasks yet.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            )}
          </CardBody>
        </Card>
      </div>
    </Shell>
  );
}
