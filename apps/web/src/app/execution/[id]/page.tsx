import Link from "next/link";
import { notFound } from "next/navigation";
import { Shell } from "@/components/layout/shell";
import { ExecutionLive } from "@/components/execution-live";
import { api } from "@/lib/api";

export default async function ExecutionDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  let detail;
  try {
    detail = await api.executions.get(id);
  } catch {
    notFound();
  }

  return (
    <Shell
      title="Execution session"
      description="Plan review, DAG, live agents, and persisted event stream"
      actions={
        <Link href="/execution" className="text-sm font-medium text-teal-700 hover:underline">
          All executions
        </Link>
      }
    >
      <ExecutionLive initial={detail} />
    </Shell>
  );
}
