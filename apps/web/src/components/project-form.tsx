"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, TextArea } from "@/components/ui/input";
import { api } from "@/lib/api";

export function ProjectForm() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      await api.projects.create({
        name: String(form.get("name") || ""),
        description: String(form.get("description") || "") || undefined,
        git_url: String(form.get("git_url") || "") || undefined,
        local_path: String(form.get("local_path") || "") || undefined,
        autonomy_level: String(form.get("autonomy_level") || "1"),
      });
      event.currentTarget.reset();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project");
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <div>
        <Label htmlFor="name">Name</Label>
        <Input id="name" name="name" required placeholder="my-service" />
      </div>
      <div>
        <Label htmlFor="description">Description</Label>
        <TextArea id="description" name="description" placeholder="What this repo is" />
      </div>
      <div>
        <Label htmlFor="git_url">Git URL</Label>
        <Input id="git_url" name="git_url" placeholder="https://github.com/org/repo" />
      </div>
      <div>
        <Label htmlFor="local_path">Local path</Label>
        <Input id="local_path" name="local_path" placeholder="/Users/you/Projects/repo" />
      </div>
      <div>
        <Label htmlFor="autonomy_level">Autonomy level</Label>
        <Select id="autonomy_level" name="autonomy_level" defaultValue="1">
          <option value="1">1 — Suggest only</option>
          <option value="2">2 — Implement, approve commits</option>
          <option value="3">3 — Full PR automation</option>
          <option value="4">4 — Approved maintenance</option>
        </Select>
      </div>
      {error ? <p className="text-xs text-rose-600">{error}</p> : null}
      <Button type="submit" disabled={pending}>
        {pending ? "Registering…" : "Register project"}
      </Button>
    </form>
  );
}
