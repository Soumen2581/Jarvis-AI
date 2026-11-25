"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { DagView } from "@/components/dag-view";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import {
  API_URL,
  api,
  type AgentEvent,
  type ExecutionDetail,
} from "@/lib/api";
import { formatDate, taskStatusVariant } from "@/lib/status";

export function ExecutionLive({ initial }: { initial: ExecutionDetail }) {
  const router = useRouter();
  const [detail, setDetail] = useState(initial);
  const [events, setEvents] = useState<AgentEvent[]>(
    initial.recent_events.map((e) => ({
      id: e.id,
      sequence: e.sequence,
      event_type: e.event_type,
      message: e.message,
      task_id: e.task_id,
      agent_run_id: e.agent_run_id,
      payload: e.payload,
      created_at: e.created_at,
    })),
  );
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const lastSeq = useMemo(
    () => events.reduce((max, e) => Math.max(max, e.sequence), 0),
    [events],
  );

  const refresh = useCallback(async () => {
    const next = await api.executions.get(initial.id);
    setDetail(next);
    return next;
  }, [initial.id]);

  useEffect(() => {
    const terminal = ["completed", "failed", "cancelled", "rejected"];
    if (terminal.includes(detail.status)) return;

    const url = `${API_URL}/api/v1/executions/${initial.id}/stream?after=${lastSeq}`;
    const source = new EventSource(url);

    source.onmessage = async (msg) => {
      try {
        const data = JSON.parse(msg.data) as AgentEvent;
        setEvents((prev) => {
          if (prev.some((e) => e.sequence === data.sequence)) return prev;
          return [...prev, data].sort((a, b) => a.sequence - b.sequence);
        });
        await refresh();
      } catch {
        // ignore malformed keepalive payloads
      }
    };

    // Named events also carry data
    const handler = async (ev: MessageEvent) => {
      try {
        const data = JSON.parse(ev.data) as AgentEvent;
        if (!data.sequence) return;
        setEvents((prev) => {
          if (prev.some((e) => e.sequence === data.sequence)) return prev;
          return [...prev, data].sort((a, b) => a.sequence - b.sequence);
        });
        await refresh();
      } catch {
        // stream.end etc.
      }
    };
    [
      "execution.started",
      "plan.generated",
      "plan.approved",
      "dag.created",
      "task.ready",
      "task.queued",
      "agent.assigned",
      "agent.started",
      "agent.progress",
      "agent.completed",
      "agent.failed",
      "retry.scheduled",
      "execution.completed",
      "execution.failed",
      "execution.cancelled",
    ].forEach((type) => source.addEventListener(type, handler as EventListener));

    source.onerror = () => {
      // Browser will reconnect; also poll as backup
    };

    const poll = setInterval(() => {
      void refresh();
    }, 4000);

    return () => {
      source.close();
      clearInterval(poll);
    };
  }, [detail.status, initial.id, lastSeq, refresh]);

  async function act(kind: "approve" | "reject" | "cancel") {
    setPending(kind);
    setError(null);
    try {
      if (kind === "approve") await api.executions.approve(initial.id);
      if (kind === "reject") await api.executions.reject(initial.id);
      if (kind === "cancel") await api.executions.cancel(initial.id);
      await refresh();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setPending(null);
    }
  }

  const plan = detail.plan_json as {
    summary?: string;
    assumptions?: string[];
    risks?: string[];
    tasks?: Array<{
      key: string;
      title: string;
      agent: string;
      depends_on?: string[];
      description?: string;
    }>;
  } | null;

  const activeRuns = detail.agent_runs.filter((r) =>
    ["pending", "running"].includes(r.status),
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Badge variant={taskStatusVariant(detail.status)}>{detail.status}</Badge>
            <span className="text-xs text-slate-500">mode {detail.mode}</span>
          </div>
          <p className="max-w-3xl text-sm text-slate-700">{detail.request_text}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {detail.status === "awaiting_approval" ? (
            <>
              <Button disabled={pending !== null} onClick={() => act("approve")}>
                {pending === "approve" ? "Approving…" : "Approve & run"}
              </Button>
              <Button
                variant="secondary"
                disabled={pending !== null}
                onClick={() => act("reject")}
              >
                Reject
              </Button>
            </>
          ) : null}
          {["planning", "awaiting_approval", "approved", "running"].includes(detail.status) ? (
            <Button
              variant="secondary"
              disabled={pending !== null}
              onClick={() => act("cancel")}
            >
              Cancel
            </Button>
          ) : null}
        </div>
      </div>
      {error ? <p className="text-sm text-rose-600">{error}</p> : null}
      {detail.error ? <p className="text-sm text-rose-600">{detail.error}</p> : null}

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Generated plan" description="Validated structured plan from the LLM" />
          <CardBody className="space-y-3 text-sm">
            {plan ? (
              <>
                <p className="font-medium text-slate-900">{plan.summary}</p>
                {plan.assumptions?.length ? (
                  <div>
                    <p className="text-[11px] uppercase tracking-wide text-slate-500">Assumptions</p>
                    <ul className="mt-1 list-disc pl-4 text-slate-600">
                      {plan.assumptions.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {plan.risks?.length ? (
                  <div>
                    <p className="text-[11px] uppercase tracking-wide text-slate-500">Risks</p>
                    <ul className="mt-1 list-disc pl-4 text-slate-600">
                      {plan.risks.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                <div className="space-y-2">
                  {plan.tasks?.map((task) => (
                    <div key={task.key} className="rounded border border-slate-200 px-3 py-2">
                      <div className="font-medium">
                        <span className="font-mono text-[11px] text-teal-800">{task.key}</span>{" "}
                        {task.title}
                      </div>
                      <div className="text-xs text-slate-500">
                        {task.agent}
                        {task.depends_on?.length
                          ? ` · depends on ${task.depends_on.join(", ")}`
                          : " · no deps"}
                      </div>
                      <p className="mt-1 text-xs text-slate-600">{task.description}</p>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-slate-500">No plan yet.</p>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="DAG" description="Persisted task graph with live statuses" />
          <CardBody>
            <DagView tasks={detail.tasks} dependencies={detail.dependencies} />
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Live agent monitor" description="Real agent runs from PostgreSQL" />
          <CardBody className="space-y-2">
            {detail.agent_runs.length === 0 ? (
              <p className="text-sm text-slate-500">
                {activeRuns.length === 0
                  ? "No agent runs yet. Approve the plan and ensure the worker is running."
                  : null}
              </p>
            ) : null}
            {detail.agent_runs.slice(0, 12).map((run) => (
              <div key={run.id} className="rounded-md border border-slate-200 px-3 py-2 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{run.agent_type}</span>
                  <Badge variant={taskStatusVariant(run.status)}>{run.status}</Badge>
                </div>
                <div className="mt-1 text-xs text-slate-500">
                  attempt {run.attempt} · {run.model || "model n/a"} · tokens{" "}
                  {run.tokens_in + run.tokens_out}
                </div>
                {run.output_payload && typeof run.output_payload.summary === "string" ? (
                  <p className="mt-1 text-xs text-slate-700">{run.output_payload.summary}</p>
                ) : null}
                {run.error ? <p className="mt-1 text-xs text-rose-600">{run.error}</p> : null}
              </div>
            ))}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Event stream" description="Persisted events · SSE + resume" />
          <CardBody className="max-h-[28rem] space-y-2 overflow-y-auto">
            {events.length === 0 ? (
              <p className="text-sm text-slate-500">No events yet.</p>
            ) : (
              [...events].reverse().map((event) => (
                <div key={`${event.sequence}-${event.id}`} className="border-b border-slate-100 pb-2 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] text-teal-800">{event.event_type}</span>
                    <span className="text-[11px] text-slate-400">
                      #{event.sequence} · {formatDate(event.created_at)}
                    </span>
                  </div>
                  <p className="text-slate-700">{event.message}</p>
                </div>
              ))
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
