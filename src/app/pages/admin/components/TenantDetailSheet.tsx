import { Ban, KeyRound, Loader2, PlayCircle, RefreshCw, SlidersHorizontal } from "lucide-react";
import { Button } from "../../../components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "../../../components/ui/sheet";
import {
  formatNumber,
  formatUsd,
  type PlatformAdminAction,
  type TenantDetail,
} from "../adminConsole";
import { TenantStatusBadge } from "./TenantStatusBadge";

interface TenantDetailSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  detail: TenantDetail | null;
  loading: boolean;
  writesEnabled: boolean;
  canRunSuperadminActions?: boolean;
  onAction: (action: PlatformAdminAction) => void;
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4 py-1.5 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium text-foreground">{value}</dd>
    </div>
  );
}

const limit = (v: number | null) => (v === null ? "No override" : formatNumber(v));

export function TenantDetailSheet({
  open,
  onOpenChange,
  detail,
  loading,
  writesEnabled,
  canRunSuperadminActions = true,
  onAction,
}: TenantDetailSheetProps) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>{detail?.company ?? "Tenant"}</SheetTitle>
          <SheetDescription>
            Aggregates only. Tenant conversations, SQL, documents, and keys are never shown here.
          </SheetDescription>
        </SheetHeader>

        {loading || !detail ? (
          <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading tenant…
          </div>
        ) : (
          <div className="space-y-6 px-4 pb-6">
            <div className="flex items-center gap-2">
              <TenantStatusBadge status={detail.status} />
              <span className="text-xs text-muted-foreground">Tenant #{detail.id}</span>
            </div>
            {detail.status === "suspended" && detail.suspended_reason && (
              <p className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
                Suspended{detail.suspended_at ? ` ${new Date(detail.suspended_at).toLocaleString()}` : ""}: {detail.suspended_reason}
              </p>
            )}

            <section>
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Usage — {detail.billing_period}
              </h3>
              <dl className="divide-y divide-border">
                <Row label="Operational cost" value={formatUsd(detail.period_usage.cost_usd)} />
                <Row label="Tokens" value={formatNumber(detail.period_usage.tokens)} />
                <Row label="Billable units" value={formatNumber(detail.period_usage.billable_units)} />
                <Row label="Queries" value={formatNumber(detail.period_usage.queries)} />
                <Row label="Quota used" value={`${detail.usage_percent}%`} />
              </dl>
            </section>

            <section>
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Limits ({detail.limits.quota_source})
              </h3>
              <dl className="divide-y divide-border">
                <Row label="Plan" value={detail.limits.plan ?? "—"} />
                <Row label="Token limit" value={formatNumber(detail.limits.token_limit)} />
                <Row label="Billable units limit" value={formatNumber(detail.limits.billable_units_limit)} />
                <Row label="Monthly query limit" value={limit(detail.limits.monthly_query_limit)} />
                <Row label="Max databases" value={limit(detail.limits.max_databases)} />
                <Row label="Voice minutes" value={limit(detail.limits.monthly_voice_minutes_limit)} />
              </dl>
            </section>

            <section>
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Resources</h3>
              <dl className="divide-y divide-border">
                <Row label="Users" value={formatNumber(detail.counts.users)} />
                <Row label="Databases" value={formatNumber(detail.counts.databases)} />
                <Row label="Documents" value={formatNumber(detail.counts.documents)} />
                <Row label="Active API keys" value={formatNumber(detail.counts.active_api_keys)} />
                <Row label="Enabled widget keys" value={formatNumber(detail.counts.enabled_widget_keys)} />
                <Row label="All-time queries" value={formatNumber(detail.counts.total_queries)} />
              </dl>
            </section>

            {writesEnabled ? (
              <section className="grid gap-2 sm:grid-cols-2">
                {canRunSuperadminActions && (
                  <>
                    {detail.status === "suspended" ? (
                      <Button variant="outline" onClick={() => onAction("tenant.reactivate")}>
                        <PlayCircle className="mr-2 h-4 w-4" /> Reactivate
                      </Button>
                    ) : (
                      <Button variant="destructive" onClick={() => onAction("tenant.suspend")}>
                        <Ban className="mr-2 h-4 w-4" /> Suspend
                      </Button>
                    )}
                    <Button variant="outline" onClick={() => onAction("tenant.quota_override")}>
                      <SlidersHorizontal className="mr-2 h-4 w-4" /> Quota override
                    </Button>
                    <Button variant="outline" onClick={() => onAction("tenant.revoke_keys")}>
                      <KeyRound className="mr-2 h-4 w-4" /> Revoke all keys
                    </Button>
                  </>
                )}
                <Button variant="outline" onClick={() => onAction("tenant.rebuild_index")}>
                  <RefreshCw className="mr-2 h-4 w-4" /> Rebuild index
                </Button>
              </section>
            ) : (
              <p className="rounded-md border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
                Write actions are disabled on this deployment (SUPERADMIN_WRITE_ACTIONS_ENABLED=false).
              </p>
            )}
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
