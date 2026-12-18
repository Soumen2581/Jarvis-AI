import Link from "next/link";
import { Shell } from "@/components/layout/shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type JarvisGitStatusResponse } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function GitPage() {
  let data: JarvisGitStatusResponse | null = null;
  let error: string | null = null;

  try {
    data = await api.jarvis.gitStatus();
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load repository status.";
  }

  const repos = data?.repositories ?? [];

  return (
    <Shell
      title="Git Activity"
      description="Live read-only branch status, uncommitted changes, and recent commits across registered DevOS projects."
    >
      {error ? (
        <Card className="mb-4 border-rose-500/30">
          <CardBody className="text-sm text-rose-300">{error}</CardBody>
        </Card>
      ) : null}

      {repos.length === 0 && !error ? (
        <Card>
          <CardBody className="space-y-2 py-8 text-center text-sm text-slate-400">
            <p>No active projects registered in DevOS yet.</p>
            <p>
              Add a project with its <code className="font-mono text-xs text-slate-200">local_path</code> on the{" "}
              <Link href="/projects" className="text-[#53DFFF] hover:underline">
                Projects
              </Link>{" "}
              page to inspect live repository state here.
            </p>
          </CardBody>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {repos.map((item) => {
            const r = item.repo;
            return (
              <Card key={item.project_id}>
                <CardHeader
                  title={item.name}
                  description={item.local_path || item.git_url || "No local path configured"}
                  action={
                    r.available ? (
                      <Badge variant={r.dirty ? "warning" : "success"}>
                        {r.dirty ? `${r.changed_count ?? 0} changed` : "clean"}
                      </Badge>
                    ) : (
                      <Badge variant="muted">unavailable</Badge>
                    )
                  }
                />
                <CardBody className="space-y-3 text-xs">
                  <div className="flex flex-wrap gap-2">
                    <Badge variant="info">
                      branch: {r.available ? r.branch : item.default_branch}
                    </Badge>
                    <Badge variant="muted">status: {item.status}</Badge>
                    {item.git_url ? (
                      <a
                        href={item.git_url}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-[11px] text-[#53DFFF] hover:underline"
                      >
                        remote ↗
                      </a>
                    ) : null}
                  </div>

                  {!r.available ? (
                    <p className="text-slate-400">{r.reason ?? "Repository cannot be inspected."}</p>
                  ) : (
                    <>
                      {r.dirty && r.changed_sample && r.changed_sample.length > 0 ? (
                        <div>
                          <p className="mb-1 font-medium text-slate-300">Working tree changes</p>
                          <ul className="space-y-0.5 rounded border border-white/10 bg-[#05070B]/70 p-2 font-mono text-[11px] text-amber-200">
                            {r.changed_sample.map((line, i) => (
                              <li key={`${item.project_id}-chg-${i}`} className="truncate">
                                {line}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : null}

                      {r.recent_commits && r.recent_commits.length > 0 ? (
                        <div>
                          <p className="mb-1 font-medium text-slate-300">Recent commits</p>
                          <ul className="space-y-1 font-mono text-[11px] text-slate-300">
                            {r.recent_commits.map((commit, i) => (
                              <li
                                key={`${item.project_id}-cmt-${i}`}
                                className="truncate rounded border border-white/5 bg-white/[0.02] px-2 py-1"
                              >
                                {commit}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ) : (
                        <p className="text-slate-400">No commits found.</p>
                      )}
                    </>
                  )}
                </CardBody>
              </Card>
            );
          })}
        </div>
      )}
    </Shell>
  );
}
