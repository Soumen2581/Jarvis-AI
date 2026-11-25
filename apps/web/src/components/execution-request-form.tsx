"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Label, Select, TextArea } from "@/components/ui/input";
import { api, type Project } from "@/lib/api";

export function ExecutionRequestForm({ projects }: { projects: Project[] }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      const session = await api.executions.create({
        project_id: String(form.get("project_id") || ""),
        request_text: String(form.get("request_text") || ""),
        mode: String(form.get("mode") || "analyze"),
      });
      router.push(`/execution/${session.id}`);
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create execution");
    } finally {
      setPending(false);
    }
  }

  if (projects.length === 0) {
    return (
      <p className="text-sm text-slate-500">
        Register a project before starting an execution.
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
        <Label htmlFor="mode">Execution mode</Label>
        <Select id="mode" name="mode" defaultValue="analyze">
          <option value="plan_only">plan_only — plan & wait</option>
          <option value="analyze">analyze — specialist analysis agents</option>
          <option value="full">full — broader specialist set (still no file writes)</option>
        </Select>
      </div>
      <div>
        <Label htmlFor="request_text">Development request</Label>
        <TextArea
          id="request_text"
          name="request_text"
          required
          placeholder="Add Google authentication, implement RBAC, test auth flows and prepare a pull request."
          className="min-h-28"
        />
      </div>
      {error ? <p className="text-xs text-rose-600 whitespace-pre-wrap">{error}</p> : null}
      <Button type="submit" disabled={pending}>
        {pending ? "Planning with AI…" : "Generate plan"}
      </Button>
    </form>
  );
}
