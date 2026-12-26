import { useCallback, useEffect, useMemo, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Card, CardContent } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import {
  ACTION_LABELS,
  ADMIN_ACTIONS,
  apiErrorMessage,
  buildAuditExportUrl,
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
  const [exporting, setExporting] = useState<"csv" | "json" | null>(null);
  const [actionFilter, setActionFilter] = useState<string>(ALL_FILTER);
  const [tenantFilter, setTenantFilter] = useState<string>(ALL_FILTER);
  const [actorEmail, setActorEmail] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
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
        actorEmail: actorEmail.trim() || undefined,
        fromDate: fromDate ? `${fromDate}T00:00:00Z` : undefined,
        toDate: toDate ? `${toDate}T23:59:59Z` : undefined,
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
  }, [offset, actionFilter, tenantFilter, actorEmail, fromDate, toDate]);

  useEffect(() => {
    loadTenants();
  }, [loadTenants]);

  useEffect(() => {
    loadAuditLogs();
  }, [loadAuditLogs]);

  const handleExport = async (format: "csv" | "json") => {
    setExporting(format);
    try {
      const path = buildAuditExportUrl({
        format,
        action: actionFilter === ALL_FILTER ? undefined : actionFilter,
        targetTenantId: tenantFilter === ALL_FILTER ? null : Number(tenantFilter),
        actorEmail: actorEmail.trim() || undefined,
        fromDate: fromDate ? `${fromDate}T00:00:00Z` : undefined,
        toDate: toDate ? `${toDate}T23:59:59Z` : undefined,
      });
      const res = await fetch(`${API_BASE_URL}${path}`, { headers: authHeaders() });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        toast.error(apiErrorMessage(body, `Failed to export ${format.toUpperCase()}`));
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `platform-audit.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success(`Exported audit log as ${format.toUpperCase()}`);
    } catch {
      toast.error(`Network error while exporting ${format.toUpperCase()}`);
    } finally {
      setExporting(null);
    }
  };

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
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleExport("csv")}
            disabled={exporting !== null}
            className="gap-1.5"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            {exporting === "csv" ? "Exporting…" : "Export CSV"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleExport("json")}
            disabled={exporting !== null}
            className="gap-1.5"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            {exporting === "json" ? "Exporting…" : "Export JSON"}
          </Button>
          <Button variant="outline" size="sm" onClick={loadAuditLogs} disabled={loading} className="gap-1.5">
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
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

        <div className="flex flex-col gap-1">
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

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-actor-filter" className="text-xs font-medium text-muted-foreground">
            Operator email
          </label>
          <Input
            id="audit-actor-filter"
            value={actorEmail}
            onChange={(e) => {
              setOffset(0);
              setActorEmail(e.target.value);
            }}
            placeholder="Filter by email…"
            className="h-9 w-48"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-from-date" className="text-xs font-medium text-muted-foreground">
            From
          </label>
          <Input
            id="audit-from-date"
            type="date"
            value={fromDate}
            onChange={(e) => {
              setOffset(0);
              setFromDate(e.target.value);
            }}
            className="h-9 w-40"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="audit-to-date" className="text-xs font-medium text-muted-foreground">
            To
          </label>
          <Input
            id="audit-to-date"
            type="date"
            value={toDate}
            onChange={(e) => {
              setOffset(0);
              setToDate(e.target.value);
            }}
            className="h-9 w-40"
          />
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
