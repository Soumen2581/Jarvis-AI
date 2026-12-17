import { Shell } from "@/components/layout/shell";
import { VoiceConsole } from "@/components/voice-console";
import { api, type Project, type VoiceStatus } from "@/lib/api";

export default async function VoicePage() {
  let projects: Project[] = [];
  let status: VoiceStatus | null = null;
  let error: string | null = null;

  const [projRes, statusRes] = await Promise.allSettled([
    api.projects.list(),
    api.voice.status(),
  ]);
  if (projRes.status === "fulfilled") {
    projects = projRes.value;
  } else {
    error = "Project list unavailable (PostgreSQL may be offline); streaming voice remains usable.";
  }
  if (statusRes.status === "fulfilled") {
    status = statusRes.value;
  } else {
    error = statusRes.reason instanceof Error ? statusRes.reason.message : "Failed to load voice status";
  }

  return (
    <Shell
      title="Voice"
      description="Push-to-talk conversational channel routed through DevOS into Hermes Agent — not a separate assistant."
    >
      {error ? <p className="mb-4 text-xs text-amber-300">{error}</p> : null}
      <VoiceConsole projects={projects} initialStatus={status} />
    </Shell>
  );
}
