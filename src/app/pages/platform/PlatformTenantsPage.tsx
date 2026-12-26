import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Building2, Loader2, RefreshCw, Search } from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { usePlatformContext } from "../../components/PlatformLayout";
import { isPlatformSuperadmin } from "../../utils/permissions";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card, CardContent } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/table";
import {
  ACTION_LABELS,
  apiErrorMessage,
  formatNumber,
  formatUsd,
  isWritesDisabledError,
  type AdminActionRequest,
  type PlatformAdminAction,
  type TenantDetail,
  type TenantFilterKey,
  type TenantItem,
} from "../admin/adminConsole";
import { TenantActionDialog } from "../admin/components/TenantActionDialog";
import { TenantDetailSheet } from "../admin/components/TenantDetailSheet";
import { TenantStatusBadge } from "../admin/components/TenantStatusBadge";

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

const VALID_FILTERS: TenantFilterKey[] = [
  "all",
  "trialing",
  "billing_attention",
  "near_limit",
  "suspended_cancelled",
];

const FILTER_OPTIONS: { key: TenantFilterKey; label: string }[] = [
  { key: "all", label: "All" },
  { key: "trialing", label: "Trialing" },
  { key: "billing_attention", label: "Billing attention" },
  { key: "near_limit", label: "Near quota limit" },
  { key: "suspended_cancelled", label: "Suspended & cancelled" },
];

function parseFilterParam(raw: string | null): TenantFilterKey {
  if (raw && (VALID_FILTERS as string[]).includes(raw)) {
    return raw as TenantFilterKey;
  }
  return "all";
}

function matchesFilter(tenant: TenantItem, filter: TenantFilterKey): boolean {
  const subStatus = (tenant.subscription_status ?? "").toLowerCase();
  switch (filter) {
    case "trialing":
      return tenant.status !== "suspended" && subStatus === "trialing";
    case "billing_attention":
      return Boolean(tenant.billing_attention_30d);
    case "near_limit":
      return tenant.status !== "suspended" && (tenant.usage ?? 0) >= 90;
    case "suspended_cancelled":
      return tenant.status === "suspended" || subStatus === "canceled" || subStatus === "cancelled";
    case "all":
    default:
      return true;
  }
}

export function PlatformTenantsPage() {
  const { platformUser } = usePlatformContext();
  const canSuperadmin = isPlatformSuperadmin(platformUser);

  const [searchParams, setSearchParams] = useSearchParams();
  const activeFilter = parseFilterParam(searchParams.get("filter"));

  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");

  const [selectedTenantId, setSelectedTenantId] = useState<number | null>(null);
  const [tenantDetail, setTenantDetail] = useState<TenantDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [pendingAction, setPendingAction] = useState<PlatformAdminAction | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [writesEnabled, setWritesEnabled] = useState(true);

  const loadTenants = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/tenants`, { headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to load tenants"));
        return;
      }
      setTenants(Array.isArray(body) ? body : []);
    } catch {
      toast.error("Network error while loading tenants");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadTenantDetail = useCallback(async (tenantId: number) => {
    setDetailLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/tenants/${tenantId}`, { headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to load tenant details"));
        return;
      }
      setTenantDetail(body as TenantDetail);
    } catch {
      toast.error("Failed to load tenant details");
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTenants();
  }, [loadTenants]);

  const setFilter = (next: TenantFilterKey) => {
    const updated = new URLSearchParams(searchParams);
    if (next === "all") {
      updated.delete("filter");
    } else {
      updated.set("filter", next);
    }
    setSearchParams(updated, { replace: true });
  };

  const openTenant = (tenantId: number) => {
    setSelectedTenantId(tenantId);
    setTenantDetail(null);
    loadTenantDetail(tenantId);
  };

  const selectedTenant = useMemo(
    () => tenants.find((t) => t.id === selectedTenantId) ?? null,
    [tenants, selectedTenantId]
  );

  const filteredTenants = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return tenants.filter((t) => {
      if (!matchesFilter(t, activeFilter)) return false;
      if (!q) return true;
      return (
        t.company.toLowerCase().includes(q) ||
        t.email.toLowerCase().includes(q) ||
        t.plan.toLowerCase().includes(q)
      );
    });
  }, [tenants, activeFilter, searchQuery]);

  const submitAction = async (request: AdminActionRequest, action: PlatformAdminAction) => {
    setSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}${request.path}`, {
        method: request.method,
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify(request.body),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        if (res.status === 403 && isWritesDisabledError(body)) {
          setWritesEnabled(false);
          setPendingAction(null);
        }
        toast.error(apiErrorMessage(body, `${ACTION_LABELS[action]} failed`));
        return;
      }
      toast.success(`${ACTION_LABELS[action]} completed`);
      setPendingAction(null);
      await Promise.all([
        loadTenants(),
        selectedTenantId ? loadTenantDetail(selectedTenantId) : Promise.resolve(),
      ]);
    } catch {
      toast.error(`${ACTION_LABELS[action]} failed: network error`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Tenants</h1>
          <p className="text-sm text-muted-foreground">
            Inspect organization usage, billing status, and operator controls.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={loadTenants} disabled={loading} className="gap-1.5">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Tenant filters">
          {FILTER_OPTIONS.map((opt) => {
            const active = activeFilter === opt.key;
            return (
              <Button
                key={opt.key}
                type="button"
                size="sm"
                variant={active ? "default" : "outline"}
                onClick={() => setFilter(opt.key)}
              >
                {opt.label}
              </Button>
            );
          })}
        </div>

        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search organization, email, or plan…"
            className="pl-9"
            aria-label="Search tenants"
          />
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {loading && tenants.length === 0 ? (
            <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" /> Loading tenants…
            </div>
          ) : filteredTenants.length === 0 ? (
            <div className="py-12 text-center text-muted-foreground">
              <Building2 className="mx-auto mb-2 h-8 w-8" aria-hidden="true" />
              <p className="text-sm font-medium text-foreground">No matching tenants</p>
              <p className="text-xs">Try clearing your search or switching the active filter.</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Organization</TableHead>
                  <TableHead>Plan</TableHead>
                  <TableHead>Usage</TableHead>
                  <TableHead>Capabilities</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Joined</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredTenants.map((tenant) => (
                  <TableRow
                    key={tenant.id}
                    tabIndex={0}
                    className="cursor-pointer hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    onClick={() => openTenant(tenant.id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        openTenant(tenant.id);
                      }
                    }}
                  >
                    <TableCell>
                      <div className="font-medium text-foreground">{tenant.company}</div>
                      <div className="text-xs text-muted-foreground">{tenant.email}</div>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm font-medium text-foreground">{tenant.plan}</span>
                        {tenant.subscription_status && (
                          <Badge variant="outline" className="text-xs capitalize">
                            {tenant.subscription_status}
                          </Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="tabular-nums">
                      <div className="text-sm font-medium text-foreground">{tenant.usage}%</div>
                      <div className="text-xs text-muted-foreground">
                        {formatNumber(tenant.period_queries ?? tenant.queries)} queries ·{" "}
                        {tenant.queries_remaining !== null && tenant.queries_remaining !== undefined
                          ? `${formatNumber(tenant.queries_remaining)} left`
                          : `${formatNumber(tenant.billable_units_remaining ?? 0)} units left`}{" "}
                        · {formatUsd(tenant.period_cost_usd)}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground tabular-nums">
                      {formatNumber(tenant.databases)} DB · {formatNumber(tenant.widgets_count ?? 0)} widgets ·{" "}
                      {formatNumber(tenant.connectors_count ?? 0)} connectors
                      {tenant.voice_enabled ? " · Voice" : ""}
                    </TableCell>
                    <TableCell>
                      <TenantStatusBadge status={tenant.status} />
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground tabular-nums">{tenant.joined}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <TenantDetailSheet
        open={selectedTenantId !== null}
        onOpenChange={(open) => {
          if (!open) {
            setSelectedTenantId(null);
            setTenantDetail(null);
          }
        }}
        detail={tenantDetail}
        loading={detailLoading}
        writesEnabled={writesEnabled}
        canRunSuperadminActions={canSuperadmin}
        onAction={(action) => setPendingAction(action)}
        onTenantUpdated={() => {
          void loadTenants();
          if (selectedTenantId) void loadTenantDetail(selectedTenantId);
        }}
      />

      <TenantActionDialog
        open={pendingAction !== null}
        action={pendingAction}
        tenant={selectedTenant}
        currentLimits={tenantDetail?.limits}
        submitting={submitting}
        onOpenChange={(open) => {
          if (!open) setPendingAction(null);
        }}
        onSubmit={submitAction}
      />
    </div>
  );
}
