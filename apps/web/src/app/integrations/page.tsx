import { Shell } from "@/components/layout/shell";
import { IntegrationCenter } from "@/components/integration-center";
import { api, type IntegrationAudit, type IntegrationStatus } from "@/lib/api";

export default async function IntegrationsPage() {
  let integrations: IntegrationStatus[] = [];
  let activity: IntegrationAudit[] = [];
  let error: string | null = null;

  try {
    [integrations, activity] = await Promise.all([
      api.integrations.list(),
      api.integrations.activity(),
    ]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load integrations";
  }

  return (
    <Shell
      title="Integration Center"
      description="Connected tools — GitHub, controlled browser, and gated computer interaction. Live status only."
    >
      {error ? <p className="mb-4 text-sm text-rose-600">{error}</p> : null}
      <IntegrationCenter initialIntegrations={integrations} initialActivity={activity} />
    </Shell>
  );
}
