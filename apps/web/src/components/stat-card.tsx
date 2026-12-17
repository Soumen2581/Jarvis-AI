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
      <CardBody className="space-y-1.5">
        <p className="text-[11px] font-medium uppercase tracking-wide text-stone-500">
          {label}
        </p>
        <p className="font-display text-3xl tabular-nums text-stone-950">{value}</p>
        {hint ? <p className="text-xs text-stone-500">{hint}</p> : null}
      </CardBody>
    </Card>
  );
}
