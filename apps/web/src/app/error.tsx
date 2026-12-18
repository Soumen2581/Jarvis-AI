"use client";

import { useEffect } from "react";
import Link from "next/link";
import { JarvisLogo } from "@/components/jarvis-logo";
import { Button } from "@/components/ui/button";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("DevOS route error:", error);
  }, [error]);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-5 bg-[#05070B] px-6 text-center text-[#EAF6FF]">
      <JarvisLogo variant="horizontal" size={38} priority />
      <div className="max-w-md space-y-2">
        <h1 className="font-display text-xl text-[#EAF6FF]">Workspace temporarily unavailable</h1>
        <p className="text-xs leading-relaxed text-[#8295A8]">
          {error.message || "The local DevOS API or view could not be rendered."}
        </p>
      </div>
      <div className="flex items-center gap-2">
        <Button type="button" onClick={reset}>
          Retry
        </Button>
        <Link href="/app">
          <Button type="button" variant="secondary">
            Command Center
          </Button>
        </Link>
      </div>
    </div>
  );
}
