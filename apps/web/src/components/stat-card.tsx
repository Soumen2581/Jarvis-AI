"use client";

import SpotlightCard from "@/components/reactbits/SpotlightCard";

export function StatCard({
  label,
  value,
  hint,
}: {
  label: string;
  value: string | number;
  hint?: string;
}) {
  return (
    <SpotlightCard
      theme="dark"
      spotlightColor="rgba(56, 189, 248, 0.14)"
      className="rounded-xl border border-slate-400/15 bg-[#0b1222]/80 p-5 backdrop-blur-md"
    >
      <div className="space-y-1.5">
        <p className="font-mono text-[10px] font-medium uppercase tracking-[0.14em] text-slate-400">
          {label}
        </p>
        <p className="font-display text-3xl tabular-nums text-slate-50">{value}</p>
        {hint ? <p className="text-xs text-slate-400">{hint}</p> : null}
      </div>
    </SpotlightCard>
  );
}
