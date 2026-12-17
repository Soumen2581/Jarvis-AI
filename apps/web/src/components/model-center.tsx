"use client";

import { useState } from "react";
import {
  api,
  type AIStatus,
  type JarvisClassifyResponse,
  type JarvisModelCatalog,
  type OverviewStats,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";

function formatSize(bytes: number | null): string {
  if (!bytes) return "—";
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export function ModelCenter({
  initialCatalog,
  overview,
  aiStatus,
  error,
}: {
  initialCatalog: JarvisModelCatalog | null;
  overview: OverviewStats | null;
  aiStatus: AIStatus | null;
  error: string | null;
}) {
  const [fast, setFast] = useState(initialCatalog?.tier_config.fast ?? "");
  const [standard, setStandard] = useState(initialCatalog?.tier_config.standard ?? "");
  const [reasoning, setReasoning] = useState(initialCatalog?.tier_config.reasoning ?? "");
  const [preferLoaded, setPreferLoaded] = useState(
    initialCatalog?.tier_config.prefer_loaded_model ?? true,
  );
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);

  const [samplePrompt, setSamplePrompt] = useState("");
  const [classification, setClassification] = useState<JarvisClassifyResponse | null>(null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSaveMsg(null);
    try {
      await api.jarvis.updateRouting({
        fast: fast.trim() || null,
        standard: standard.trim() || null,
        reasoning: reasoning.trim() || null,
        prefer_loaded_model: preferLoaded,
      });
      setSaveMsg("Tier routing updated.");
    } catch (err) {
      setSaveMsg(err instanceof Error ? err.message : "Failed to save routing");
    } finally {
      setSaving(false);
    }
  };

  const handleClassify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!samplePrompt.trim()) return;
    try {
      const res = await api.jarvis.classify({ prompt: samplePrompt.trim() });
      setClassification(res);
    } catch {
      setClassification(null);
    }
  };

  const models = initialCatalog?.models ?? [];

  return (
    <div className="space-y-6">
      {error ? (
        <Card>
          <CardBody>
            <p className="text-sm text-rose-300">{error}</p>
          </CardBody>
        </Card>
      ) : null}

      <div className="grid gap-3 md:grid-cols-3">
        {(["fast", "standard", "reasoning"] as const).map((tier) => (
          <Card key={tier}>
            <CardBody className="space-y-1">
              <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">
                Tier · {tier}
              </p>
              <p className="truncate font-mono text-sm text-slate-100">
                {initialCatalog?.resolved_tiers?.[tier] ?? "Unassigned"}
              </p>
            </CardBody>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader
          title="Installed Models (Shared Ollama & OpenJarvis)"
          description="Single Ollama daemon — DevOS never loads duplicate inference runtimes."
          action={
            <div className="flex gap-1.5">
              <Badge variant={initialCatalog?.ollama_status === "ok" ? "success" : "danger"}>
                Ollama: {initialCatalog?.ollama_status ?? "offline"}
              </Badge>
              <Badge
                variant={
                  initialCatalog?.openjarvis_status === "ok"
                    ? "success"
                    : initialCatalog?.openjarvis_status === "disabled"
                      ? "muted"
                      : "danger"
                }
              >
                OJ: {initialCatalog?.openjarvis_status ?? "offline"}
              </Badge>
            </div>
          }
        />
        <CardBody>
          {models.length === 0 ? (
            <p className="text-xs text-slate-400">
              {initialCatalog?.detail ?? "No installed local models discovered."}
            </p>
          ) : (
            <div className="divide-y divide-slate-400/10 text-xs">
              {models.map((m) => (
                <div key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <div>
                    <p className="font-mono text-slate-100">{m.id}</p>
                    <p className="text-slate-400">
                      {m.family ?? "—"} · {m.parameter_size ?? "—"} · {m.quantization_level ?? "—"}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-slate-400">{formatSize(m.size_bytes)}</span>
                    <Badge variant={m.running ? "success" : "muted"}>
                      {m.running ? "loaded" : m.source}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="Tier Overrides"
            description="Leave blank to auto-select from discovered models."
          />
          <CardBody>
            <form onSubmit={handleSave} className="space-y-3">
              <div>
                <Label htmlFor="tier-fast">Tier 1 — Fast</Label>
                <Input
                  id="tier-fast"
                  value={fast}
                  onChange={(e) => setFast(e.target.value)}
                  placeholder="e.g. qwen3.5:0.8b"
                />
              </div>
              <div>
                <Label htmlFor="tier-standard">Tier 2 — Standard</Label>
                <Input
                  id="tier-standard"
                  value={standard}
                  onChange={(e) => setStandard(e.target.value)}
                  placeholder="e.g. gemma4:e2b"
                />
              </div>
              <div>
                <Label htmlFor="tier-reasoning">Tier 3 — Reasoning</Label>
                <Input
                  id="tier-reasoning"
                  value={reasoning}
                  onChange={(e) => setReasoning(e.target.value)}
                  placeholder="e.g. qwen3:8b"
                />
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={preferLoaded}
                  onChange={(e) => setPreferLoaded(e.target.checked)}
                />
                Prefer already-loaded model on ties (reduces 16 GB VRAM swapping)
              </label>
              <div className="flex items-center gap-3">
                <Button type="submit" disabled={saving}>
                  {saving ? "Saving..." : "Save Routing"}
                </Button>
                {saveMsg ? <span className="text-xs text-sky-300">{saveMsg}</span> : null}
              </div>
            </form>
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="Complexity Classifier Preview"
            description="Deterministic-first tier evaluation (POST /api/v1/jarvis/models/classify)."
          />
          <CardBody className="space-y-3">
            <form onSubmit={handleClassify} className="flex gap-2">
              <Input
                value={samplePrompt}
                onChange={(e) => setSamplePrompt(e.target.value)}
                placeholder="Type a prompt to test routing..."
              />
              <Button type="submit" variant="secondary">
                Test
              </Button>
            </form>
            {classification ? (
              <div className="space-y-1.5 rounded-lg border border-slate-400/15 bg-slate-950/70 p-3 text-xs">
                <div className="flex items-center gap-2">
                  <Badge variant="violet">{classification.tier}</Badge>
                  <span className="font-mono text-slate-300">
                    score {classification.score.toFixed(2)}
                  </span>
                </div>
                <p className="text-slate-400">{classification.rationale}</p>
              </div>
            ) : null}

            <div className="border-t border-slate-400/10 pt-3 text-xs text-slate-400">
              <p>
                Recorded tokens:{" "}
                <span className="font-mono text-slate-200">
                  {overview?.usage_tokens_total ?? 0}
                </span>{" "}
                · Estimated spend:{" "}
                <span className="font-mono text-slate-200">
                  ${Number(overview?.usage_cost_usd ?? 0).toFixed(4)}
                </span>{" "}
                · Daily cap:{" "}
                <span className="font-mono text-slate-200">
                  ${aiStatus?.daily_budget_usd.toFixed(2) ?? "—"}
                </span>
              </p>
            </div>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
