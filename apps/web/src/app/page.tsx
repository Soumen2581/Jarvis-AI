import { JarvisLanding } from "@/components/jarvis-landing";
import { api, type JarvisModelCatalog, type JarvisRuntimeHealth } from "@/lib/api";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const [healthRes, modelsRes] = await Promise.allSettled([
    api.jarvis.health(),
    api.jarvis.models(),
  ]);

  const initialHealth: JarvisRuntimeHealth | null =
    healthRes.status === "fulfilled" ? healthRes.value : null;
  const initialModels: JarvisModelCatalog | null =
    modelsRes.status === "fulfilled" ? modelsRes.value : null;

  return <JarvisLanding initialHealth={initialHealth} initialModels={initialModels} />;
}
