import { Shell } from "@/components/layout/shell";
import { ProactiveCenter } from "@/components/proactive-center";
import {
  api,
  type AppNotification,
  type ProactiveEvent,
  type ProactiveRecommendation,
  type ProactiveSchedule,
  type ProactiveStatus,
  type Project,
} from "@/lib/api";

export default async function ProactivePage() {
  let projects: Project[] = [];
  let status: ProactiveStatus | null = null;
  let schedules: ProactiveSchedule[] = [];
  let events: ProactiveEvent[] = [];
  let recommendations: ProactiveRecommendation[] = [];
  let notifications: AppNotification[] = [];
  let autonomy = "1";
  let error: string | null = null;

  try {
    const [p, st, sch, ev, rec, notif, settings] = await Promise.all([
      api.projects.list(),
      api.proactive.status(),
      api.proactive.listSchedules(),
      api.proactive.listEvents(),
      api.proactive.listRecommendations(),
      api.proactive.listNotifications(),
      api.proactive.getSettings(),
    ]);
    projects = p;
    status = st;
    schedules = sch;
    events = ev;
    recommendations = rec;
    notifications = notif;
    autonomy = String(settings.autonomy_level ?? "1");
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load Proactive Center";
  }

  return (
    <Shell
      title="Proactive Center"
      description="Monitoring, schedules, recommendations, and notifications — permission-controlled background autonomy."
    >
      {error ? <p className="mb-4 text-sm text-rose-600">{error}</p> : null}
      <ProactiveCenter
        projects={projects}
        initialStatus={status}
        initialSchedules={schedules}
        initialEvents={events}
        initialRecommendations={recommendations}
        initialNotifications={notifications}
        initialAutonomy={autonomy}
      />
    </Shell>
  );
}
