"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Label, Select, TextArea } from "@/components/ui/input";
import {
  api,
  type MemoryConflict,
  type MemoryDuplicateGroup,
  type MemoryEntry,
  type Project,
} from "@/lib/api";
import { formatDate } from "@/lib/status";

const CATEGORIES = [
  "personal_preference",
  "development_preference",
  "project_architecture",
  "project_decision",
  "project_history",
  "technical_knowledge",
  "workflow",
  "outstanding_task",
  "known_issue",
  "architecture",
  "convention",
  "dependency",
  "bug",
  "solution",
  "failure",
  "instruction",
  "other",
];

function statusVariant(status: string): "success" | "warning" | "danger" | "info" | "muted" {
  if (status === "approved") return "success";
  if (status === "candidate") return "warning";
  if (status === "rejected" || status === "superseded") return "danger";
  if (status === "archived") return "muted";
  return "info";
}

export function MemoryCenter({
  initialEntries,
  projects,
}: {
  initialEntries: MemoryEntry[];
  projects: Project[];
}) {
  const router = useRouter();
  const [entries, setEntries] = useState(initialEntries);
  const [projectId, setProjectId] = useState<string>("");
  const [status, setStatus] = useState<string>("");
  const [scope, setScope] = useState<string>("");
  const [query, setQuery] = useState("");
  const [searchHits, setSearchHits] = useState<
    Array<{
      memory: MemoryEntry;
      score: number;
      provenance: Record<string, unknown>;
    }> | null
  >(null);
  const [retrievalMode, setRetrievalMode] = useState<string | null>(null);
  const [duplicates, setDuplicates] = useState<MemoryDuplicateGroup[]>([]);
  const [conflicts, setConflicts] = useState<MemoryConflict[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [selected, setSelected] = useState<MemoryEntry | null>(null);

  const projectName = useMemo(
    () => Object.fromEntries(projects.map((p) => [p.id, p.name])),
    [projects],
  );

  async function refreshList() {
    const listed = await api.memory.list({
      projectId: projectId || undefined,
      status: status || undefined,
      scope: scope || undefined,
      includeGlobal: true,
    });
    setEntries(listed);
    setSearchHits(null);
  }

  async function onFilter() {
    setPending(true);
    setError(null);
    try {
      await refreshList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Filter failed");
    } finally {
      setPending(false);
    }
  }

  async function onSearch() {
    if (!query.trim()) return;
    setPending(true);
    setError(null);
    try {
      const result = await api.memory.search({
        query,
        project_id: projectId || undefined,
        include_global: true,
        limit: 30,
      });
      setSearchHits(
        result.hits.map((h) => ({
          memory: h.memory,
          score: h.score,
          provenance: h.provenance || {},
        })),
      );
      setRetrievalMode(result.retrieval_mode);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setPending(false);
    }
  }

  async function onCreate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    const memScope = String(form.get("scope") || "project");
    try {
      await api.memory.create({
        project_id: memScope === "project" ? String(form.get("project_id") || "") : null,
        scope: memScope,
        category: String(form.get("category") || "other"),
        title: String(form.get("title") || ""),
        content: String(form.get("content") || ""),
        status: String(form.get("as_candidate") === "on" ? "candidate" : "approved"),
        as_candidate: form.get("as_candidate") === "on",
        approve_global: memScope === "global",
        source: "user",
      });
      event.currentTarget.reset();
      await refreshList();
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setPending(false);
    }
  }

  async function act(id: string, action: "approve" | "reject" | "archive" | "restore" | "remove") {
    setPending(true);
    setError(null);
    try {
      if (action === "remove") await api.memory.remove(id);
      else await api.memory[action](id);
      await refreshList();
      setSelected(null);
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setPending(false);
    }
  }

  async function loadMaintenance() {
    setPending(true);
    setError(null);
    try {
      const [dups, conf] = await Promise.all([
        api.memory.duplicates(projectId || undefined),
        api.memory.conflicts(projectId || undefined),
      ]);
      setDuplicates(dups);
      setConflicts(conf);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Maintenance scan failed");
    } finally {
      setPending(false);
    }
  }

  async function onExport() {
    setPending(true);
    setError(null);
    setNotice(null);
    try {
      const payload = await api.memory.exportAll(projectId || undefined, true);
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `devos-memory-export-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice(`Exported ${payload.count} memory entries.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setPending(false);
    }
  }

  async function onArchiveExpired() {
    setPending(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.memory.prune(false);
      setNotice(`Archived ${res.archived} expired memory entries.`);
      if (res.archived > 0) await refreshList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Archive expired failed");
    } finally {
      setPending(false);
    }
  }

  const visible = searchHits ? searchHits.map((h) => h.memory) : entries;

  return (
    <div className="grid gap-4 xl:grid-cols-[320px_1fr_340px]">
      <Card>
        <CardHeader title="Add memory" description="Approved or candidate" />
        <CardBody>
          <form onSubmit={onCreate} className="space-y-3">
            <div>
              <Label htmlFor="scope">Scope</Label>
              <Select id="scope" name="scope" defaultValue="project">
                <option value="project">project</option>
                <option value="global">global (requires approval flag)</option>
              </Select>
            </div>
            <div>
              <Label htmlFor="project_id">Project</Label>
              <Select id="project_id" name="project_id" defaultValue={projects[0]?.id}>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <Label htmlFor="category">Category</Label>
              <Select id="category" name="category" defaultValue="project_decision">
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <Label htmlFor="title">Title</Label>
              <Input id="title" name="title" required />
            </div>
            <div>
              <Label htmlFor="content">Content</Label>
              <TextArea id="content" name="content" required />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-400">
              <input type="checkbox" name="as_candidate" />
              Save as candidate (requires approval)
            </label>
            <Button type="submit" disabled={pending || projects.length === 0}>
              {pending ? "Saving…" : "Save"}
            </Button>
          </form>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Memory Center"
          description="Persistent preferences, decisions, and history — live API data only"
        />
        <CardBody className="space-y-3">
          <div className="grid gap-2 md:grid-cols-4">
            <Select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
              <option value="">All projects</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
            <Select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">Any status</option>
              <option value="approved">approved</option>
              <option value="candidate">candidate</option>
              <option value="archived">archived</option>
              <option value="rejected">rejected</option>
              <option value="superseded">superseded</option>
            </Select>
            <Select value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="">Any scope</option>
              <option value="project">project</option>
              <option value="global">global</option>
            </Select>
            <Button type="button" onClick={onFilter} disabled={pending}>
              Filter
            </Button>
          </div>
          <div className="flex gap-2">
            <Input
              placeholder="Search memories…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <Button type="button" onClick={onSearch} disabled={pending}>
              Search
            </Button>
            <Button type="button" variant="secondary" onClick={loadMaintenance} disabled={pending}>
              Scan issues
            </Button>
            <Button type="button" variant="secondary" onClick={onArchiveExpired} disabled={pending}>
              Archive expired
            </Button>
            <Button type="button" variant="ghost" onClick={onExport} disabled={pending}>
              Export JSON
            </Button>
          </div>
          {notice ? <p className="text-xs text-emerald-300">{notice}</p> : null}
          {error ? <p className="text-sm text-rose-300">{error}</p> : null}
          {retrievalMode ? (
            <p className="text-xs text-slate-500">
              Retrieval mode: <span className="font-medium text-slate-300">{retrievalMode}</span>
              {retrievalMode.includes("fallback")
                ? " (embeddings unavailable — keyword used)"
                : ""}
            </p>
          ) : null}
          <div className="space-y-2">
            {visible.map((entry) => {
              const hit = searchHits?.find((h) => h.memory.id === entry.id);
              return (
              <button
                key={entry.id}
                type="button"
                onClick={() => setSelected(entry)}
                className="w-full rounded-md border border-slate-400/15 p-3 text-left hover:border-slate-400"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={statusVariant(entry.status)}>{entry.status}</Badge>
                  <Badge variant="info">{entry.category}</Badge>
                  <Badge variant="muted">{entry.scope}</Badge>
                  <span className="text-sm font-medium">{entry.title}</span>
                  {hit ? (
                    <span className="text-[11px] text-slate-500">
                      score {hit.score.toFixed(2)}
                      {typeof hit.provenance.keyword_score === "number"
                        ? ` · kw ${Number(hit.provenance.keyword_score).toFixed(2)}`
                        : ""}
                      {typeof hit.provenance.semantic_score === "number"
                        ? ` · sem ${Number(hit.provenance.semantic_score).toFixed(2)}`
                        : ""}
                    </span>
                  ) : null}
                </div>
                <p className="mt-2 line-clamp-2 text-sm text-slate-300">{entry.content}</p>
                <p className="mt-2 text-[11px] text-slate-500">
                  {(entry.project_id && projectName[entry.project_id]) || "global"} ·{" "}
                  source {entry.source}
                  {entry.source_ref ? ` (${entry.source_ref.slice(0, 8)}…)` : ""} ·{" "}
                  {entry.embedding_ref ? `emb ${entry.embedding_ref.slice(0, 14)}… · ` : ""}
                  {formatDate(entry.created_at)}
                </p>
              </button>
            );})}
            {visible.length === 0 ? (
              <p className="text-sm text-slate-500">No memory entries match.</p>
            ) : null}
          </div>
          {(duplicates.length > 0 || conflicts.length > 0) && (
            <div className="space-y-2 border-t border-slate-400/15 pt-3">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                Maintenance
              </p>
              {duplicates.map((g) => (
                <p key={g.fingerprint} className="text-xs text-amber-800">
                  Duplicate group {g.fingerprint}: {g.entries.length} entries
                </p>
              ))}
              {conflicts.map((c, idx) => (
                <p key={`${c.left.id}-${idx}`} className="text-xs text-rose-700">
                  Conflict: “{c.left.title}” vs “{c.right.title}” — {c.reason}
                </p>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Provenance & actions" />
        <CardBody className="space-y-3">
          {!selected ? (
            <p className="text-sm text-slate-500">Select a memory to inspect provenance.</p>
          ) : (
            <>
              <div className="space-y-1 text-sm">
                <p className="font-medium">{selected.title}</p>
                <p className="whitespace-pre-wrap text-slate-300">{selected.content}</p>
                <dl className="mt-3 space-y-1 text-[12px] text-slate-400">
                  <div>Status: {selected.status}</div>
                  <div>Verification: {selected.verification_status}</div>
                  <div>Confidence: {selected.confidence}</div>
                  <div>Source: {selected.source}</div>
                  <div>Source ref: {selected.source_ref || "—"}</div>
                  <div>Superseded by: {selected.superseded_by_id || "—"}</div>
                  <div>Expires: {selected.expires_at ? formatDate(selected.expires_at) : "—"}</div>
                  <div>Updated: {selected.updated_at ? formatDate(selected.updated_at) : "—"}</div>
                </dl>
              </div>
              <div className="flex flex-wrap gap-2">
                {selected.status === "candidate" || selected.status === "rejected" ? (
                  <Button type="button" onClick={() => act(selected.id, "approve")} disabled={pending}>
                    Approve
                  </Button>
                ) : null}
                {selected.status === "candidate" ? (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => act(selected.id, "reject")}
                    disabled={pending}
                  >
                    Reject
                  </Button>
                ) : null}
                {selected.status === "approved" ? (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => act(selected.id, "archive")}
                    disabled={pending}
                  >
                    Archive
                  </Button>
                ) : null}
                {selected.status === "archived" ? (
                  <Button type="button" onClick={() => act(selected.id, "restore")} disabled={pending}>
                    Restore
                  </Button>
                ) : null}
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => act(selected.id, "remove")}
                  disabled={pending}
                >
                  Delete
                </Button>
              </div>
            </>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
