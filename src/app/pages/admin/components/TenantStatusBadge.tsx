import { Badge } from "../../../components/ui/badge";

export function TenantStatusBadge({ status }: { status: string }) {
  if (status === "suspended") {
    return (
      <Badge variant="outline" className="border-destructive/40 bg-destructive/10 text-xs text-destructive">
        Suspended
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="border-emerald-500/40 bg-emerald-500/15 text-xs text-emerald-700 dark:text-emerald-300">
      {status === "active" ? "Active" : status}
    </Badge>
  );
}
