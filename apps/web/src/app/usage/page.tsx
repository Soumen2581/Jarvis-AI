import { PhasePlaceholder } from "@/components/phase-placeholder";
import { api, type AIStatus, type OverviewStats } from "@/lib/api";


export default async function UsagePage() {
  let overview: OverviewStats | null = null;
  let ai: AIStatus | null = null;
  try {
    [overview, ai] = await Promise.all([api.overview(), api.aiStatus()]);
  } catch {
    overview = null;
  }

  return (
    <PhasePlaceholder
      title="AI Usage and Costs"
      description="Token and cost accounting across providers."
      phaseNote="usage_events table is live; events appear when the model router records calls."
    >
      {overview ? (
        <div className="space-y-1">
          <p>Total tokens: {overview.usage_tokens_total}</p>
          <p>Estimated cost: ${Number(overview.usage_cost_usd).toFixed(4)}</p>
          <p>Daily budget: ${ai?.daily_budget_usd.toFixed(2) ?? "—"}</p>
          <p>
            Providers:{" "}
            {Object.entries(overview.ai_providers)
              .map(([name, ok]) => `${name}=${ok ? "on" : "off"}`)
              .join(", ")}
          </p>
        </div>
      ) : (
        <p>Unable to load usage stats.</p>
      )}
    </PhasePlaceholder>
  );
}
