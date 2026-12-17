import { Shell } from "@/components/layout/shell";
import { MCPCenter } from "@/components/mcp-center";
import { api, type JarvisMCPControl } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function MCPPage() {
  let control: JarvisMCPControl | null = null;
  let error: string | null = null;

  try {
    control = await api.jarvis.mcp();
  } catch (err) {
    error = err instanceof Error ? err.message : "Failed to load MCP registry";
  }

  return (
    <Shell
      title="MCP Control Center"
      description="Centralized MCP server configuration (owned by the active agent runtime) and DevOS tool permission gates."
    >
      <MCPCenter control={control} error={error} />
    </Shell>
  );
}
