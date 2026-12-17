import { Shell } from "@/components/layout/shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import {
  API_URL,
  api,
  type AIRoutingInfo,
  type AIStatus,
  type AIUsageSummary,
} from "@/lib/api";
import { BudgetForm } from "./budget-form";
import { JarvisFlagsCard } from "@/components/jarvis-flags-card";

export default async function SettingsPage() {
  let ai: AIStatus | null = null;
  let routing: AIRoutingInfo | null = null;
  let usage: AIUsageSummary | null = null;
  let ready: {
    status: string;
    database: { ok: boolean; error: string | null };
    redis: { ok: boolean };
  } | null = null;
  let error: string | null = null;
  let usageError: string | null = null;

  try {
    [ai, ready] = await Promise.all([api.aiStatus(), api.healthReady()]);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load settings";
  }

  try {
    [routing, usage] = await Promise.all([api.aiRouting(), api.aiUsage()]);
  } catch (err) {
    usageError = err instanceof Error ? err.message : "Failed to load usage";
  }

  const warnHit =
    usage != null &&
    usage.daily_budget_usd > 0 &&
    usage.daily_spend_usd / usage.daily_budget_usd >= usage.warn_ratio;

  return (
    <Shell
      title="Settings"
      description="Environment connectivity, model routing, and usage budgets."
    >
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="API connection" />
          <CardBody className="space-y-2 text-sm">
            <div className="flex justify-between gap-3">
              <span>NEXT_PUBLIC_API_URL</span>
              <code className="font-mono text-xs text-slate-400">{API_URL}</code>
            </div>
            {ready ? (
              <>
                <div className="flex justify-between">
                  <span>Readiness</span>
                  <Badge variant={ready.status === "ready" ? "success" : "warning"}>
                    {ready.status}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span>Database</span>
                  <Badge variant={ready.database.ok ? "success" : "danger"}>
                    {ready.database.ok ? "ok" : ready.database.error ?? "error"}
                  </Badge>
                </div>
                <div className="flex justify-between">
                  <span>Redis</span>
                  <Badge variant={ready.redis.ok ? "success" : "danger"}>
                    {ready.redis.ok ? "ok" : "error"}
                  </Badge>
                </div>
              </>
            ) : (
              <p className="text-rose-300">{error}</p>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="AI providers"
            description="Keys stay in server env — never in the browser."
          />
          <CardBody className="space-y-3 text-sm">
            {ai?.providers.map((provider) => (
              <div key={provider.provider} className="rounded-md border border-slate-400/15 p-3">
                <div className="flex items-center justify-between">
                  <span className="font-medium capitalize">{provider.provider}</span>
                  <Badge variant={provider.configured ? "success" : "warning"}>
                    {provider.configured ? "ready" : "not configured"}
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-slate-500">{provider.message}</p>
                {provider.default_model ? (
                  <p className="mt-1 font-mono text-xs text-slate-400">{provider.default_model}</p>
                ) : null}
              </div>
            ))}
            {ai ? (
              <p className="text-xs text-slate-500">
                Daily budget ${ai.daily_budget_usd.toFixed(2)} · timeout{" "}
                {ai.request_timeout_seconds}s
              </p>
            ) : null}
          </CardBody>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader
            title="Model & Usage"
            description="Persisted routing decisions and DB-backed spend — not in-memory counters."
          />
          <CardBody className="space-y-4 text-sm">
            {usageError ? <p className="text-amber-300">{usageError}</p> : null}

            <div className="grid gap-3 md:grid-cols-4">
              <div>
                <p className="text-xs text-slate-500">Daily spend</p>
                <p className="font-mono">
                  ${usage ? usage.daily_spend_usd.toFixed(4) : "—"}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Daily remaining</p>
                <p className="font-mono">
                  ${usage ? usage.daily_remaining_usd.toFixed(4) : "—"}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Monthly spend</p>
                <p className="font-mono">
                  ${usage ? usage.monthly_spend_usd.toFixed(4) : "—"}
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">Blocked / denied</p>
                <p className="font-mono">{usage?.denied_or_failed_events ?? "—"}</p>
              </div>
            </div>

            {warnHit ? (
              <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">
                Warning threshold reached ({(usage!.warn_ratio * 100).toFixed(0)}% of daily
                budget).
              </p>
            ) : null}

            {routing?.last_decision ? (
              <div className="rounded-md border border-slate-400/15 p-3">
                <p className="text-xs text-slate-500">Last routing decision</p>
                <p className="mt-1 font-mono text-xs">
                  {routing.last_decision.provider}/{routing.last_decision.model} ·{" "}
                  {routing.last_decision.task_class}/{routing.last_decision.tier}
                </p>
                <p className="mt-1 text-xs text-slate-400">{routing.last_decision.rationale}</p>
                {routing.last_decision.pricing_unknown ? (
                  <Badge variant="warning">unknown pricing</Badge>
                ) : null}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No routing decision in this API process yet.
              </p>
            )}

            {usage?.by_model?.length ? (
              <div>
                <p className="mb-2 text-xs font-medium text-slate-300">Usage by model</p>
                <div className="space-y-2">
                  {usage.by_model.map((row) => (
                    <div
                      key={`${row.provider}/${row.model}`}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-400/15 bg-slate-950/60 px-3 py-2"
                    >
                      <span className="font-mono text-xs text-slate-200">
                        {row.provider}/{row.model}
                      </span>
                      <span className="text-xs text-slate-400">
                        {row.calls} calls · {row.tokens} tokens · ${row.cost_usd.toFixed(4)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">No usage events recorded yet.</p>
            )}

            {routing?.models?.some((m) => m.pricing_unknown) ? (
              <p className="text-xs text-amber-300">
                Some registry models have unknown prices — estimates use conservative
                AI_UNKNOWN_TOKEN_COST_USD_PER_1K (never treated as $0).
              </p>
            ) : null}

            <p className="text-xs text-slate-500">
              {usage?.pricing_note || routing?.pricing_note}
            </p>

            <BudgetForm
              dailyBudget={usage?.daily_budget_usd ?? ai?.daily_budget_usd ?? 25}
              monthlyBudget={usage?.monthly_budget_usd ?? 500}
              maxRequest={usage?.max_request_usd ?? 2}
              warnRatio={usage?.warn_ratio ?? 0.8}
            />
          </CardBody>
        </Card>

        <JarvisFlagsCard />

        <Card className="lg:col-span-2">
          <CardHeader title="Autonomy & safety defaults" />
          <CardBody className="space-y-2 text-sm text-slate-300">
            <p>Level 1: Suggest changes and wait for approval.</p>
            <p>Level 2: Plan and implement, require approval before committing.</p>
            <p>Level 3: Implement, test, review, and open a pull request automatically.</p>
            <p>Level 4: Execute approved maintenance workflows autonomously.</p>
            <p className="text-xs text-slate-500">
              Always require explicit approval for destructive DB ops, production deploys, secret
              changes, branch/repo deletion, force pushes, and irreversible external actions.
            </p>
          </CardBody>
        </Card>
      </div>
    </Shell>
  );
}
