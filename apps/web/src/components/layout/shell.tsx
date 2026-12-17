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
    <div className="devos-canvas flex min-h-screen text-stone-900">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-stone-200/80 bg-[#fffcf8]/80 px-6 py-5 backdrop-blur-xl">
          <div className="flex items-start justify-between gap-4">
            <div className="devos-enter min-w-0">
              <h1 className="font-display text-3xl leading-none text-stone-950">{title}</h1>
              {description ? (
                <p className="mt-2 max-w-2xl text-sm leading-relaxed text-stone-500">
                  {description}
                </p>
              ) : null}
            </div>
            {actions ? <div className="shrink-0 pt-1">{actions}</div> : null}
          </div>
        </header>
        <main className="devos-enter flex-1 p-6 [animation-delay:40ms]">{children}</main>
      </div>
    </div>
  );
}
