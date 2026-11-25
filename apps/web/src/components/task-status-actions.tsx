"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const transitions = ["queued", "running", "completed", "failed", "cancelled"] as const;

export function TaskStatusActions({
  taskId,
  current,
}: {
  taskId: string;
  current: string;
}) {
  const router = useRouter();
  const [pending, setPending] = useState<string | null>(null);

  async function setStatus(status: string) {
    setPending(status);
    try {
      await api.tasks.update(taskId, { status });
      router.refresh();
    } finally {
      setPending(null);
    }
  }

  return (
    <div className="flex flex-wrap gap-1">
      {transitions
        .filter((status) => status !== current)
        .map((status) => (
          <Button
            key={status}
            size="sm"
            variant="secondary"
            disabled={pending !== null}
            onClick={() => setStatus(status)}
          >
            {pending === status ? "…" : status}
          </Button>
        ))}
    </div>
  );
}
