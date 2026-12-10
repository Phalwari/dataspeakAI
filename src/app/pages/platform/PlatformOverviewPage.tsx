import { usePlatformContext } from "../../components/PlatformLayout";

export function PlatformOverviewPage() {
  const { platformRole } = usePlatformContext();
  return (
    <div className="rounded-xl border border-border bg-card p-6 space-y-2">
      <h1 className="text-xl font-semibold text-foreground">Platform Overview</h1>
      <p className="text-sm text-muted-foreground">
        Signed in as <span className="font-medium text-foreground">{platformRole}</span>.
      </p>
    </div>
  );
}
