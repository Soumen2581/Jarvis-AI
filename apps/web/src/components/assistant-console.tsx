"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Check, Copy } from "lucide-react";
import ReactMarkdown from "react-markdown";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Label, Select, TextArea } from "@/components/ui/input";
import {
  API_URL,
  api,
  type AssistantInbox,
  type Conversation,
  type ConversationMessage,
  type Project,
} from "@/lib/api";

function uid() {
  return crypto.randomUUID();
}

type StreamPhase = string | null;

export function AssistantConsole({
  projects,
  initialPrompt = "",
  initialConversationId,
}: {
  projects: Project[];
  initialPrompt?: string;
  initialConversationId?: string;
}) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(initialConversationId ?? null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [projectId, setProjectId] = useState(projects[0]?.id ?? "");
  const [draft, setDraft] = useState(initialPrompt);
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<StreamPhase>(null);
  const [error, setError] = useState<string | null>(null);
  const [inbox, setInbox] = useState<AssistantInbox | null>(null);
  const [confirmExec, setConfirmExec] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const lastRequestId = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const syncConversationUrl = useCallback((id: string | null) => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("c", id);
    else url.searchParams.delete("c");
    window.history.replaceState({}, "", url.toString());
  }, []);

  const copyMessage = useCallback(async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1500);
    } catch {
      // clipboard denied or unavailable
    }
  }, []);

  const refreshList = useCallback(async () => {
    const rows = await api.assistant.listConversations(projectId || undefined);
    setConversations(rows);
  }, [projectId]);

  const refreshInbox = useCallback(async () => {
    const data = await api.assistant.inbox(projectId || undefined);
    setInbox(data);
  }, [projectId]);

  const loadConversation = useCallback(async (id: string) => {
    const conv = await api.assistant.getConversation(id);
    setActiveId(conv.id);
    syncConversationUrl(conv.id);
    setMessages(conv.messages || []);
  }, [syncConversationUrl]);

  useEffect(() => {
    if (!initialConversationId) return;
    let cancelled = false;
    (async () => {
      try {
        const conv = await api.assistant.getConversation(initialConversationId);
        if (cancelled) return;
        setActiveId(conv.id);
        syncConversationUrl(conv.id);
        setMessages(conv.messages || []);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to restore conversation");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [initialConversationId, syncConversationUrl]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const rows = await api.assistant.listConversations(projectId || undefined);
        if (!cancelled) setConversations(rows);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to list conversations");
        }
      }
      try {
        const data = await api.assistant.inbox(projectId || undefined);
        if (!cancelled) setInbox(data);
      } catch {
        // ignore inbox refresh failure on initial load
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, phase]);

  async function startNew() {
    setError(null);
    try {
      const conv = await api.assistant.createConversation({
        project_id: projectId || undefined,
      });
      setActiveId(conv.id);
      syncConversationUrl(conv.id);
      setMessages([]);
      await refreshList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create conversation");
    }
  }

  async function ensureConversation(): Promise<string> {
    if (activeId) return activeId;
    const conv = await api.assistant.createConversation({
      project_id: projectId || undefined,
    });
    setActiveId(conv.id);
    syncConversationUrl(conv.id);
    await refreshList();
    return conv.id;
  }

  async function sendMessage() {
    const text = draft.trim();
    if (!text || busy) return;
    setError(null);
    setBusy(true);
    setPhase("accepted");
    const clientRequestId = lastRequestId.current ?? uid();
    lastRequestId.current = clientRequestId;

    const optimisticUser: ConversationMessage = {
      id: `local-${uid()}`,
      sequence: (messages[messages.length - 1]?.sequence ?? 0) + 1,
      role: "user",
      content: text,
      status: "completed",
      requires_approval: false,
      pending_action: {},
      intent_route: {},
      memory_titles: [],
      voice_turn_id: null,
      execution_session_id: null,
      recommendation_id: null,
      error: null,
      created_at: new Date().toISOString(),
      finished_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setDraft("");

    const streamMsgId = `local-stream-${uid()}`;
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const conversationId = await ensureConversation();
      const res = await fetch(
        `${API_URL}/api/v1/assistant/conversations/${conversationId}/messages`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "include",
          signal: controller.signal,
          body: JSON.stringify({
            text,
            client_request_id: clientRequestId,
            confirm_execution: confirmExec,
            stream: true,
          }),
        },
      );
      if (!res.ok || !res.body) {
        const body = await res.text();
        throw new Error(body || `Request failed (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let streamStarted = false;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() ?? "";
        for (const chunk of chunks) {
          const lines = chunk.split("\n");
          let event = "message";
          let data = "";
          for (const line of lines) {
            if (line.startsWith("event:")) event = line.slice(6).trim();
            if (line.startsWith("data:")) data += line.slice(5).trim();
          }
          if (!data) continue;
          const parsed = JSON.parse(data) as Record<string, unknown>;
          if (event === "status") {
            setPhase(String(parsed.phase ?? "working"));
          } else if (event === "delta") {
            const token = typeof parsed.delta === "string" ? parsed.delta : "";
            if (!token) continue;
            if (!streamStarted) {
              streamStarted = true;
              const placeholder: ConversationMessage = {
                id: streamMsgId,
                sequence: optimisticUser.sequence + 1,
                role: "assistant",
                content: token,
                status: "streaming",
                requires_approval: false,
                pending_action: {},
                intent_route: {},
                memory_titles: [],
                voice_turn_id: null,
                execution_session_id: null,
                recommendation_id: null,
                error: null,
                runtime: typeof parsed.runtime === "string" ? parsed.runtime : null,
                model: typeof parsed.model === "string" ? parsed.model : null,
                created_at: new Date().toISOString(),
                finished_at: null,
              };
              setMessages((prev) => [...prev, placeholder]);
            } else {
              setMessages((prev) =>
                prev.map((m) => (m.id === streamMsgId ? { ...m, content: m.content + token } : m)),
              );
            }
          } else if (event === "message") {
            await loadConversation(conversationId);
            lastRequestId.current = null;
          } else if (event === "error") {
            throw new Error(String(parsed.detail ?? "Stream error"));
          } else if (event === "done") {
            setPhase(null);
          }
        }
      }
      setConfirmExec(false);
      await refreshList();
      await refreshInbox();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) => (m.id === streamMsgId ? { ...m, status: "cancelled" } : m)),
        );
      } else {
        setMessages((prev) => prev.filter((m) => m.id !== streamMsgId));
        setError(err instanceof Error ? err.message : "Send failed");
      }
    } finally {
      abortRef.current = null;
      setBusy(false);
      setPhase(null);
    }
  }

  function stopStreaming() {
    abortRef.current?.abort();
    void api.jarvis.interrupt().catch(() => null);
    setBusy(false);
    setPhase(null);
  }

  async function approveExecution(executionId: string) {
    setError(null);
    try {
      await api.executions.approve(executionId);
      await refreshInbox();
      if (activeId) await loadConversation(activeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approve failed");
    }
  }

  async function rejectExecution(executionId: string) {
    setError(null);
    try {
      await api.executions.reject(executionId);
      await refreshInbox();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reject failed");
    }
  }

  function prepareConfirmPlan(message: ConversationMessage) {
    const payload = message.pending_action as {
      kind?: string;
      payload?: { request_text?: string };
    };
    if (payload.kind !== "execution_plan") return;
    const text =
      payload.payload?.request_text ||
      messages.filter((m) => m.role === "user").slice(-1)[0]?.content;
    if (!text) return;
    setConfirmExec(true);
    setDraft(text);
    lastRequestId.current = uid();
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[240px_1fr_280px]">
      <Card className="h-[calc(100vh-10rem)] overflow-hidden">
        <CardHeader
          title="Conversations"
          action={
            <Button type="button" size="sm" onClick={() => void startNew()}>
              New
            </Button>
          }
        />
        <CardBody className="space-y-3 overflow-y-auto">
          <div>
            <Label htmlFor="asst-project">Project</Label>
            <Select
              id="asst-project"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setActiveId(null);
                setMessages([]);
              }}
            >
              <option value="">No project</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </div>
          <ul className="space-y-1">
            {conversations.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => void loadConversation(c.id)}
                  className={`w-full rounded-md px-2 py-1.5 text-left text-sm transition ${
                    activeId === c.id
                      ? "border border-sky-400/40 bg-sky-500/20 text-sky-100"
                      : "text-slate-300 hover:bg-white/5"
                  }`}
                >
                  <div className="truncate font-medium">{c.title}</div>
                  <div className="text-[11px] opacity-70">{c.channel}</div>
                </button>
              </li>
            ))}
            {conversations.length === 0 ? (
              <li className="text-xs text-slate-500">No conversations yet.</li>
            ) : null}
          </ul>
        </CardBody>
      </Card>

      <Card className="flex h-[calc(100vh-15.5rem)] min-h-[480px] flex-col overflow-hidden">
        <CardHeader
          title="Assistant"
          description={
            phase
              ? `Streaming · ${phase}`
              : busy
                ? "Working…"
                : "Persistent thread into IntentRouter, memory, and approvals"
          }
        />
        <CardBody className="flex flex-1 flex-col gap-3 overflow-hidden">
          {error ? <p className="text-sm text-rose-300">{error}</p> : null}
          <div className="flex-1 space-y-3 overflow-y-auto pr-1">
            {messages.map((m) => (
              <div
                key={m.id}
                className={`rounded-lg px-3 py-2 text-sm ${
                  m.role === "user"
                    ? "ml-8 border border-sky-400/25 bg-sky-500/15 text-slate-100"
                    : "mr-8 border border-slate-400/15 bg-slate-900/80 text-slate-200"
                }`}
              >
                <div className="mb-1 flex flex-wrap items-center gap-2 text-[11px] uppercase tracking-wide opacity-70">
                  <span>{m.role}</span>
                  {m.status !== "completed" ? <Badge variant="warning">{m.status}</Badge> : null}
                  {m.requires_approval ? <Badge variant="info">Needs approval</Badge> : null}
                  {m.role === "assistant" && m.runtime ? (
                    <Badge variant="info">
                      {m.runtime}
                      {m.model ? ` · ${m.model}` : ""}
                    </Badge>
                  ) : null}
                  {m.role === "assistant" && m.intent_route?.action ? (
                    <Badge variant="muted">
                      {String(m.intent_route.action)}
                      {m.intent_route.routing_source
                        ? ` · ${String(m.intent_route.routing_source)}`
                        : ""}
                    </Badge>
                  ) : null}
                  {m.content ? (
                    <button
                      type="button"
                      onClick={() => void copyMessage(m.id, m.content)}
                      className="ml-auto inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] text-slate-400 transition hover:bg-slate-800/80 hover:text-slate-100"
                      title="Copy message"
                    >
                      {copiedId === m.id ? (
                        <>
                          <Check className="h-3 w-3 text-emerald-400" /> Copied
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" /> Copy
                        </>
                      )}
                    </button>
                  ) : null}
                </div>
                {m.role === "assistant" ? (
                  <div className="space-y-2 leading-relaxed [&_a]:text-sky-300 [&_a]:underline [&_code]:rounded [&_code]:bg-slate-950/80 [&_code]:px-1 [&_code]:py-0.5 [&_code]:font-mono [&_code]:text-xs [&_code]:text-sky-200 [&_h1]:text-base [&_h1]:font-semibold [&_h2]:text-sm [&_h2]:font-semibold [&_h3]:text-sm [&_h3]:font-medium [&_li]:ml-4 [&_ol]:list-decimal [&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:border [&_pre]:border-slate-400/15 [&_pre]:bg-slate-950/90 [&_pre]:p-2.5 [&_pre_code]:bg-transparent [&_pre_code]:p-0 [&_ul]:list-disc">
                    <ReactMarkdown>{m.content}</ReactMarkdown>
                  </div>
                ) : (
                  <p className="whitespace-pre-wrap">{m.content}</p>
                )}
                {m.role === "assistant" && m.intent_route?.rationale ? (
                  <p className="mt-1 text-[11px] text-slate-400">
                    Routing: {String(m.intent_route.rationale)}
                    {typeof m.intent_route.confidence === "number"
                      ? ` (${Math.round(Number(m.intent_route.confidence) * 100)}%)`
                      : ""}
                  </p>
                ) : null}
                {m.pending_action?.kind === "clarification" ? (
                  <p className="mt-2 text-xs text-amber-300">
                    Clarification needed — reply with more detail (project, goal, or prior item).
                  </p>
                ) : null}
                {m.execution_session_id ? (
                  <p className="mt-2 text-xs text-slate-300">
                    Execution:{" "}
                    <Link
                      className="text-sky-300 underline hover:text-sky-200"
                      href={`/execution/${m.execution_session_id}`}
                    >
                      {m.execution_session_id.slice(0, 8)}…
                    </Link>
                  </p>
                ) : null}
                {m.requires_approval && m.pending_action?.kind === "execution_plan" ? (
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button type="button" size="sm" onClick={() => prepareConfirmPlan(m)}>
                      Prepare confirm (then Send)
                    </Button>
                  </div>
                ) : null}
                {m.execution_session_id && m.requires_approval ? (
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => void approveExecution(m.execution_session_id!)}
                    >
                      Approve plan
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => void rejectExecution(m.execution_session_id!)}
                    >
                      Reject
                    </Button>
                  </div>
                ) : null}
                {Array.isArray(m.memory_titles) && m.memory_titles.length > 0 ? (
                  <p className="mt-1 text-[11px] text-slate-500">
                    Memory (data): {(m.memory_titles as string[]).join(", ")}
                  </p>
                ) : null}
                {m.role === "assistant" && (m.context_sources?.length ?? 0) > 0 ? (
                  <div className="mt-2 text-[11px] text-slate-500">
                    <p>
                      Context sources
                      {m.memory_retrieval_mode ? ` · ${m.memory_retrieval_mode}` : ""}
                      {m.keyword_fallback ? " · keyword fallback" : ""}
                    </p>
                    <ul className="mt-1 list-inside list-disc">
                      {m.context_sources!.slice(0, 8).map((s, idx) => (
                        <li key={`${s.kind}-${idx}`}>
                          {s.kind}: {s.title}
                          {s.scope ? ` (${s.scope})` : ""}
                          {typeof s.score === "number" ? ` · ${s.score.toFixed(2)}` : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            ))}
            <div ref={bottomRef} />
          </div>
          <div className="space-y-2 border-t border-slate-400/15 pt-3">
            <label className="flex items-center gap-2 text-xs text-slate-400">
              <input
                type="checkbox"
                checked={confirmExec}
                onChange={(e) => setConfirmExec(e.target.checked)}
              />
              Confirm drafting an execution plan (still requires Autonomous Dev approval)
            </label>
            <TextArea
              rows={3}
              value={draft}
              placeholder="Command JARVIS…"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void sendMessage();
                }
              }}
            />
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                disabled={!busy}
                onClick={stopStreaming}
              >
                Stop
              </Button>
              <Button
                type="button"
                disabled={busy || !draft.trim()}
                onClick={() => void sendMessage()}
              >
                Send
              </Button>
            </div>
          </div>
        </CardBody>
      </Card>

      <Card className="h-[calc(100vh-10rem)] overflow-hidden">
        <CardHeader title="Inbox" description="Approvals and open recommendations" />
        <CardBody className="space-y-4 overflow-y-auto text-sm">
          <section>
            <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">
              Awaiting execution approval
            </h3>
            <ul className="space-y-2">
              {(inbox?.awaiting_executions ?? []).map((e) => (
                <li key={e.execution_session_id} className="rounded-md border border-slate-400/15 p-2">
                  <p className="text-xs text-slate-400">{e.request_text}</p>
                  <div className="mt-2 flex flex-wrap gap-1">
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => void approveExecution(e.execution_session_id)}
                    >
                      Approve
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => void rejectExecution(e.execution_session_id)}
                    >
                      Reject
                    </Button>
                    <Link
                      className="self-center text-xs text-teal-700 underline"
                      href={`/execution/${e.execution_session_id}`}
                    >
                      Open
                    </Link>
                  </div>
                </li>
              ))}
              {(inbox?.awaiting_executions ?? []).length === 0 ? (
                <li className="text-xs text-slate-500">None</li>
              ) : null}
            </ul>
          </section>
          <section>
            <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">
              Pending chat actions
            </h3>
            <ul className="space-y-2">
              {(inbox?.pending_messages ?? []).slice(0, 8).map((m) => (
                <li
                  key={String(m.message_id)}
                  className="rounded-md border border-slate-400/15 p-2 text-xs"
                >
                  <p>{String(m.content ?? "")}</p>
                  {m.conversation_id ? (
                    <button
                      type="button"
                      className="mt-1 text-teal-700 underline"
                      onClick={() => void loadConversation(String(m.conversation_id))}
                    >
                      Open thread
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
          <section>
            <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">
              Recommendations
            </h3>
            <ul className="space-y-1 text-xs text-slate-400">
              {(inbox?.recommendations ?? []).slice(0, 5).map((r) => (
                <li key={String(r.recommendation_id)}>{String(r.title ?? "")}</li>
              ))}
              {(inbox?.recommendations ?? []).length === 0 ? (
                <li className="text-slate-500">None open</li>
              ) : null}
            </ul>
            <Link href="/proactive" className="mt-2 inline-block text-xs text-teal-700 underline">
              Proactive Center
            </Link>
          </section>
        </CardBody>
      </Card>
    </div>
  );
}
