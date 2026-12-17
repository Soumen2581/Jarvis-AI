import { Shell } from "@/components/layout/shell";
import { Card, CardBody, CardHeader } from "@/components/ui/card";

export function PhasePlaceholder({
  title,
  description,
  phaseNote,
  children,
}: {
  title: string;
  description: string;
  phaseNote: string;
  children?: React.ReactNode;
}) {
  return (
    <Shell title={title} description={description}>
      <Card>
        <CardHeader title="Phase 1 boundary" description={phaseNote} />
        <CardBody className="space-y-3 text-sm text-slate-400">
          <p>
            This view is wired into navigation for the long-term product surface. Runtime data
            shown below is real when available; simulated agent streams are intentionally omitted.
          </p>
          {children}
        </CardBody>
      </Card>
    </Shell>
  );
}
