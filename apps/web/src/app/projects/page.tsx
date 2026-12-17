import { Shell } from "@/components/layout/shell";
import { ProjectForm } from "@/components/project-form";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type Project } from "@/lib/api";
import { formatDate } from "@/lib/status";


export default async function ProjectsPage() {
  let projects: Project[] = [];
  let error: string | null = null;
  try {
    projects = await api.projects.list();
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load projects";
  }

  return (
    <Shell
      title="Connected Projects"
      description="Register Git repositories DevOS will eventually operate on."
    >
      <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
        <Card>
          <CardHeader title="Register project" description="Persisted in PostgreSQL" />
          <CardBody>
            <ProjectForm />
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Projects" description={`${projects.length} registered`} />
          <CardBody className="p-0">
            {error ? (
              <p className="p-4 text-sm text-rose-300">{error}</p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-400/15 bg-slate-900/70 text-[11px] uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2 font-medium">Name</th>
                    <th className="px-4 py-2 font-medium">Git</th>
                    <th className="px-4 py-2 font-medium">Autonomy</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 font-medium">Created</th>
                  </tr>
                </thead>
                <tbody>
                  {projects.map((project) => (
                    <tr key={project.id} className="border-b border-slate-50 last:border-0">
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-100">{project.name}</div>
                        <div className="text-xs text-slate-500">
                          {project.description || "No description"}
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-slate-400">
                        {project.git_url || project.local_path || "—"}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant="info">Level {project.autonomy_level}</Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant="success">{project.status}</Badge>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-500">
                        {formatDate(project.created_at)}
                      </td>
                    </tr>
                  ))}
                  {projects.length === 0 && !error ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-10 text-center text-slate-500">
                        No projects yet.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            )}
          </CardBody>
        </Card>
      </div>
    </Shell>
  );
}
