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
  Settings,
  TestTube2,
  Coins,
  ListTodo,
  GitBranch,
} from "lucide-react";
import { cn } from "@/lib/utils";

const nav = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/projects", label: "Projects", icon: FolderGit2 },
  { href: "/tasks", label: "Tasks", icon: ListTodo },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/execution", label: "Live Execution", icon: Activity },
  { href: "/history", label: "Workflow History", icon: History },
  { href: "/memory", label: "Project Memory", icon: MemoryStick },
  { href: "/git", label: "Git Activity", icon: GitBranch },
  { href: "/tests", label: "Test Results", icon: TestTube2 },
  { href: "/usage", label: "AI Usage", icon: Coins },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-slate-200 bg-slate-950 text-slate-100">
      <div className="border-b border-slate-800 px-4 py-4">
        <div className="font-display text-lg tracking-tight text-white">DevOS</div>
        <p className="mt-0.5 text-[11px] uppercase tracking-[0.16em] text-teal-300/80">
          Developer OS
        </p>
      </div>
      <nav className="flex-1 space-y-0.5 p-2">
        {nav.map((item) => {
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
                "flex items-center gap-2 rounded-md px-2.5 py-2 text-sm transition",
                active
                  ? "bg-teal-700 text-white"
                  : "text-slate-300 hover:bg-slate-900 hover:text-white",
              )}
            >
              <Icon className="h-4 w-4 shrink-0 opacity-80" />
              {item.label}
            </Link>
          );
        })}
      </nav>
      <div className="border-t border-slate-800 px-3 py-3 text-[11px] text-slate-500">
        Phase 2 · Orchestration
      </div>
    </aside>
  );
}
