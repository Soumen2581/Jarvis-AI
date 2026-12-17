"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
import {
  api,
  type AppNotification,
  type ProactiveEvent,
  type ProactiveRecommendation,
  type ProactiveSchedule,
  type ProactiveStatus,
  type Project,
} from "@/lib/api";
import { formatDate } from "@/lib/status";

export function ProactiveCenter({
  projects,
  initialStatus,
  initialSchedules,
  initialEvents,
  initialRecommendations,
  initialNotifications,
  initialAutonomy,
}: {
  projects: Project[];
  initialStatus: ProactiveStatus | null;
  initialSchedules: ProactiveSchedule[];
  initialEvents: ProactiveEvent[];
  initialRecommendations: ProactiveRecommendation[];
  initialNotifications: AppNotification[];
  initialAutonomy: string;
}) {
  const router = useRouter();
  const [status, setStatus] = useState(initialStatus);
  const [schedules, setSchedules] = useState(initialSchedules);
  const [events, setEvents] = useState(initialEvents);
  const [recommendations, setRecommendations] = useState(initialRecommendations);
  const [notifications, setNotifications] = useState(initialNotifications);
  const [autonomy, setAutonomy] = useState(initialAutonomy);
  const [projectId, setProjectId] = useState(projects[0]?.id ?? "");
  const [monitoring, setMonitoring] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [schedName, setSchedName] = useState("Daily health report");
  const [intervalSec, setIntervalSec] = useState(86400);

  async function refresh() {
    const [st, sch, ev, rec, notif, settings] = await Promise.all([
      api.proactive.status(),
      api.proactive.listSchedules(projectId || undefined),
      api.proactive.listEvents(projectId || undefined),
      api.proactive.listRecommendations(projectId || undefined),
      api.proactive.listNotifications(),
      api.proactive.getSettings(projectId || undefined),
    ]);
    setStatus(st);
    setSchedules(sch);
    setEvents(ev);
    setRecommendations(rec);
    setNotifications(notif);
    setAutonomy(String(settings.autonomy_level ?? "1"));
    setMonitoring(Boolean(settings.monitoring_enabled ?? true));
  }

  async function saveAutonomy() {
    setPending(true);
    setError(null);
    try {
      await api.proactive.updateSettings({
        autonomy_level: autonomy,
        monitoring_enabled: monitoring,
        project_id: projectId || undefined,
      });
      await refresh();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save autonomy");
    } finally {
      setPending(false);
    }
  }

  async function runTick() {
    setPending(true);
    setError(null);
    try {
      await api.proactive.tick();
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tick failed");
    } finally {
      setPending(false);
    }
  }

  async function createSchedule() {
    setPending(true);
    setError(null);
    try {
      await api.proactive.createSchedule({
        name: schedName,
        kind: "interval",
        workflow_type: "health_report",
        project_id: projectId || undefined,
        interval_seconds: intervalSec,
        timezone: "UTC",
        requires_approval: true,
      });
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create schedule failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="space-y-4">
      {error ? <p className="text-sm text-rose-300">{error}</p> : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader title="Autonomy" description="Default LEVEL 1 — never silently upgraded" />
          <CardBody className="space-y-3">
            {status ? (
              <p className="text-xs text-slate-500">{status.note}</p>
            ) : null}
            <div>
              <Label htmlFor="project">Project scope</Label>
              <Select
                id="project"
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
              >
                <option value="">Global / default</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <Label htmlFor="autonomy">Autonomy level</Label>
              <Select id="autonomy" value={autonomy} onChange={(e) => setAutonomy(e.target.value)}>
                <option value="0">0 — Monitor only</option>
                <option value="1">1 — Recommend (default)</option>
                <option value="2">2 — Approved execution</option>
                <option value="3">3 — Restricted autonomy</option>
              </Select>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={monitoring}
                onChange={(e) => setMonitoring(e.target.checked)}
              />
              Monitoring enabled
            </label>
            <Button type="button" disabled={pending} onClick={() => void saveAutonomy()}>
              Save autonomy
            </Button>
            <Button type="button" variant="secondary" disabled={pending} onClick={() => void runTick()}>
              Run monitor tick
            </Button>
          </CardBody>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="Schedules" description="Persistent Postgres schedules" />
          <CardBody className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <Input
                value={schedName}
                onChange={(e) => setSchedName(e.target.value)}
                placeholder="Schedule name"
              />
              <Input
                type="number"
                value={intervalSec}
                onChange={(e) => setIntervalSec(Number(e.target.value))}
                className="w-32"
              />
              <Button type="button" disabled={pending} onClick={() => void createSchedule()}>
                Add interval schedule
              </Button>
            </div>
            <ul className="space-y-2">
              {schedules.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center gap-2 rounded border border-slate-400/15 p-2 text-sm">
                  <Badge variant={s.paused ? "warning" : s.enabled ? "success" : "muted"}>
                    {s.paused ? "paused" : s.enabled ? "active" : "off"}
                  </Badge>
                  <span className="font-medium">{s.name}</span>
                  <span className="text-slate-500">{s.workflow_type}</span>
                  <span className="text-[11px] text-slate-400">
                    next {s.next_run_at ? formatDate(s.next_run_at) : "—"}
                  </span>
                  <div className="ml-auto flex gap-1">
                    {s.paused ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={async () => {
                          await api.proactive.resumeSchedule(s.id);
                          await refresh();
                        }}
                      >
                        Resume
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={async () => {
                          await api.proactive.pauseSchedule(s.id);
                          await refresh();
                        }}
                      >
                        Pause
                      </Button>
                    )}
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={async () => {
                        await api.proactive.cancelSchedule(s.id);
                        await refresh();
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </li>
              ))}
              {schedules.length === 0 ? (
                <li className="text-sm text-slate-500">No schedules yet.</li>
              ) : null}
            </ul>
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card>
          <CardHeader title="Recent events" description="Deduped, checkpointed" />
          <CardBody className="max-h-80 space-y-2 overflow-auto">
            {events.map((e) => (
              <div key={e.id} className="rounded border border-slate-400/15 p-2 text-xs">
                <div className="flex gap-2">
                  <Badge variant={e.processed ? "success" : "warning"}>
                    {e.processed ? "processed" : "pending"}
                  </Badge>
                  {e.untrusted ? <Badge variant="muted">untrusted</Badge> : null}
                </div>
                <p className="mt-1 font-medium">{e.title}</p>
                <p className="text-slate-500">
                  {e.source}.{e.event_type}
                </p>
              </div>
            ))}
            {events.length === 0 ? <p className="text-sm text-slate-500">No events.</p> : null}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Recommendations" description="Provenance required" />
          <CardBody className="max-h-80 space-y-2 overflow-auto">
            {recommendations.map((r) => (
              <div key={r.id} className="rounded border border-slate-400/15 p-2 text-xs">
                <div className="flex gap-2">
                  <Badge variant="info">{r.priority}</Badge>
                  {r.requires_approval ? <Badge variant="warning">approval</Badge> : null}
                </div>
                <p className="mt-1 font-medium">{r.title}</p>
                <p className="mt-1 line-clamp-3 text-slate-400">{r.summary}</p>
                <p className="mt-1 text-[10px] text-slate-400">
                  {(r.provenance as { rationale?: string })?.rationale || "provenance attached"}
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="mt-1"
                  onClick={async () => {
                    await api.proactive.dismissRecommendation(r.id);
                    await refresh();
                  }}
                >
                  Dismiss
                </Button>
              </div>
            ))}
            {recommendations.length === 0 ? (
              <p className="text-sm text-slate-500">No open recommendations.</p>
            ) : null}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Notifications" description="In-app only (email/push/voice not active)" />
          <CardBody className="max-h-80 space-y-2 overflow-auto">
            {notifications.map((n) => (
              <div key={n.id} className="rounded border border-slate-400/15 p-2 text-xs">
                <div className="flex gap-2">
                  <Badge variant={n.read ? "muted" : "info"}>{n.read ? "read" : "unread"}</Badge>
                  <Badge variant="default">{n.category}</Badge>
                </div>
                <p className="mt-1 font-medium">{n.title}</p>
                <div className="mt-1 flex gap-1">
                  {!n.read ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={async () => {
                        await api.proactive.readNotification(n.id);
                        await refresh();
                      }}
                    >
                      Mark read
                    </Button>
                  ) : null}
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      await api.proactive.dismissNotification(n.id);
                      await refresh();
                    }}
                  >
                    Dismiss
                  </Button>
                </div>
              </div>
            ))}
            {notifications.length === 0 ? (
              <p className="text-sm text-slate-500">No notifications.</p>
            ) : null}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
