"use client";

import { useState, useTransition } from "react";
import { api } from "@/lib/api";

type Props = {
  dailyBudget: number;
  monthlyBudget: number;
  maxRequest: number;
  warnRatio: number;
};

export function BudgetForm({
  dailyBudget,
  monthlyBudget,
  maxRequest,
  warnRatio,
}: Props) {
  const [daily, setDaily] = useState(String(dailyBudget));
  const [monthly, setMonthly] = useState(String(monthlyBudget));
  const [maxReq, setMaxReq] = useState(String(maxRequest));
  const [warn, setWarn] = useState(String(warnRatio));
  const [message, setMessage] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function save() {
    startTransition(async () => {
      setMessage(null);
      try {
        await api.updateAiBudget({
          scope_type: "global",
          scope_id: null,
          period: "daily",
          limit_usd: Number(daily),
          warn_ratio: Number(warn),
          max_request_usd: Number(maxReq),
          enabled: true,
        });
        await api.updateAiBudget({
          scope_type: "global",
          scope_id: null,
          period: "monthly",
          limit_usd: Number(monthly),
          warn_ratio: Number(warn),
          max_request_usd: Number(maxReq),
          enabled: true,
        });
        setMessage("Budgets saved (server-side). Refresh to see remaining totals.");
      } catch (err) {
        setMessage(err instanceof Error ? err.message : "Save failed");
      }
    });
  }

  return (
    <div className="rounded-md border border-slate-400/15 p-3">
      <p className="mb-2 text-xs font-medium text-slate-400">
        Configure global budgets (operator)
      </p>
      <div className="grid gap-2 md:grid-cols-4">
        <label className="text-xs text-slate-500">
          Daily USD
          <input
            className="mt-1 w-full rounded border border-slate-400/20 bg-slate-950/80 text-slate-100 px-2 py-1 font-mono text-sm"
            value={daily}
            onChange={(e) => setDaily(e.target.value)}
          />
        </label>
        <label className="text-xs text-slate-500">
          Monthly USD
          <input
            className="mt-1 w-full rounded border border-slate-400/20 bg-slate-950/80 text-slate-100 px-2 py-1 font-mono text-sm"
            value={monthly}
            onChange={(e) => setMonthly(e.target.value)}
          />
        </label>
        <label className="text-xs text-slate-500">
          Max request USD
          <input
            className="mt-1 w-full rounded border border-slate-400/20 bg-slate-950/80 text-slate-100 px-2 py-1 font-mono text-sm"
            value={maxReq}
            onChange={(e) => setMaxReq(e.target.value)}
          />
        </label>
        <label className="text-xs text-slate-500">
          Warn ratio
          <input
            className="mt-1 w-full rounded border border-slate-400/20 bg-slate-950/80 text-slate-100 px-2 py-1 font-mono text-sm"
            value={warn}
            onChange={(e) => setWarn(e.target.value)}
          />
        </label>
      </div>
      <button
        type="button"
        className="mt-3 rounded bg-slate-900 px-3 py-1.5 text-xs text-white disabled:opacity-50"
        disabled={pending}
        onClick={save}
      >
        {pending ? "Saving…" : "Save budgets"}
      </button>
      {message ? <p className="mt-2 text-xs text-slate-400">{message}</p> : null}
    </div>
  );
}
