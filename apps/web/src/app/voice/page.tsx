import { Shell } from "@/components/layout/shell";
import { VoiceConsole } from "@/components/voice-console";
import { api, type Project, type VoiceStatus } from "@/lib/api";

export default async function VoicePage() {
  let projects: Project[] = [];
  let status: VoiceStatus | null = null;
  let error: string | null = null;

  try {
    [projects, status] = await Promise.all([api.projects.list(), api.voice.status()]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load voice channel";
  }

  return (
    <Shell
      title="Voice"
      description="Push-to-talk conversational channel into existing DevOS intelligence and execution — not a separate assistant."
    >
      {error ? <p className="mb-4 text-sm text-rose-600">{error}</p> : null}
      <VoiceConsole projects={projects} initialStatus={status} />
    </Shell>
  );
}
