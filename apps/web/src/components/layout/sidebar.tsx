"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Bot,
  Cpu,
  FolderGit2,
  GitBranch,
  History,
  LayoutDashboard,
  ListTodo,
  MemoryStick,
  MessageSquare,
  Mic,
  Plug,
  Radar,
  Settings,
  TestTube2,
  Workflow,
} from "lucide-react";
import { cn } from "@/lib/utils";

const command = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/assistant", label: "Assistant", icon: MessageSquare },
  { href: "/agents", label: "Agent Center", icon: Bot },
  { href: "/usage", label: "Model Center", icon: Cpu },
  { href: "/mcp", label: "MCP Control", icon: Workflow },
];

const engineering = [
  { href: "/projects", label: "Projects", icon: FolderGit2 },
  { href: "/tasks", label: "Tasks", icon: ListTodo },
  { href: "/execution", label: "Autonomous Dev", icon: Activity },
  { href: "/history", label: "Workflow History", icon: History },
  { href: "/git", label: "Git Activity", icon: GitBranch },
  { href: "/tests", label: "Test Results", icon: TestTube2 },
];

const intelligence = [
  { href: "/memory", label: "Memory Center", icon: MemoryStick },
  { href: "/voice", label: "Voice", icon: Mic },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/proactive", label: "Proactive", icon: Radar },
  { href: "/settings", label: "Settings", icon: Settings },
];

function NavGroup({
  label,
  items,
  pathname,
}: {
  label: string;
  items: typeof command;
  pathname: string;
}) {
  return (
    <div className="space-y-0.5">
      <p className="px-2.5 pb-1.5 pt-4 font-mono text-[10px] font-medium uppercase tracking-[0.16em] text-slate-500">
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
              "flex items-center gap-2.5 rounded-lg border px-2.5 py-1.5 text-[13px] transition",
              active
                ? "border-sky-400/35 bg-sky-500/12 text-sky-100 shadow-[0_0_16px_rgba(56,189,248,0.1)]"
                : "border-transparent text-slate-400 hover:border-slate-700/60 hover:bg-white/[0.03] hover:text-slate-100",
            )}
          >
            <Icon className={cn("h-4 w-4 shrink-0", active ? "text-sky-300" : "opacity-70")} />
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
    <aside className="relative z-10 hidden w-58 shrink-0 flex-col border-r border-slate-400/12 bg-[#060a14]/85 text-slate-100 backdrop-blur-xl lg:flex">
      <div className="border-b border-slate-400/10 px-4 py-4">
        <Link href="/" className="flex items-center gap-3">
          <div className="devos-brand-mark" aria-hidden>
            J
          </div>
          <div>
            <div className="font-display text-lg leading-none tracking-tight text-slate-50">
              DevOS <span className="text-sky-300">JARVIS</span>
            </div>
            <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.12em] text-slate-400">
              Local-first control plane
            </p>
          </div>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 pb-4">
        <NavGroup label="Command" items={command} pathname={pathname} />
        <NavGroup label="Engineering" items={engineering} pathname={pathname} />
        <NavGroup label="Intelligence" items={intelligence} pathname={pathname} />
      </nav>

      <div className="border-t border-slate-400/10 px-4 py-3 font-mono text-[10px] text-slate-500">
        API :8100 · OJ :8000 · Ollama :11434
      </div>
    </aside>
  );
}
