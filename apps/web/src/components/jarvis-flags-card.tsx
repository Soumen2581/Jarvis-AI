"use client";

import { useEffect, useState } from "react";
import { api, type JarvisFeatureFlags } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";

export function JarvisFlagsCard() {
  const [flags, setFlags] = useState<JarvisFeatureFlags | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.jarvis
      .flags()
      .then(setFlags)
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load flags"));
  }, []);

  return (
    <Card className="lg:col-span-2">
      <CardHeader
        title="JARVIS Feature Flags"
        description="Safe-by-default environment flags (GET /api/v1/jarvis/flags). Edit .env and restart DevOS API to change."
      />
      <CardBody>
        {error ? (
          <p className="text-xs text-rose-300">{error}</p>
        ) : !flags ? (
          <p className="text-xs text-slate-400">Loading flags...</p>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(flags).map(([key, enabled]) => (
              <div
                key={key}
                className="flex items-center justify-between gap-2 rounded-lg border border-slate-400/15 bg-slate-950/60 px-3 py-2"
              >
                <span className="font-mono text-xs text-slate-300">{key}</span>
                <Badge variant={enabled ? "success" : "muted"}>
                  {enabled ? "enabled" : "off"}
                </Badge>
              </div>
            ))}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
