"use client";

import { usePathname, useRouter } from "next/navigation";
import {
  Bot,
  Cpu,
  LayoutDashboard,
  MessageSquare,
  Mic,
  Plug,
  Settings,
} from "lucide-react";
import Dock, { type DockItemData } from "@/components/reactbits/Dock";
import { useReducedMotion } from "@/lib/use-jarvis-stream";

export function JarvisDock() {
  const pathname = usePathname();
  const router = useRouter();
  const reduced = useReducedMotion();

  const items: DockItemData[] = [
    {
      label: "Overview",
      icon: <LayoutDashboard className="h-4 w-4 text-[#EAF6FF]" />,
      active: pathname === "/app",
      onClick: () => router.push("/app"),
    },
    {
      label: "Assistant",
      icon: <MessageSquare className="h-4 w-4 text-slate-200" />,
      active: pathname.startsWith("/assistant"),
      onClick: () => router.push("/assistant"),
    },
    {
      label: "Agents",
      icon: <Bot className="h-4 w-4 text-slate-200" />,
      active: pathname.startsWith("/agents"),
      onClick: () => router.push("/agents"),
    },
    {
      label: "Models",
      icon: <Cpu className="h-4 w-4 text-slate-200" />,
      active: pathname.startsWith("/usage"),
      onClick: () => router.push("/usage"),
    },
    {
      label: "MCP",
      icon: <Plug className="h-4 w-4 text-slate-200" />,
      active: pathname.startsWith("/mcp"),
      onClick: () => router.push("/mcp"),
    },
    {
      label: "Voice",
      icon: <Mic className="h-4 w-4 text-slate-200" />,
      active: pathname.startsWith("/voice"),
      onClick: () => router.push("/voice"),
    },
    {
      label: "Settings",
      icon: <Settings className="h-4 w-4 text-slate-200" />,
      active: pathname.startsWith("/settings"),
      onClick: () => router.push("/settings"),
    },
  ];

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-3 z-30 flex justify-center">
      <div className="pointer-events-auto">
        <Dock
          items={items}
          theme="dark"
          position="bottom"
          baseItemSize={40}
          magnification={reduced ? 40 : 54}
          distance={120}
          panelHeight={54}
          accentColor="#53DFFF"
          showLabels
          showIndicators
        />
      </div>
    </div>
  );
}
