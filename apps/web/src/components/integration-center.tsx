"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Label, Select, TextArea } from "@/components/ui/input";
import {
  api,
  type IntegrationAudit,
  type IntegrationCredentialMeta,
  type IntegrationStatus,
} from "@/lib/api";
import { formatDate } from "@/lib/status";

export function IntegrationCenter({
  initialIntegrations,
  initialActivity,
}: {
  initialIntegrations: IntegrationStatus[];
  initialActivity: IntegrationAudit[];
}) {
  const router = useRouter();
  const [integrations, setIntegrations] = useState(initialIntegrations);
  const [activity, setActivity] = useState(initialActivity);
  const [credentials, setCredentials] = useState<IntegrationCredentialMeta[]>([]);
  const [selectedId, setSelectedId] = useState(integrations[0]?.integration_id ?? "github");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [invokeResult, setInvokeResult] = useState<string | null>(null);

  const selected = integrations.find((i) => i.integration_id === selectedId) ?? null;

  useEffect(() => {
    if (selectedId !== "github") {
      setCredentials([]);
      return;
    }
    void api.integrations
      .credentials("github")
      .then(setCredentials)
      .catch(() => setCredentials([]));
  }, [selectedId]);

  async function refresh() {
    const [list, acts] = await Promise.all([
      api.integrations.list(),
      api.integrations.activity(),
    ]);
    setIntegrations(list);
    setActivity(acts);
    if (selectedId === "github") {
      try {
        setCredentials(await api.integrations.credentials("github"));
      } catch {
        setCredentials([]);
      }
    } else {
      setCredentials([]);
    }
  }

  async function onConnect(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    setPending(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    try {
      await api.integrations.connect(selected.integration_id, {
        secret: String(form.get("secret") || ""),
        scopes: String(form.get("scopes") || ""),
      });
      event.currentTarget.reset();
      await refresh();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connect failed");
    } finally {
      setPending(false);
    }
  }

  async function onInvoke(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    setPending(true);
    setError(null);
    setInvokeResult(null);
    const form = new FormData(event.currentTarget);
    const capability = String(form.get("capability_id") || "");
    let argumentsJson: Record<string, unknown> = {};
    try {
      argumentsJson = JSON.parse(String(form.get("arguments") || "{}"));
    } catch {
      setError("Arguments must be valid JSON");
      setPending(false);
      return;
    }
    try {
      const result = await api.integrations.invoke(selected.integration_id, {
        capability_id: capability,
        arguments: argumentsJson,
        approved: form.get("approved") === "on",
        dry_run: form.get("dry_run") === "on",
      });
      setInvokeResult(JSON.stringify(result, null, 2));
      await refresh();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invoke failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[280px_1fr_340px]">
      <Card>
        <CardHeader title="Integrations" description="Live connection status" />
        <CardBody className="space-y-2">
          {integrations.map((item) => (
            <button
              key={item.integration_id}
              type="button"
              onClick={() => setSelectedId(item.integration_id)}
              className="w-full rounded-md border border-slate-400/15 p-3 text-left hover:border-slate-400"
            >
              <div className="flex items-center gap-2">
                <Badge variant={item.connected ? "success" : "muted"}>
                  {item.connected ? "connected" : "disconnected"}
                </Badge>
                <Badge variant={item.enabled ? "info" : "warning"}>
                  {item.enabled ? "enabled" : "disabled"}
                </Badge>
              </div>
              <p className="mt-2 text-sm font-medium">{item.display_name}</p>
              <p className="mt-1 text-[11px] text-slate-500">{item.message}</p>
            </button>
          ))}
          {integrations.length === 0 ? (
            <p className="text-sm text-slate-500">No integrations registered.</p>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title={selected?.display_name ?? "Integration"}
          description={selected?.message}
        />
        <CardBody className="space-y-4">
          {error ? <p className="text-sm text-rose-300">{error}</p> : null}
          {selected ? (
            <>
              <div>
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  Capabilities
                </p>
                <ul className="mt-2 space-y-1">
                  {selected.capabilities.map((cap) => (
                    <li key={cap.id} className="flex flex-wrap items-center gap-2 text-sm">
                      <Badge variant={cap.read_only ? "info" : "warning"}>
                        {cap.read_only ? "read" : "write"}
                      </Badge>
                      {cap.requires_approval ? <Badge variant="danger">approval</Badge> : null}
                      {!cap.enabled ? <Badge variant="muted">off</Badge> : null}
                      <span className="font-mono text-xs">{cap.id}</span>
                      <span className="text-slate-400">{cap.name}</span>
                    </li>
                  ))}
                </ul>
              </div>

              {selected.integration_id === "github" ? (
                <>
                  <form onSubmit={onConnect} className="space-y-2 rounded-md border border-slate-400/15 p-3">
                    <p className="text-sm font-medium">Connect / rotate token</p>
                    <p className="text-[11px] text-slate-500">
                      Token is encrypted at rest. It is never shown again or returned by the API.
                    </p>
                    <div>
                      <Label htmlFor="secret">GitHub token</Label>
                      <Input id="secret" name="secret" type="password" required autoComplete="off" />
                    </div>
                    <div>
                      <Label htmlFor="scopes">Declared scopes (metadata)</Label>
                      <Input id="scopes" name="scopes" placeholder="repo,read:org" />
                    </div>
                    <Button type="submit" disabled={pending}>
                      {pending ? "Saving…" : "Store encrypted token"}
                    </Button>
                  </form>
                  {credentials.length > 0 ? (
                    <div className="space-y-2 rounded-md border border-slate-400/15 p-3">
                      <p className="text-sm font-medium">Stored credentials</p>
                      {credentials.map((cred) => (
                        <div
                          key={cred.id}
                          className="flex items-center justify-between gap-2 text-xs"
                        >
                          <span className="font-mono">
                            {cred.token_prefix}… · {cred.scopes || "no scopes declared"}
                          </span>
                          <Button
                            type="button"
                            variant="secondary"
                            disabled={pending}
                            onClick={async () => {
                              setPending(true);
                              setError(null);
                              try {
                                await api.integrations.revoke("github", cred.id);
                                await refresh();
                                router.refresh();
                              } catch (err) {
                                setError(
                                  err instanceof Error ? err.message : "Revoke failed",
                                );
                              } finally {
                                setPending(false);
                              }
                            }}
                          >
                            Disconnect
                          </Button>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </>
              ) : null}

              <form onSubmit={onInvoke} className="space-y-2 rounded-md border border-slate-400/15 p-3">
                <p className="text-sm font-medium">Invoke capability</p>
                <div>
                  <Label htmlFor="capability_id">Capability</Label>
                  <Select
                    id="capability_id"
                    name="capability_id"
                    defaultValue={selected.capabilities[0]?.id}
                  >
                    {selected.capabilities.map((cap) => (
                      <option key={cap.id} value={cap.id}>
                        {cap.id}
                      </option>
                    ))}
                  </Select>
                </div>
                <div>
                  <Label htmlFor="arguments">Arguments (JSON)</Label>
                  <TextArea
                    id="arguments"
                    name="arguments"
                    defaultValue={
                      selected.integration_id === "browser"
                        ? '{"url":"https://example.com"}'
                        : '{"per_page":5}'
                    }
                  />
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-400">
                  <input type="checkbox" name="dry_run" defaultChecked />
                  Dry run
                </label>
                <label className="flex items-center gap-2 text-xs text-slate-400">
                  <input type="checkbox" name="approved" />
                  Explicit human approval for write/consequential actions
                </label>
                <Button type="submit" disabled={pending}>
                  {pending ? "Running…" : "Invoke"}
                </Button>
              </form>
              {invokeResult ? (
                <pre className="max-h-64 overflow-auto rounded-md bg-slate-950 p-3 text-[11px] text-slate-100">
                  {invokeResult}
                </pre>
              ) : null}
            </>
          ) : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Recent activity" description="Audit trail (redacted)" />
        <CardBody className="space-y-2">
          {activity.map((row) => (
            <div key={row.id} className="rounded-md border border-slate-400/15 p-2 text-xs">
              <div className="flex items-center gap-2">
                <Badge
                  variant={
                    row.status === "succeeded"
                      ? "success"
                      : row.status === "denied"
                        ? "warning"
                        : "danger"
                  }
                >
                  {row.status}
                </Badge>
                <span className="font-mono">
                  {row.integration_id}.{row.capability_id}
                </span>
              </div>
              <p className="mt-1 text-slate-400">{row.message}</p>
              {row.error ? <p className="text-rose-300">{row.error}</p> : null}
              <p className="mt-1 text-[10px] text-slate-400">{formatDate(row.created_at)}</p>
            </div>
          ))}
          {activity.length === 0 ? (
            <p className="text-sm text-slate-500">No integration activity yet.</p>
          ) : null}
        </CardBody>
      </Card>
    </div>
  );
}
