"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, TextArea } from "@/components/ui/input";
import { api, type AgentDefinition, type Project } from "@/lib/api";

export function TaskForm({
  projects,
  agents,
}: {
  projects: Project[];
  agents: AgentDefinition[];
}) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      await api.tasks.create({
        project_id: String(form.get("project_id") || ""),
        title: String(form.get("title") || ""),
        description: String(form.get("description") || "") || undefined,
        priority: String(form.get("priority") || "medium"),
        assigned_agent: String(form.get("assigned_agent") || "") || undefined,
      });
      event.currentTarget.reset();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create task");
    } finally {
      setPending(false);
    }
  }

  if (projects.length === 0) {
    return (
      <p className="text-sm text-slate-500">
        Register a project before creating tasks.
      </p>
    );
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <div>
        <Label htmlFor="project_id">Project</Label>
        <Select id="project_id" name="project_id" required defaultValue={projects[0]?.id}>
          {projects.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
            </option>
          ))}
        </Select>
      </div>
      <div>
        <Label htmlFor="title">Title</Label>
        <Input
          id="title"
          name="title"
          required
          placeholder="Add Google authentication"
        />
      </div>
      <div>
        <Label htmlFor="description">Description</Label>
        <TextArea
          id="description"
          name="description"
          placeholder="Implement RBAC, test flows, prepare PR"
        />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <Label htmlFor="priority">Priority</Label>
          <Select id="priority" name="priority" defaultValue="medium">
            <option value="low">low</option>
            <option value="medium">medium</option>
            <option value="high">high</option>
            <option value="critical">critical</option>
          </Select>
        </div>
        <div>
          <Label htmlFor="assigned_agent">Assigned agent</Label>
          <Select id="assigned_agent" name="assigned_agent" defaultValue="">
            <option value="">Unassigned</option>
            {agents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </Select>
        </div>
      </div>
      {error ? <p className="text-xs text-rose-600">{error}</p> : null}
      <Button type="submit" disabled={pending}>
        {pending ? "Creating…" : "Create task"}
      </Button>
    </form>
  );
}
