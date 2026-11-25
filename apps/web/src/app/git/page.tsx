import { PhasePlaceholder } from "@/components/phase-placeholder";
import { api, type Project } from "@/lib/api";


export default async function GitPage() {
  let projects: Project[] = [];
  try {
    projects = await api.projects.list();
  } catch {
    projects = [];
  }

  return (
    <PhasePlaceholder
      title="Git Activity"
      description="Branches, commits, and pull requests created by DevOS."
      phaseNote="GitHub integration is Phase 6. Registered remotes are listed from the projects table."
    >
      {projects.length === 0 ? (
        <p>No repositories registered.</p>
      ) : (
        <ul className="space-y-2">
          {projects.map((project) => (
            <li key={project.id} className="font-mono text-xs">
              {project.name}: {project.git_url || project.local_path || "no remote"} (branch{" "}
              {project.default_branch})
            </li>
          ))}
        </ul>
      )}
    </PhasePlaceholder>
  );
}
