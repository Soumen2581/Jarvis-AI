import { PhasePlaceholder } from "@/components/phase-placeholder";

export default function TestsPage() {
  return (
    <PhasePlaceholder
      title="Test Results"
      description="Pytest, lint, typecheck, and Playwright outcomes for agent runs."
      phaseNote="Quality engine is Phase 5. DevOS API unit tests run via pytest in apps/api."
    >
      <p>
        Local command:{" "}
        <code className="font-mono text-xs">cd apps/api && source .venv/bin/activate && pytest</code>
      </p>
    </PhasePlaceholder>
  );
}
