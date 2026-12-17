"use client";

import type { JarvisMCPControl, JarvisMCPTool } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";

function riskVariant(
  risk: JarvisMCPTool["risk_class"],
): "success" | "info" | "warning" | "danger" {
  if (risk === "read_only") return "success";
  if (risk === "reversible") return "info";
  if (risk === "external_side_effect") return "warning";
  return "danger";
}

export function MCPCenter({
  control,
  error,
}: {
  control: JarvisMCPControl | null;
  error: string | null;
}) {
  if (error) {
    return (
      <Card>
        <CardBody>
          <p className="text-sm text-rose-300">{error}</p>
        </CardBody>
      </Card>
    );
  }

  const servers = control?.config.servers ?? [];
  const tools = control?.tools ?? [];

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Central MCP Registry (Owned by OpenJarvis)"
          description={control?.config.config_path ?? "config/openjarvis/mcp_servers.json"}
          action={
            <Badge
              variant={
                control?.openjarvis_status === "ok"
                  ? "success"
                  : control?.openjarvis_status === "disabled"
                    ? "muted"
                    : "danger"
              }
            >
              OpenJarvis: {control?.openjarvis_status ?? "offline"}
            </Badge>
          }
        />
        <CardBody>
          {control?.config.note ? (
            <p className="text-xs text-slate-400">{control.config.note}</p>
          ) : null}
          {servers.length === 0 ? (
            <p className="mt-2 text-xs text-slate-400">
              No MCP servers configured. DevOS never opens duplicate MCP connections.
            </p>
          ) : (
            <div className="divide-y divide-slate-400/10 text-sm">
              {servers.map((srv) => (
                <div key={srv.name} className="flex items-center justify-between gap-3 py-2.5">
                  <div>
                    <p className="font-mono text-xs text-slate-100">{srv.name}</p>
                    <p className="font-mono text-[11px] text-slate-400">
                      {srv.transport} · {srv.command_or_url ?? "—"}
                    </p>
                  </div>
                  <Badge variant={srv.enabled ? "info" : "muted"}>
                    {srv.enabled ? srv.status : "disabled"}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Discovered Tools & Permission Gates"
          description="Four-level risk classification enforced by DevOS before execution."
        />
        <CardBody>
          {tools.length === 0 ? (
            <p className="text-xs text-slate-400">
              {control?.detail ?? "No tools discovered from OpenJarvis."}
            </p>
          ) : (
            <div className="divide-y divide-slate-400/10 text-xs">
              {tools.map((tool) => (
                <div
                  key={tool.name}
                  className="flex flex-wrap items-center justify-between gap-2 py-2.5"
                >
                  <div className="min-w-0">
                    <p className="font-mono text-slate-100">{tool.name}</p>
                    {tool.description ? (
                      <p className="text-slate-400">{tool.description}</p>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={riskVariant(tool.risk_class)}>{tool.risk_class}</Badge>
                    <Badge variant="muted">{tool.required_permission}</Badge>
                    {tool.requires_approval ? <Badge variant="warning">approval</Badge> : null}
                    {tool.status === "disabled" ? <Badge variant="danger">disabled</Badge> : null}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
