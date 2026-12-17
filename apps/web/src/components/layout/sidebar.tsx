"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Bot,
  FolderGit2,
  History,
  LayoutDashboard,
  MemoryStick,
  MessageSquare,
  Mic,
  Plug,
  Radar,
  Settings,
  TestTube2,
  Coins,
  ListTodo,
  GitBranch,
} from "lucide-react";
import { cn } from "@/lib/utils";

const primary = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/assistant", label: "Assistant", icon: MessageSquare },
  { href: "/execution", label: "Autonomous Dev", icon: Activity },
  { href: "/projects", label: "Projects", icon: FolderGit2 },
];

const centers = [
  { href: "/tasks", label: "Tasks", icon: ListTodo },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/history", label: "Workflow History", icon: History },
  { href: "/memory", label: "Memory Center", icon: MemoryStick },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/voice", label: "Voice", icon: Mic },
  { href: "/proactive", label: "Proactive", icon: Radar },
];

const system = [
  { href: "/git", label: "Git Activity", icon: GitBranch },
  { href: "/tests", label: "Test Results", icon: TestTube2 },
  { href: "/usage", label: "AI Usage", icon: Coins },
  { href: "/settings", label: "Settings", icon: Settings },
];

function NavGroup({
  label,
  items,
  pathname,
}: {
  label: string;
  items: typeof primary;
  pathname: string;
}) {
  return (
    <div className="space-y-0.5">
      <p className="px-2.5 pb-1.5 pt-4 text-[10px] font-semibold uppercase tracking-[0.16em] text-stone-500">
        {label}
      </p>
      {items.map((item) => {
        const active =
          item.href === "/"
            ? pathname === "/"
            : pathname === item.href || pathname.startsWith(`${item.href}/`);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] transition",
              active
                ? "bg-teal-700 text-white shadow-sm"
                : "text-stone-400 hover:bg-white/5 hover:text-stone-100",
            )}
          >
            <Icon className={cn("h-4 w-4 shrink-0", active ? "opacity-100" : "opacity-70")} />
            <span className="truncate">{item.label}</span>
          </Link>
        );
      })}
    </div>
  );
}

export function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-stone-800 bg-stone-950 text-stone-100">
      <div className="border-b border-stone-800 px-4 py-5">
        <div className="flex items-center gap-3">
          <div className="devos-brand-mark" aria-hidden>
            D
          </div>
          <div>
            <div className="font-display text-2xl leading-none text-white">DevOS</div>
            <p className="mt-1 text-[11px] text-stone-400">Unified engineering intelligence</p>
          </div>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 pb-3">
        <NavGroup label="Workspace" items={primary} pathname={pathname} />
        <NavGroup label="Centers" items={centers} pathname={pathname} />
        <NavGroup label="System" items={system} pathname={pathname} />
      </nav>

      <div className="border-t border-stone-800 px-4 py-3 text-[11px] text-stone-500">
        Phase 9 · M1–M4
      </div>
    </aside>
  );
}
