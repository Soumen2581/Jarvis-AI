import { cn } from "@/lib/utils";

export type JarvisLogoVariant = "symbol" | "lockup" | "wordmark" | "mono" | "horizontal";

const ASSETS = {
  symbol: { src: "/brand/jarvis-symbol.png", width: 512, height: 512 },
  lockup: { src: "/brand/jarvis-lockup.png", width: 399, height: 358 },
  wordmark: { src: "/brand/jarvis-wordmark.png", width: 395, height: 90 },
  mono: { src: "/brand/jarvis-mono.png", width: 200, height: 174 },
} as const;

export function JarvisLogo({
  variant = "horizontal",
  size = 32,
  className,
  priority = false,
}: {
  variant?: JarvisLogoVariant;
  /** Height in pixels for the rendered mark (or symbol height in `horizontal` mode). */
  size?: number;
  className?: string;
  priority?: boolean;
}) {
  const loading = priority ? "eager" : "lazy";
  const fetchPriority = priority ? "high" : undefined;

  if (variant === "horizontal") {
    const wordmarkHeight = Math.max(16, Math.round(size * 0.72));
    return (
      <span className={cn("inline-flex items-center gap-2.5 select-none", className)}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={ASSETS.symbol.src}
          alt=""
          aria-hidden
          width={size}
          height={size}
          loading={loading}
          fetchPriority={fetchPriority}
          decoding="async"
          className="shrink-0 object-contain drop-shadow-[0_0_12px_rgba(83,223,255,0.28)]"
          style={{ width: size, height: size }}
        />
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={ASSETS.wordmark.src}
          alt="J.A.R.V.I.S. — Personal Intelligence System"
          width={Math.round((ASSETS.wordmark.width / ASSETS.wordmark.height) * wordmarkHeight)}
          height={wordmarkHeight}
          loading={loading}
          fetchPriority={fetchPriority}
          decoding="async"
          className="shrink-0 object-contain"
          style={{ height: wordmarkHeight, width: "auto" }}
        />
      </span>
    );
  }

  const asset = ASSETS[variant];
  const computedWidth = Math.round((asset.width / asset.height) * size);
  const alt =
    variant === "symbol"
      ? "J.A.R.V.I.S."
      : "J.A.R.V.I.S. — Personal Intelligence System";

  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={asset.src}
      alt={alt}
      width={computedWidth}
      height={size}
      loading={loading}
      fetchPriority={fetchPriority}
      decoding="async"
      className={cn(
        "shrink-0 select-none object-contain",
        variant === "symbol" && "drop-shadow-[0_0_14px_rgba(83,223,255,0.28)]",
        variant === "lockup" && "drop-shadow-[0_0_24px_rgba(83,223,255,0.22)]",
        className,
      )}
      style={{ height: size, width: "auto" }}
    />
  );
}
