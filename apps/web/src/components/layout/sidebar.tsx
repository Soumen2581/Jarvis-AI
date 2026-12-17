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
  { href: "/app", label: "Overview", icon: LayoutDashboard },
  { href: "/assistant", label: "Conversations", icon: MessageSquare },
  { href: "/tasks", label: "Tasks", icon: ListTodo },
];

const intelligence = [
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/usage", label: "Models", icon: Cpu },
  { href: "/memory", label: "Memory", icon: MemoryStick },
  { href: "/voice", label: "Voice", icon: Mic },
];

const system = [
  { href: "/mcp", label: "MCP Tools", icon: Workflow },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/history", label: "Activity", icon: History },
  { href: "/proactive", label: "Diagnostics", icon: Radar },
  { href: "/settings", label: "Settings", icon: Settings },
];

const engineering = [
  { href: "/projects", label: "Projects", icon: FolderGit2 },
  { href: "/execution", label: "Autonomous Dev", icon: Activity },
  { href: "/git", label: "Git Activity", icon: GitBranch },
  { href: "/tests", label: "Test Results", icon: TestTube2 },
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
      <p className="px-2.5 pb-1.5 pt-4 font-mono text-[10px] font-medium uppercase tracking-[0.16em] text-[#8295A8]/70">
        {label}
      </p>
      {items.map((item) => {
        const active =
          item.href === "/app"
            ? pathname === "/app"
            : pathname === item.href || pathname.startsWith(`${item.href}/`);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "flex items-center gap-2.5 rounded-lg border px-2.5 py-1.5 text-[13px] transition",
              active
                ? "border-[#53DFFF]/35 bg-[#53DFFF]/10 text-[#EAF6FF] shadow-[0_0_16px_rgba(83,223,255,0.12)]"
                : "border-transparent text-[#8295A8] hover:border-slate-700/60 hover:bg-white/[0.03] hover:text-[#EAF6FF]",
            )}
          >
            <Icon className={cn("h-4 w-4 shrink-0", active ? "text-[#53DFFF]" : "opacity-75")} />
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
    <aside className="sticky top-0 z-10 hidden h-screen w-58 shrink-0 flex-col border-r border-[#8295A8]/14 bg-[#05070B]/88 text-[#EAF6FF] backdrop-blur-xl lg:flex">
      <div className="border-b border-[#8295A8]/12 px-4 py-4">
        <Link href="/" className="flex items-center gap-3" title="JARVIS Overview">
          <div className="devos-brand-mark" aria-hidden>
            J
          </div>
          <div>
            <div className="font-display text-lg leading-none tracking-tight text-[#EAF6FF]">
              DevOS <span className="text-[#53DFFF]">JARVIS</span>
            </div>
            <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.12em] text-[#8295A8]">
              Personal AI OS
            </p>
          </div>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 pb-4" aria-label="Primary navigation">
        <NavGroup label="Command" items={command} pathname={pathname} />
        <NavGroup label="Intelligence" items={intelligence} pathname={pathname} />
        <NavGroup label="System" items={system} pathname={pathname} />
        <NavGroup label="Engineering" items={engineering} pathname={pathname} />
      </nav>

      <div className="border-t border-[#8295A8]/12 px-4 py-3 font-mono text-[10px] text-[#8295A8]/80">
        API :8100 · OJ :8000 · Ollama :11434
      </div>
    </aside>
  );
}
