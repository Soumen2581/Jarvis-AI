import { JarvisLogo } from "@/components/jarvis-logo";

export default function Loading() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-[#05070B] px-6 text-[#EAF6FF]">
      <JarvisLogo variant="horizontal" size={38} priority />
      <p className="font-mono text-xs uppercase tracking-[0.2em] text-[#8295A8]">
        Loading local workspace…
      </p>
    </div>
  );
}
