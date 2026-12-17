"use client";

import dynamic from "next/dynamic";
import { usePageVisible, useReducedMotion } from "@/lib/use-jarvis-stream";

const Aurora = dynamic(() => import("@/components/reactbits/Aurora"), {
  ssr: false,
  loading: () => null,
});

/** Single subtle atmospheric background; paused/hidden when reduced motion is enabled. */
export function AmbientAurora() {
  const reduced = useReducedMotion();
  const visible = usePageVisible();
  if (reduced) return null;

  return (
    <div
      aria-hidden
      className="pointer-events-none fixed inset-x-0 top-0 z-0 h-[420px] overflow-hidden opacity-60"
    >
      <Aurora
        colorStops={["#0c4a6e", "#1e1b4b", "#0891b2"]}
        amplitude={0.8}
        blend={0.55}
        speed={0.3}
        opacity={0.38}
        dpr={1}
        mouseInteraction={false}
        paused={reduced || !visible}
      />
    </div>
  );
}
