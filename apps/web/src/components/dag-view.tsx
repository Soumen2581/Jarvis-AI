"use client";

import { Badge } from "@/components/ui/badge";
import { taskStatusVariant } from "@/lib/status";
import type { ExecutionTaskNode } from "@/lib/api";

export function DagView({
  tasks,
  dependencies,
}: {
  tasks: ExecutionTaskNode[];
  dependencies: Array<{ task_id: string; depends_on_task_id: string }>;
}) {
  const byId = Object.fromEntries(tasks.map((t) => [t.id, t]));
  const depsOf = (taskId: string) =>
    dependencies
      .filter((d) => d.task_id === taskId)
      .map((d) => byId[d.depends_on_task_id]?.node_key || d.depends_on_task_id.slice(0, 6));

  if (tasks.length === 0) {
    return <p className="text-sm text-slate-500">DAG appears after plan approval.</p>;
  }

  return (
    <div className="space-y-2">
      {tasks.map((task) => (
        <div
          key={task.id}
          className="rounded-md border border-slate-400/15 bg-slate-900/60 px-3 py-2"
        >
          <div className="flex items-center justify-between gap-2">
            <div>
              <span className="font-mono text-[11px] text-teal-800">
                {task.node_key || task.id.slice(0, 8)}
              </span>
              <div className="text-sm font-medium text-slate-100">{task.title}</div>
            </div>
            <Badge variant={taskStatusVariant(task.status)}>{task.status}</Badge>
          </div>
          <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-slate-500">
            <span>agent: {task.assigned_agent || "—"}</span>
            <span>
              deps: {depsOf(task.id).length ? depsOf(task.id).join(", ") : "none"}
            </span>
            <span>
              retries: {task.retry_count}/{task.max_retries}
            </span>
          </div>
          {task.last_error ? (
            <p className="mt-1 text-xs text-rose-300">{task.last_error}</p>
          ) : null}
        </div>
      ))}
    </div>
  );
}
