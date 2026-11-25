import { Shell } from "@/components/layout/shell";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { api, type AgentDefinition } from "@/lib/api";


export default async function AgentsPage() {
  let agents: AgentDefinition[] = [];
  let error: string | null = null;
  try {
    agents = await api.agents.list();
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load agents";
  }

  return (
    <Shell
      title="Agent Management"
      description="Specialist definitions for the future orchestrator. Phase 1 does not execute agents."
    >
      {error ? (
        <Card>
          <CardBody>
            <p className="text-sm text-rose-600">{error}</p>
          </CardBody>
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {agents.map((agent) => (
            <Card key={agent.id}>
              <CardHeader
                title={agent.name}
                description={agent.role}
                action={
                  <Badge variant={agent.can_modify_files ? "warning" : "muted"}>
                    {agent.can_modify_files ? "writes" : "read-only"}
                  </Badge>
                }
              />
              <CardBody className="space-y-3 text-sm">
                <div>
                  <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                    Model tier
                  </p>
                  <p className="font-mono text-xs text-slate-700">{agent.preferred_model_tier}</p>
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                    Tools
                  </p>
                  <p className="text-xs text-slate-600">{agent.tools.join(", ")}</p>
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                    Permissions
                  </p>
                  <p className="text-xs text-slate-600">{agent.permissions.join(", ")}</p>
                </div>
                <p className="text-xs text-slate-500">{agent.failure_handling}</p>
              </CardBody>
            </Card>
          ))}
        </div>
      )}
    </Shell>
  );
}
