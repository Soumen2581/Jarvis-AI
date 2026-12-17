"use client";

import { useCallback, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { api, type JarvisMCPControl, type JarvisMCPTool } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

type RiskFilter = "all" | JarvisMCPTool["risk_class"];

const RISK_FILTERS: { id: RiskFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "read_only", label: "Read-only" },
  { id: "reversible", label: "Reversible" },
  { id: "external_side_effect", label: "External" },
  { id: "destructive", label: "Destructive" },
];

function riskVariant(
  risk: JarvisMCPTool["risk_class"],
): "success" | "info" | "warning" | "danger" {
  if (risk === "read_only") return "success";
  if (risk === "reversible") return "info";
  if (risk === "external_side_effect") return "warning";
  return "danger";
}

export function MCPCenter({
  control: initialControl,
  error: initialError,
}: {
  control: JarvisMCPControl | null;
  error: string | null;
}) {
  const [control, setControl] = useState<JarvisMCPControl | null>(initialControl);
  const [error, setError] = useState<string | null>(initialError);
  const [refreshing, setRefreshing] = useState(false);
  const [query, setQuery] = useState("");
  const [riskFilter, setRiskFilter] = useState<RiskFilter>("all");
  const [expandedTool, setExpandedTool] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const next = await api.jarvis.mcp();
      setControl(next);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh MCP registry");
    } finally {
      setRefreshing(false);
    }
  }, []);

  const servers = control?.config.servers ?? [];
  const tools = useMemo(() => control?.tools ?? [], [control?.tools]);

  const filteredTools = useMemo(() => {
    const q = query.trim().toLowerCase();
    return tools.filter((t) => {
      if (riskFilter !== "all" && t.risk_class !== riskFilter) return false;
      if (!q) return true;
      return (
        t.name.toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q) ||
        (t.server ?? "").toLowerCase().includes(q)
      );
    });
  }, [tools, query, riskFilter]);

  if (error) {
    return (
      <Card>
        <CardBody className="flex items-center justify-between gap-3">
          <p className="text-sm text-rose-300">{error}</p>
          <Button variant="ghost" size="sm" onClick={() => void refresh()} disabled={refreshing}>
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
            Retry
          </Button>
        </CardBody>
      </Card>
    );
  }

  const isHermes = control?.active_runtime === "hermes";
  const ownerLabel = isHermes ? "Hermes" : "OpenJarvis";
  const ownerStatus = isHermes
    ? (control?.hermes_status ?? "offline")
    : (control?.openjarvis_status ?? "offline");

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title={`Central MCP Registry (Owned by ${ownerLabel})`}
          description={control?.config.config_path ?? ".envs/hermes-home/config.yaml"}
          action={
            <div className="flex items-center gap-2">
              <Badge
                variant={
                  ownerStatus === "ok"
                    ? "success"
                    : ownerStatus === "disabled"
                      ? "muted"
                      : "danger"
                }
              >
                {ownerLabel}: {ownerStatus}
              </Badge>
              <Button variant="ghost" size="sm" onClick={() => void refresh()} disabled={refreshing}>
                <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
                Refresh
              </Button>
            </div>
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
                      {srv.tool_count > 0 ? ` · ${srv.tool_count} tools` : ""}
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
          action={
            <Badge variant="muted">
              {filteredTools.length} / {tools.length}
            </Badge>
          }
        />
        <CardBody className="space-y-4">
          {tools.length > 0 ? (
            <div className="flex flex-wrap items-center gap-2">
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Filter tools by name, description, or server..."
                className="min-w-[220px] flex-1"
              />
              <div className="flex flex-wrap gap-1.5">
                {RISK_FILTERS.map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setRiskFilter(f.id)}
                    className={`rounded-md border px-2.5 py-1 text-xs transition ${
                      riskFilter === f.id
                        ? "border-sky-400/50 bg-sky-500/15 text-sky-200"
                        : "border-slate-400/15 bg-slate-900/60 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {filteredTools.length === 0 ? (
            <p className="text-xs text-slate-400">
              {tools.length === 0
                ? (control?.detail ?? `No tools discovered from ${ownerLabel}.`)
                : "No tools match the current filter."}
            </p>
          ) : (
            <div className="divide-y divide-slate-400/10 text-xs">
              {filteredTools.map((tool) => {
                const open = expandedTool === tool.name;
                return (
                  <div key={tool.name} className="py-2.5">
                    <button
                      type="button"
                      onClick={() => setExpandedTool(open ? null : tool.name)}
                      className="flex w-full flex-wrap items-center justify-between gap-2 text-left"
                    >
                      <div className="flex min-w-0 items-start gap-1.5">
                        {open ? (
                          <ChevronDown className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                        ) : (
                          <ChevronRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                        )}
                        <div className="min-w-0">
                          <p className="font-mono text-slate-100">{tool.name}</p>
                          {tool.description ? (
                            <p className="text-slate-400">{tool.description}</p>
                          ) : null}
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant={riskVariant(tool.risk_class)}>{tool.risk_class}</Badge>
                        <Badge variant="muted">{tool.required_permission}</Badge>
                        <Badge variant="muted">{tool.timeout_seconds}s</Badge>
                        {tool.requires_approval ? <Badge variant="warning">approval</Badge> : null}
                        {tool.status === "disabled" ? <Badge variant="danger">disabled</Badge> : null}
                      </div>
                    </button>
                    {open ? (
                      <div className="mt-2 space-y-1.5 pl-5">
                        {tool.server ? (
                          <p className="font-mono text-[11px] text-slate-400">
                            server: {tool.server}
                          </p>
                        ) : null}
                        <pre className="max-h-56 overflow-auto rounded-lg border border-slate-400/15 bg-slate-950/85 p-2.5 font-mono text-[11px] text-slate-300">
                          {JSON.stringify(tool.input_schema ?? {}, null, 2)}
                        </pre>
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
