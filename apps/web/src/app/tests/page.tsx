import Link from "next/link";
import { Shell } from "@/components/layout/shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type JarvisRecentTestsResponse } from "@/lib/api";

export const dynamic = "force-dynamic";

function statusVariant(status: string): "success" | "danger" | "warning" | "info" | "muted" {
  const s = status.toLowerCase();
  if (s === "succeeded" || s === "completed" || s === "approved") return "success";
  if (s === "failed" || s === "denied" || s === "timeout" || s === "rejected") return "danger";
  if (s === "running" || s === "planning") return "info";
  if (s.startsWith("awaiting") || s === "cancelled") return "warning";
  return "muted";
}

export default async function TestsPage() {
  let data: JarvisRecentTestsResponse | null = null;
  let error: string | null = null;

  try {
    data = await api.jarvis.recentTests(40);
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load verification runs.";
  }

  const commands = data?.commands ?? [];
  const executions = data?.executions ?? [];

  return (
    <Shell
      title="Test & Verification Results"
      description="Recorded sandbox command audits and execution session outcomes from PostgreSQL."
    >
      {error ? (
        <Card className="mb-4 border-rose-500/30">
          <CardBody className="text-sm text-rose-300">{error}</CardBody>
        </Card>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader
            title="Sandbox command audits"
            description="Pytest, lint, build, and verification commands captured by DevOS."
            action={<Badge variant="muted">{commands.length} recorded</Badge>}
          />
          <CardBody>
            {commands.length === 0 ? (
              <div className="space-y-2 py-6 text-center text-xs text-slate-400">
                <p>No sandboxed verification commands have been recorded yet.</p>
                <p>
                  Run backend tests locally via{" "}
                  <code className="font-mono text-slate-200">
                    cd apps/api &amp;&amp; .venv/bin/pytest
                  </code>
                  , or trigger an approved run in{" "}
                  <Link href="/execution" className="text-[#53DFFF] hover:underline">
                    Autonomous Dev
                  </Link>
                  .
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {commands.map((cmd) => (
                  <div
                    key={cmd.id}
                    className="rounded-md border border-white/10 bg-[#05070B]/60 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <code className="truncate font-mono text-[11px] text-slate-100">
                        {cmd.argv.join(" ") || "(empty command)"}
                      </code>
                      <div className="flex items-center gap-1.5">
                        {cmd.exit_code !== null ? (
                          <Badge variant={cmd.exit_code === 0 ? "success" : "danger"}>
                            exit {cmd.exit_code}
                          </Badge>
                        ) : null}
                        <Badge variant={statusVariant(cmd.status)}>{cmd.status}</Badge>
                      </div>
                    </div>
                    <p className="mt-1 truncate font-mono text-[10px] text-slate-500">
                      {cmd.cwd}
                      {cmd.started_at ? ` · ${cmd.started_at}` : ""}
                    </p>
                    {cmd.stderr_preview ? (
                      <pre className="mt-2 overflow-x-auto rounded bg-rose-950/30 p-2 font-mono text-[10px] text-rose-200">
                        {cmd.stderr_preview}
                      </pre>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Recent execution sessions"
            description="Latest tracked planning and verification runs."
            action={<Badge variant="muted">{executions.length}</Badge>}
          />
          <CardBody>
            {executions.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-400">
                No execution sessions recorded yet.
              </p>
            ) : (
              <ul className="space-y-2 text-xs">
                {executions.map((ex) => (
                  <li
                    key={ex.id}
                    className="rounded-md border border-white/10 bg-white/[0.02] p-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Link
                        href={`/execution/${ex.id}`}
                        className="truncate font-medium text-slate-100 hover:text-[#53DFFF]"
                      >
                        {ex.request_text || ex.id.slice(0, 8)}
                      </Link>
                      <Badge variant={statusVariant(ex.status)}>{ex.status}</Badge>
                    </div>
                    <p className="mt-1 font-mono text-[10px] text-slate-500">
                      mode: {ex.mode}
                      {ex.updated_at ? ` · ${ex.updated_at}` : ""}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>
    </Shell>
  );
}
