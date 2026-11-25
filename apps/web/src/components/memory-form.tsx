"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, TextArea } from "@/components/ui/input";
import { api, type Project } from "@/lib/api";

export function MemoryForm({ projects }: { projects: Project[] }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      await api.memory.create({
        project_id: String(form.get("project_id") || ""),
        category: String(form.get("category") || "other"),
        title: String(form.get("title") || ""),
        content: String(form.get("content") || ""),
      });
      event.currentTarget.reset();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save memory");
    } finally {
      setPending(false);
    }
  }

  if (projects.length === 0) {
    return <p className="text-sm text-slate-500">Register a project first.</p>;
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <div>
        <Label htmlFor="project_id">Project</Label>
        <Select id="project_id" name="project_id" defaultValue={projects[0]?.id} required>
          {projects.map((project) => (
            <option key={project.id} value={project.id}>
              {project.name}
            </option>
          ))}
        </Select>
      </div>
      <div>
        <Label htmlFor="category">Category</Label>
        <Select id="category" name="category" defaultValue="architecture">
          <option value="architecture">architecture</option>
          <option value="convention">convention</option>
          <option value="dependency">dependency</option>
          <option value="bug">bug</option>
          <option value="solution">solution</option>
          <option value="failure">failure</option>
          <option value="instruction">instruction</option>
          <option value="other">other</option>
        </Select>
      </div>
      <div>
        <Label htmlFor="title">Title</Label>
        <Input id="title" name="title" required />
      </div>
      <div>
        <Label htmlFor="content">Content</Label>
        <TextArea id="content" name="content" required />
      </div>
      {error ? <p className="text-xs text-rose-600">{error}</p> : null}
      <Button type="submit" disabled={pending}>
        {pending ? "Saving…" : "Save memory"}
      </Button>
    </form>
  );
}
