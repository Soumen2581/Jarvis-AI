import { cn } from "@/lib/utils";

const styles: Record<string, string> = {
  default: "bg-slate-800/80 text-slate-200 border-slate-600/40",
  success: "bg-emerald-500/12 text-emerald-300 border-emerald-400/30",
  warning: "bg-amber-500/12 text-amber-300 border-amber-400/30",
  danger: "bg-rose-500/12 text-rose-300 border-rose-400/30",
  info: "bg-sky-500/12 text-sky-300 border-sky-400/30",
  violet: "bg-indigo-500/15 text-indigo-300 border-indigo-400/30",
  muted: "bg-slate-900/60 text-slate-400 border-slate-700/40",
};

export function Badge({
  children,
  variant = "default",
  className,
}: {
  children: React.ReactNode;
  variant?: keyof typeof styles;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wider",
        styles[variant] ?? styles.default,
        className,
      )}
    >
      {children}
    </span>
  );
}
