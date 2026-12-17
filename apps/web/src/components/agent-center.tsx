"use client";

import { useState } from "react";
import { Send } from "lucide-react";
import {
  api,
  type AgentDefinition,
  type JarvisAgentsCatalog,
  type JarvisTracesResponse,
} from "@/lib/api";
import SpotlightCard from "@/components/reactbits/SpotlightCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export function AgentCenter({
  initialCatalog,
  initialTraces,
  engineeringAgents,
  error,
}: {
  initialCatalog: JarvisAgentsCatalog | null;
  initialTraces: JarvisTracesResponse | null;
  engineeringAgents: AgentDefinition[];
  error: string | null;
}) {
  const [selectedId, setSelectedId] = useState<string>("assistant_agent");
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [reply, setReply] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);

  const catalog = initialCatalog;
  const traces = initialTraces?.traces ?? [];
  const online = catalog?.openjarvis_status === "ok";

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!message.trim()) return;
    setSending(true);
    setSendError(null);
    setReply(null);
    try {
      const res = await api.jarvis.messageAgent(selectedId, message.trim());
      setReply(JSON.stringify(res, null, 2));
    } catch (err) {
      setSendError(err instanceof Error ? err.message : "Agent request failed");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-6">
      {error ? (
        <Card>
          <CardBody>
            <p className="text-sm text-rose-300">{error}</p>
          </CardBody>
        </Card>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">JARVIS Custom & OpenJarvis Agents</h2>
          <p className="text-xs text-slate-400">
            {catalog?.detail ?? "Registered via packages/devos-agents into OpenJarvis AgentRegistry."}
          </p>
        </div>
        <Badge variant={online ? "success" : catalog?.openjarvis_status === "disabled" ? "muted" : "danger"}>
          OpenJarvis: {catalog?.openjarvis_status ?? "offline"}
        </Badge>
      </div>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {(catalog?.agents ?? []).map((agent) => {
          const isLive = Boolean(agent.metadata?.live);
          const tier = String(agent.metadata?.preferred_tier ?? "standard");
          const isSelected = selectedId === agent.id;
          return (
            <SpotlightCard
              key={agent.id}
              theme="dark"
              spotlightColor="rgba(56, 189, 248, 0.14)"
              onClick={() => setSelectedId(agent.id)}
              className={`cursor-pointer rounded-xl border p-4 transition ${
                isSelected
                  ? "border-sky-400/50 bg-[#0d182d]/90"
                  : "border-slate-400/15 bg-[#0b1222]/75"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-sm font-semibold text-slate-100">{agent.name}</p>
                  <p className="font-mono text-[11px] text-slate-400">{agent.id}</p>
                </div>
                <div className="flex gap-1">
                  <Badge variant={tier === "reasoning" ? "violet" : tier === "fast" ? "info" : "default"}>
                    {tier}
                  </Badge>
                  <Badge variant={isLive ? "success" : "muted"}>
                    {isLive ? agent.status : "blueprint"}
                  </Badge>
                </div>
              </div>
              {agent.description ? (
                <p className="mt-2.5 text-xs leading-relaxed text-slate-300">{agent.description}</p>
              ) : null}
              <p className="mt-3 font-mono text-[11px] text-slate-400">
                tools: {agent.tools.length > 0 ? agent.tools.join(", ") : "none"}
              </p>
            </SpotlightCard>
          );
        })}
      </div>

      <Card>
        <CardHeader
          title={`Invoke Agent · ${selectedId}`}
          description="Requires OpenJarvis running with OPENJARVIS_ENABLED=true and operator role."
        />
        <CardBody className="space-y-3">
          <form onSubmit={handleRun} className="flex gap-2">
            <Input
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder={`Send a message to ${selectedId}...`}
              disabled={!online || sending}
            />
            <Button type="submit" disabled={!online || sending || !message.trim()}>
              <Send className="h-3.5 w-3.5" /> {sending ? "Running..." : "Send"}
            </Button>
          </form>
          {sendError ? <p className="text-xs text-rose-300">{sendError}</p> : null}
          {reply ? (
            <pre className="max-h-64 overflow-auto rounded-lg border border-slate-400/15 bg-slate-950/80 p-3 font-mono text-xs text-slate-200">
              {reply}
            </pre>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Recent Execution Traces"
          description="Proxied from OpenJarvis /v1/traces."
        />
        <CardBody>
          {traces.length === 0 ? (
            <p className="text-xs text-slate-400">
              {initialTraces?.detail ?? "No traces recorded yet."}
            </p>
          ) : (
            <div className="divide-y divide-slate-400/10 text-xs">
              {traces.map((t) => (
                <div key={t.trace_id} className="flex items-center justify-between gap-3 py-2">
                  <span className="font-mono text-slate-200">{t.trace_id}</span>
                  <span className="text-slate-400">{t.agent_id ?? "—"}</span>
                  <span className="font-mono text-slate-400">
                    {t.duration_ms != null ? `${t.duration_ms} ms` : "—"}
                  </span>
                  <Badge variant={t.status === "ok" ? "success" : "muted"}>{t.status}</Badge>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      {engineeringAgents.length > 0 ? (
        <div className="space-y-3">
          <h2 className="text-sm font-semibold text-slate-100">
            DevOS Specialist Engineering Catalog
          </h2>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {engineeringAgents.map((agent) => (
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
                <CardBody className="space-y-1.5 text-xs text-slate-400">
                  <p>
                    <span className="text-slate-300">Tier:</span>{" "}
                    <span className="font-mono">{agent.preferred_model_tier}</span>
                  </p>
                  <p>
                    <span className="text-slate-300">Tools:</span> {agent.tools.join(", ")}
                  </p>
                </CardBody>
              </Card>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
