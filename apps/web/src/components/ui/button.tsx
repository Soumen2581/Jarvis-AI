import { cn } from "@/lib/utils";

type Props = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
};

export function Button({
  className,
  variant = "primary",
  size = "md",
  ...props
}: Props) {
  return (
    <button
      className={cn(
        "inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-lg font-medium transition disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" && "h-8 px-3 text-xs",
        size === "md" && "h-9 px-3.5 text-sm",
        variant === "primary" &&
          "border border-sky-400/40 bg-sky-500/20 text-sky-100 shadow-[0_0_20px_rgba(56,189,248,0.14)] hover:border-sky-300/60 hover:bg-sky-500/30",
        variant === "secondary" &&
          "border border-slate-400/20 bg-slate-900/70 text-slate-200 hover:border-slate-300/35 hover:bg-slate-800/80",
        variant === "ghost" && "text-slate-400 hover:bg-white/5 hover:text-slate-100",
        variant === "danger" &&
          "border border-rose-400/35 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25",
        className,
      )}
      {...props}
    />
  );
}
