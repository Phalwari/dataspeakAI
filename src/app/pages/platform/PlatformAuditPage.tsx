import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Card, CardContent } from "../../components/ui/card";
import {
  ACTION_LABELS,
  ADMIN_ACTIONS,
  apiErrorMessage,
  buildAuditLogQuery,
  type AuditLogPage,
  type TenantItem,
} from "../admin/adminConsole";
import { AuditLogTable } from "../admin/components/AuditLogTable";

const AUDIT_PAGE_SIZE = 25;
const ALL_FILTER = "__all__";

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function PlatformAuditPage() {
  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [auditPage, setAuditPage] = useState<AuditLogPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionFilter, setActionFilter] = useState<string>(ALL_FILTER);
  const [tenantFilter, setTenantFilter] = useState<string>(ALL_FILTER);
  const [offset, setOffset] = useState(0);

  const loadTenants = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/tenants`, { headers: authHeaders() });
      if (res.ok) {
        const body = await res.json();
        if (Array.isArray(body)) setTenants(body);
      }
    } catch {
      // Non-fatal: AuditLogTable falls back to #<id> if tenant names cannot be loaded.
    }
  }, []);

  const loadAuditLogs = useCallback(async () => {
    setLoading(true);
    try {
      const path = buildAuditLogQuery({
        limit: AUDIT_PAGE_SIZE,
        offset,
        action: actionFilter === ALL_FILTER ? undefined : actionFilter,
        targetTenantId: tenantFilter === ALL_FILTER ? null : Number(tenantFilter),
      });
      const res = await fetch(`${API_BASE_URL}${path}`, { headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to load audit log"));
        return;
      }
      setAuditPage(body as AuditLogPage);
    } catch {
      toast.error("Network error while loading audit log");
    } finally {
      setLoading(false);
    }
  }, [offset, actionFilter, tenantFilter]);

  useEffect(() => {
    loadTenants();
  }, [loadTenants]);

  useEffect(() => {
    loadAuditLogs();
  }, [loadAuditLogs]);

  const tenantNames = useMemo(
    () => Object.fromEntries(tenants.map((t) => [t.id, t.company])),
    [tenants]
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Audit Log</h1>
          <p className="text-sm text-muted-foreground">
            Immutable cross-tenant operator and platform team accountability trail.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={loadAuditLogs} disabled={loading} className="gap-1.5">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2">
          <label htmlFor="audit-action-filter" className="text-xs font-medium text-muted-foreground">
            Action
          </label>
          <select
            id="audit-action-filter"
            value={actionFilter}
            onChange={(e) => {
              setOffset(0);
              setActionFilter(e.target.value);
            }}
            className="h-9 rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value={ALL_FILTER}>All actions</option>
            {ADMIN_ACTIONS.map((a) => (
              <option key={a} value={a}>
                {ACTION_LABELS[a]}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="audit-tenant-filter" className="text-xs font-medium text-muted-foreground">
            Tenant
          </label>
          <select
            id="audit-tenant-filter"
            value={tenantFilter}
            onChange={(e) => {
              setOffset(0);
              setTenantFilter(e.target.value);
            }}
            className="h-9 rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value={ALL_FILTER}>All tenants</option>
            {tenants.map((t) => (
              <option key={t.id} value={String(t.id)}>
                {t.company}
              </option>
            ))}
          </select>
        </div>
      </div>

      <Card>
        <CardContent className="p-4">
          <AuditLogTable
            page={auditPage}
            loading={loading}
            tenantNames={tenantNames}
            onPageChange={setOffset}
          />
        </CardContent>
      </Card>
    </div>
  );
}
