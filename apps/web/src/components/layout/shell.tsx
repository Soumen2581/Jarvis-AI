import { AmbientAurora } from "@/components/ambient-aurora";
import { JarvisDock } from "@/components/layout/jarvis-dock";
import { Sidebar } from "@/components/layout/sidebar";

export function Shell({
  title,
  description,
  children,
  actions,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="devos-canvas relative flex min-h-screen text-slate-200">
      <AmbientAurora />
      <Sidebar />
      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-slate-400/12 bg-[#060a14]/75 px-6 py-4 backdrop-blur-xl">
          <div className="flex items-start justify-between gap-4">
            <div className="devos-enter min-w-0">
              <h1 className="font-display text-2xl leading-tight text-slate-50">{title}</h1>
              {description ? (
                <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-400 sm:text-sm">
                  {description}
                </p>
              ) : null}
            </div>
            {actions ? <div className="shrink-0 pt-0.5">{actions}</div> : null}
          </div>
        </header>
        <main className="devos-enter flex-1 p-6 pb-24 [animation-delay:40ms]">{children}</main>
      </div>
      <JarvisDock />
    </div>
  );
}
