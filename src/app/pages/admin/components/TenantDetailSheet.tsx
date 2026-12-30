import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Ban,
  CreditCard,
  KeyRound,
  Loader2,
  LogOut,
  PlayCircle,
  RefreshCw,
  SlidersHorizontal,
  Users,
} from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../../config/api";
import { Badge } from "../../../components/ui/badge";
import { Button } from "../../../components/ui/button";
import { Input } from "../../../components/ui/input";
import { Label } from "../../../components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "../../../components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../../components/ui/tabs";
import {
  MIN_REASON_LENGTH,
  apiErrorMessage,
  formatNumber,
  formatUsd,
  type AdminTenantBilling,
  type AdminTenantDiagnostics,
  type AdminTenantUser,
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
  onTenantUpdated?: () => void;
}

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4 py-1.5 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium tabular-nums text-foreground">{value}</dd>
    </div>
  );
}

const limit = (v: number | null | undefined) => (v === null || v === undefined ? "No override" : formatNumber(v));

export function TenantDetailSheet({
  open,
  onOpenChange,
  detail,
  loading,
  writesEnabled,
  canRunSuperadminActions = true,
  onAction,
  onTenantUpdated,
}: TenantDetailSheetProps) {
  const [activeTab, setActiveTab] = useState("overview");
  const [users, setUsers] = useState<AdminTenantUser[] | null>(null);
  const [billing, setBilling] = useState<AdminTenantBilling | null>(null);
  const [diagnostics, setDiagnostics] = useState<AdminTenantDiagnostics | null>(null);
  const [tabLoading, setTabLoading] = useState(false);

  // Force logout state
  const [revokingUserId, setRevokingUserId] = useState<number | null>(null);
  const [revokeReason, setRevokeReason] = useState("");

  // Plan update state
  const [planTier, setPlanTier] = useState<string>("starter");
  const [extendDays, setExtendDays] = useState("");
  const [planReason, setPlanReason] = useState("");
  const [planSaving, setPlanSaving] = useState(false);

  useEffect(() => {
    if (!open || !detail?.id) {
      setActiveTab("overview");
      setUsers(null);
      setBilling(null);
      setDiagnostics(null);
      setRevokingUserId(null);
      setRevokeReason("");
      setExtendDays("");
      setPlanReason("");
    }
  }, [open, detail?.id]);

  const loadTab = useCallback(
    async (tab: string) => {
      if (!detail?.id || tab === "overview") return;
      setTabLoading(true);
      try {
        const res = await fetch(`${API_BASE_URL}/api/admin/tenants/${detail.id}/${tab}`, {
          headers: authHeaders(),
        });
        const body = await res.json().catch(() => null);
        if (!res.ok) {
          toast.error(apiErrorMessage(body, `Failed to load tenant ${tab}`));
          return;
        }
        if (tab === "users") setUsers(Array.isArray(body) ? (body as AdminTenantUser[]) : []);
        if (tab === "billing") {
          const b = body as AdminTenantBilling;
          setBilling(b);
          setPlanTier(b.plan_tier || "starter");
        }
        if (tab === "diagnostics") setDiagnostics(body as AdminTenantDiagnostics);
      } catch {
        toast.error(`Network error while loading tenant ${tab}`);
      } finally {
        setTabLoading(false);
      }
    },
    [detail?.id]
  );

  useEffect(() => {
    if (open && detail?.id && activeTab !== "overview") {
      void loadTab(activeTab);
    }
  }, [open, detail?.id, activeTab, loadTab]);

  const handleRevokeUserSessions = async (userId: number) => {
    if (!detail?.id || revokeReason.trim().length < MIN_REASON_LENGTH) return;
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/admin/tenants/${detail.id}/users/${userId}/revoke-sessions`,
        {
          method: "POST",
          headers: { ...authHeaders(), "Content-Type": "application/json" },
          body: JSON.stringify({ reason: revokeReason.trim() }),
        }
      );
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to revoke user sessions"));
        return;
      }
      toast.success("User sessions revoked");
      setRevokingUserId(null);
      setRevokeReason("");
    } catch {
      toast.error("Network error while revoking user sessions");
    }
  };

  const handleUpdatePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail?.id || planReason.trim().length < MIN_REASON_LENGTH) return;
    const days = extendDays.trim() ? Number(extendDays.trim()) : undefined;
    if (days !== undefined && (!Number.isInteger(days) || days < 1 || days > 90)) {
      toast.error("Extend trial days must be an integer between 1 and 90");
      return;
    }
    setPlanSaving(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/tenants/${detail.id}/plan`, {
        method: "PATCH",
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          plan_tier: planTier || undefined,
          extend_trial_days: days,
          reason: planReason.trim(),
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to update plan"));
        return;
      }
      setBilling(body as AdminTenantBilling);
      setExtendDays("");
      setPlanReason("");
      toast.success("Tenant plan updated");
      onTenantUpdated?.();
    } catch {
      toast.error("Network error while updating tenant plan");
    } finally {
      setPlanSaving(false);
    }
  };

  const remaining = detail?.quota_remaining;

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader>
          <SheetTitle>{detail?.company ?? "Tenant"}</SheetTitle>
          <SheetDescription>
            Live aggregates and metadata only. Tenant conversations, SQL, documents, and keys are never shown here.
          </SheetDescription>
        </SheetHeader>

        {loading || !detail ? (
          <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading tenant…
          </div>
        ) : (
          <div className="space-y-4 px-4 pb-6">
            <div className="flex items-center gap-2">
              <TenantStatusBadge status={detail.status} />
              <span className="text-xs tabular-nums text-muted-foreground">Tenant #{detail.id}</span>
            </div>
            {detail.status === "suspended" && detail.suspended_reason && (
              <p className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
                Suspended{detail.suspended_at ? ` ${new Date(detail.suspended_at).toLocaleString()}` : ""}: {detail.suspended_reason}
              </p>
            )}

            <Tabs value={activeTab} onValueChange={setActiveTab}>
              <TabsList className="grid w-full grid-cols-4">
                <TabsTrigger value="overview">Overview</TabsTrigger>
                <TabsTrigger value="users" className="gap-1">
                  <Users className="h-3.5 w-3.5" aria-hidden="true" /> Users
                </TabsTrigger>
                <TabsTrigger value="billing" className="gap-1">
                  <CreditCard className="h-3.5 w-3.5" aria-hidden="true" /> Plan
                </TabsTrigger>
                <TabsTrigger value="diagnostics" className="gap-1">
                  <Activity className="h-3.5 w-3.5" aria-hidden="true" /> Diagnostics
                </TabsTrigger>
              </TabsList>

              <TabsContent value="overview" className="mt-4 space-y-6">
                <section>
                  <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    Usage &amp; Remaining — {detail.billing_period}
                  </h3>
                  <dl className="divide-y divide-border">
                    <Row label="Operational cost" value={formatUsd(detail.period_usage.cost_usd)} />
                    <Row label="Tokens used" value={formatNumber(detail.period_usage.tokens)} />
                    {remaining && (
                      <Row label="Tokens remaining" value={formatNumber(remaining.tokens_remaining)} />
                    )}
                    <Row label="Billable units used" value={formatNumber(detail.period_usage.billable_units)} />
                    {remaining && (
                      <Row label="Billable units remaining" value={formatNumber(remaining.billable_units_remaining)} />
                    )}
                    <Row label="Queries used" value={formatNumber(detail.period_usage.queries)} />
                    {remaining && (
                      <Row
                        label="Queries remaining"
                        value={
                          remaining.queries_remaining !== null
                            ? formatNumber(remaining.queries_remaining)
                            : "Uncapped (plan units)"
                        }
                      />
                    )}
                    <Row label="Voice minutes used" value={formatNumber(detail.period_usage.voice_minutes ?? 0)} />
                    {remaining && remaining.voice_minutes_remaining !== null && (
                      <Row
                        label="Voice minutes remaining"
                        value={formatNumber(remaining.voice_minutes_remaining)}
                      />
                    )}
                    {remaining && remaining.databases_remaining !== null && (
                      <Row
                        label="Databases remaining"
                        value={formatNumber(remaining.databases_remaining)}
                      />
                    )}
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

                <section>
                  <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    Acquisition
                  </h3>
                  {detail.acquisition_source ||
                  detail.acquisition_medium ||
                  detail.acquisition_campaign ||
                  detail.acquisition_referrer ||
                  detail.acquisition_landing_path ? (
                    <dl className="divide-y divide-border">
                      <Row label="Source" value={detail.acquisition_source ?? "—"} />
                      <Row label="Medium" value={detail.acquisition_medium ?? "—"} />
                      <Row label="Campaign" value={detail.acquisition_campaign ?? "—"} />
                      <Row label="Referrer" value={detail.acquisition_referrer ?? "—"} />
                      <Row label="Landing path" value={detail.acquisition_landing_path ?? "—"} />
                    </dl>
                  ) : (
                    <p className="py-2 text-xs text-muted-foreground">Direct / Unattributed</p>
                  )}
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
              </TabsContent>

              <TabsContent value="users" className="mt-4 space-y-3">
                {tabLoading && !users ? (
                  <div className="flex items-center justify-center gap-2 py-8 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" /> Loading users…
                  </div>
                ) : !users || users.length === 0 ? (
                  <p className="py-8 text-center text-sm text-muted-foreground">No users in this tenant.</p>
                ) : (
                  <div className="divide-y divide-border rounded-lg border border-border">
                    {users.map((u) => (
                      <div key={u.id} className="space-y-2 p-3">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <p className="text-sm font-medium text-foreground">{u.full_name || u.email}</p>
                            <p className="text-xs text-muted-foreground">{u.email}</p>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Badge variant="outline" className="text-xs">
                              {u.role || "Member"}
                            </Badge>
                            {!u.is_active && (
                              <Badge variant="destructive" className="text-xs">
                                Inactive
                              </Badge>
                            )}
                          </div>
                        </div>
                        {writesEnabled && canRunSuperadminActions && (
                          revokingUserId === u.id ? (
                            <div className="flex flex-col gap-2 pt-1 sm:flex-row">
                              <Input
                                value={revokeReason}
                                onChange={(e) => setRevokeReason(e.target.value)}
                                placeholder="Audit reason (min 3 chars)"
                                className="h-8 text-xs"
                              />
                              <div className="flex gap-1.5">
                                <Button
                                  size="sm"
                                  variant="destructive"
                                  className="h-8"
                                  disabled={revokeReason.trim().length < MIN_REASON_LENGTH}
                                  onClick={() => void handleRevokeUserSessions(u.id)}
                                >
                                  Confirm
                                </Button>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  className="h-8"
                                  onClick={() => {
                                    setRevokingUserId(null);
                                    setRevokeReason("");
                                  }}
                                >
                                  Cancel
                                </Button>
                              </div>
                            </div>
                          ) : (
                            <Button
                              size="sm"
                              variant="outline"
                              className="h-7 gap-1 text-xs"
                              onClick={() => setRevokingUserId(u.id)}
                            >
                              <LogOut className="h-3 w-3" aria-hidden="true" /> Force logout
                            </Button>
                          )
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </TabsContent>

              <TabsContent value="billing" className="mt-4 space-y-5">
                {tabLoading && !billing ? (
                  <div className="flex items-center justify-center gap-2 py-8 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" /> Loading billing…
                  </div>
                ) : !billing ? (
                  <p className="py-8 text-center text-sm text-muted-foreground">Billing details unavailable.</p>
                ) : (
                  <>
                    <dl className="divide-y divide-border">
                      <Row label="Plan" value={`${billing.plan_display_name} (${billing.plan_tier})`} />
                      <Row label="Subscription status" value={billing.subscription_status ?? "none"} />
                      <Row label="Quota source" value={billing.quota_source} />
                      <Row
                        label="Current period end"
                        value={
                          billing.current_period_end
                            ? new Date(billing.current_period_end).toLocaleDateString()
                            : "—"
                        }
                      />
                      <Row label="Cancel at period end" value={billing.cancel_at_period_end ? "Yes" : "No"} />
                      <Row label="Period spend" value={formatUsd(billing.period_cost_usd)} />
                      <Row label="Period tokens" value={formatNumber(billing.period_tokens)} />
                      <Row label="Period billable units" value={formatNumber(billing.period_billable_units)} />
                    </dl>

                    {writesEnabled && canRunSuperadminActions && (
                      <form onSubmit={handleUpdatePlan} className="space-y-3 rounded-lg border border-border p-3">
                        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                          Adjust Plan or Extend Trial
                        </h4>
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div className="grid gap-1.5">
                            <Label htmlFor="tenant-plan-tier">Plan tier</Label>
                            <select
                              id="tenant-plan-tier"
                              value={planTier}
                              onChange={(e) => setPlanTier(e.target.value)}
                              className="h-9 rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            >
                              <option value="starter">Starter</option>
                              <option value="pro">Pro</option>
                              <option value="enterprise">Enterprise</option>
                            </select>
                          </div>
                          <div className="grid gap-1.5">
                            <Label htmlFor="tenant-extend-trial">Extend trial (days)</Label>
                            <Input
                              id="tenant-extend-trial"
                              type="number"
                              min={1}
                              max={90}
                              placeholder="Optional (1–90)"
                              value={extendDays}
                              onChange={(e) => setExtendDays(e.target.value)}
                            />
                          </div>
                        </div>
                        <div className="grid gap-1.5">
                          <Label htmlFor="tenant-plan-reason">Operator reason (required)</Label>
                          <Input
                            id="tenant-plan-reason"
                            placeholder="e.g. Approved 14-day pilot extension"
                            value={planReason}
                            onChange={(e) => setPlanReason(e.target.value)}
                          />
                        </div>
                        <Button
                          type="submit"
                          size="sm"
                          disabled={planSaving || planReason.trim().length < MIN_REASON_LENGTH}
                        >
                          {planSaving && <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />}
                          Save plan update
                        </Button>
                      </form>
                    )}
                  </>
                )}
              </TabsContent>

              <TabsContent value="diagnostics" className="mt-4 space-y-4">
                {tabLoading && !diagnostics ? (
                  <div className="flex items-center justify-center gap-2 py-8 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" /> Loading diagnostics…
                  </div>
                ) : !diagnostics ? (
                  <p className="py-8 text-center text-sm text-muted-foreground">Diagnostics unavailable.</p>
                ) : (
                  <>
                    <dl className="divide-y divide-border">
                      <Row label="Failed connector syncs (7d)" value={formatNumber(diagnostics.failed_connector_syncs_7d)} />
                      <Row label="Failed queries (7d)" value={formatNumber(diagnostics.failed_queries_7d)} />
                      <Row label="Open voice escalations" value={formatNumber(diagnostics.open_voice_escalations)} />
                      <Row label="Active databases" value={formatNumber(diagnostics.active_databases)} />
                      <Row label="Total documents" value={formatNumber(diagnostics.total_documents)} />
                    </dl>

                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                        Recent Connector Failures
                      </h4>
                      {diagnostics.recent_connector_failures.length === 0 ? (
                        <p className="rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground">
                          No failed connector syncs recorded.
                        </p>
                      ) : (
                        <div className="divide-y divide-border rounded-lg border border-border">
                          {diagnostics.recent_connector_failures.map((f) => (
                            <div key={f.sync_run_id} className="space-y-1 p-3 text-xs">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-medium capitalize text-foreground">{f.provider}</span>
                                <span className="tabular-nums text-muted-foreground">
                                  {f.started_at ? new Date(f.started_at).toLocaleString() : "—"}
                                </span>
                              </div>
                              <p className="text-muted-foreground">
                                {f.error_summary || "Connector sync failed without error detail."}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </>
                )}
              </TabsContent>
            </Tabs>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
