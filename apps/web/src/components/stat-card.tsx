import { Card, CardBody } from "@/components/ui/card";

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
    <Card>
      <CardBody className="space-y-1">
        <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
          {label}
        </p>
        <p className="font-display text-2xl tabular-nums text-slate-950">{value}</p>
        {hint ? <p className="text-xs text-slate-500">{hint}</p> : null}
      </CardBody>
    </Card>
  );
}
