import { Link, useNavigate } from "react-router";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import {
  Users,
  Database,
  Activity,
  Server,
  CheckCircle,
  ArrowLeft,
  Search,
  RefreshCw,
  Layers,
  ShieldAlert,
  Lock,
  ChevronRight,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/table";
import { Badge } from "../../components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { canAccessPlatformAdmin, formatRoleName } from "../../utils/permissions";
import {
  ACTION_LABELS,
  ADMIN_ACTIONS,
  apiErrorMessage,
  buildAuditLogQuery,
  formatUsd,
  isWritesDisabledError,
  type AdminActionRequest,
  type AuditLogPage,
  type LlmTelemetry,
  type PlatformAdminAction,
  type TenantDetail,
  type TenantItem,
} from "./adminConsole";
import { LlmTelemetryPanel } from "./components/LlmTelemetryPanel";
import { TenantActionDialog } from "./components/TenantActionDialog";
import { TenantDetailSheet } from "./components/TenantDetailSheet";
import { TenantStatusBadge } from "./components/TenantStatusBadge";
import { AuditLogTable } from "./components/AuditLogTable";

interface AdminStatCard {
  title: string;
  value: string;
  change: string;
  trend: string;
  key: string;
}

interface PlatformActivityPoint {
  date: string;
  queries: number;
  name?: string;
}

interface AdminStatsResponse {
  total_tenants: number;
  total_users: number;
  total_queries: number;
  active_databases: number;
  document_count: number;
  platform_stats: AdminStatCard[];
  platform_activity?: PlatformActivityPoint[];
}

interface SystemHealthResponse {
  status: string;
  active_db_pools: number;
  cached_dashboards_count: number;
}

const AUDIT_PAGE_SIZE = 25;
const ALL_ACTIONS = "all";

const PERMISSION_DENIED_MESSAGE =
  "Access denied by security gateway (HTTP 403 Forbidden): Platform Administrator credentials are required to inspect multi-tenant telemetry and diagnostics.";

function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${localStorage.getItem("token") ?? ""}` };
}

async function readJson(res: Response): Promise<unknown> {
  try {
    return await res.json();
  } catch {
    return null;
  }
}

export function AdminPanel() {
  const navigate = useNavigate();
  const [authChecking, setAuthChecking] = useState(true);
  const [authorized, setAuthorized] = useState(false);
  const [permissionError, setPermissionError] = useState<string | null>(null);

  const [stats, setStats] = useState<AdminStatsResponse | null>(null);
  const [tenants, setTenants] = useState<TenantItem[]>([]);
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [telemetry, setTelemetry] = useState<LlmTelemetry | null>(null);
  const [loadingData, setLoadingData] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

  const [selectedTenantId, setSelectedTenantId] = useState<number | null>(null);
  const [tenantDetail, setTenantDetail] = useState<TenantDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [pendingAction, setPendingAction] = useState<PlatformAdminAction | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [writesEnabled, setWritesEnabled] = useState(true);

  const [auditPage, setAuditPage] = useState<AuditLogPage | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditOffset, setAuditOffset] = useState(0);
  const [auditAction, setAuditAction] = useState<string>(ALL_ACTIONS);
  const [auditTenant, setAuditTenant] = useState<string>(ALL_ACTIONS);

  // 1. Role verification check with explicit platform authority check
  useEffect(() => {
    const checkAdminAccess = async () => {
      const token = localStorage.getItem("token");
      if (!token) {
        toast.error("Please sign in as Platform Administrator to access this area");
        navigate("/login");
        return;
      }
      try {
        const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!res.ok) {
          setPermissionError("Session expired or invalid credentials. Please sign in again.");
          setAuthorized(false);
          return;
        }
        const user = await res.json();

        // Strict platform admin authority boundary check (Sprint NR-1.1-A-T01)
        if (!canAccessPlatformAdmin(user)) {
          setPermissionError(
            `Platform Administrator Privileges Required. Your account is authenticated with tenant role "${formatRoleName(user.role)}", which is restricted to organization resources and does not have platform-level governance authority.`
          );
          setAuthorized(false);
          return;
        }

        setAuthorized(true);
        setPermissionError(null);
      } catch {
        setPermissionError("Network connection error while validating platform administrative authority.");
        setAuthorized(false);
      } finally {
        setAuthChecking(false);
      }
    };

    checkAdminAccess();
  }, [navigate]);

  // 2. Fetch live stats, tenants, health and LLM gateway telemetry
  const fetchAdminData = useCallback(async () => {
    setLoadingData(true);
    setLoadError(null);
    try {
      const headers = authHeaders();
      const [statsRes, tenantsRes, healthRes, telemetryRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/admin/stats`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/tenants`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/system-health`, { headers }),
        fetch(`${API_BASE_URL}/api/admin/llm-telemetry`, { headers }),
      ]);

      // Security policy boundary enforcement (HTTP 403 Forbidden)
      if ([statsRes, tenantsRes, healthRes, telemetryRes].some((r) => r.status === 403)) {
        setPermissionError(PERMISSION_DENIED_MESSAGE);
        toast.error("Permission denied: Platform Administrator access required");
        return;
      }

      const failed: string[] = [];
      if (statsRes.ok) setStats(await statsRes.json());
      else failed.push("stats");
      if (tenantsRes.ok) setTenants(await tenantsRes.json());
      else failed.push("tenants");
      if (healthRes.ok) setHealth(await healthRes.json());
      else failed.push("system-health");
      if (telemetryRes.ok) setTelemetry(await telemetryRes.json());
      else failed.push("LLM gateway");

      if (failed.length > 0) {
        const message = `Failed to load admin ${failed.join(", ")} telemetry`;
        setLoadError(message);
        toast.error(message);
      }
    } catch (err) {
      console.error("Error loading admin data:", err);
      setLoadError("Failed to load admin telemetry");
      toast.error("Failed to load admin telemetry");
    } finally {
      setLoadingData(false);
    }
  }, []);

  const fetchTenantDetail = useCallback(async (tenantId: number) => {
    setDetailLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/tenants/${tenantId}`, { headers: authHeaders() });
      if (!res.ok) {
        toast.error(apiErrorMessage(await readJson(res), "Failed to load tenant details"));
        return;
      }
      setTenantDetail(await res.json());
    } catch {
      toast.error("Failed to load tenant details");
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const fetchAuditLogs = useCallback(async () => {
    setAuditLoading(true);
    try {
      const path = buildAuditLogQuery({
        limit: AUDIT_PAGE_SIZE,
        offset: auditOffset,
        action: auditAction === ALL_ACTIONS ? undefined : auditAction,
        targetTenantId: auditTenant === ALL_ACTIONS ? null : Number(auditTenant),
      });
      const res = await fetch(`${API_BASE_URL}${path}`, { headers: authHeaders() });
      if (!res.ok) {
        toast.error(apiErrorMessage(await readJson(res), "Failed to load audit log"));
        return;
      }
      setAuditPage(await res.json());
    } catch {
      toast.error("Failed to load audit log");
    } finally {
      setAuditLoading(false);
    }
  }, [auditOffset, auditAction, auditTenant]);

  useEffect(() => {
    if (authorized) fetchAdminData();
  }, [authorized, fetchAdminData]);

  useEffect(() => {
    if (authorized) fetchAuditLogs();
  }, [authorized, fetchAuditLogs]);

  const openTenant = (tenantId: number) => {
    setSelectedTenantId(tenantId);
    setTenantDetail(null);
    fetchTenantDetail(tenantId);
  };

  const submitAction = async (request: AdminActionRequest, action: PlatformAdminAction) => {
    setSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}${request.path}`, {
        method: request.method,
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify(request.body),
      });
      const body = await readJson(res);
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
        fetchAdminData(),
        fetchAuditLogs(),
        selectedTenantId ? fetchTenantDetail(selectedTenantId) : Promise.resolve(),
      ]);
    } catch {
      toast.error(`${ACTION_LABELS[action]} failed: network error`);
    } finally {
      setSubmitting(false);
    }
  };

  const filteredTenants = useMemo(() => {
    if (!searchQuery.trim()) return tenants;
    const q = searchQuery.toLowerCase();
    return tenants.filter(
      (t) =>
        t.company.toLowerCase().includes(q) ||
        t.email.toLowerCase().includes(q) ||
        t.plan.toLowerCase().includes(q)
    );
  }, [tenants, searchQuery]);

  const tenantNames = useMemo(
    () => Object.fromEntries(tenants.map((t) => [t.id, t.company])) as Record<number, string>,
    [tenants]
  );

  if (authChecking) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background text-muted-foreground font-medium">
        Checking admin authorization...
      </div>
    );
  }

  // Graceful Permission Error Banner (Sprint NR-1.1-A-T09)
  if (permissionError) {
    return (
      <div className="min-h-screen bg-background flex flex-col justify-center items-center p-6">
        <Card className="max-w-lg w-full shadow-lg border-destructive/30">
          <CardHeader className="text-center pb-2">
            <div className="w-14 h-14 bg-destructive/10 border border-destructive/30 text-destructive rounded-2xl flex items-center justify-center mx-auto mb-3 shadow-xs">
              <ShieldAlert className="w-8 h-8" />
            </div>
            <CardTitle className="text-xl font-bold text-foreground">
              Platform Permission Boundary
            </CardTitle>
            <div className="flex justify-center mt-1">
              <Badge variant="outline" className="text-xs bg-destructive/10 text-destructive border-destructive/30 font-semibold gap-1">
                <Lock className="w-3 h-3" />
                HTTP 403 Forbidden
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-4 pt-2 text-center">
            <p className="text-sm text-muted-foreground leading-relaxed">
              {permissionError}
            </p>

            <div className="p-3 bg-muted rounded-lg text-left text-xs text-muted-foreground border border-border space-y-1">
              <div className="font-semibold text-foreground">Security Policy Notice:</div>
              <p>
                Platform administrator control centers are strictly isolated from tenant operations. General organization administrators cannot access global cross-tenant telemetry.
              </p>
            </div>

            <div className="pt-2 flex flex-col sm:flex-row gap-2 justify-center">
              <Button onClick={() => navigate("/dashboard")} className="font-medium">
                <ArrowLeft className="w-4 h-4 mr-2" />
                Return to Dashboard
              </Button>
              <Button
                variant="outline"
                onClick={() => {
                  localStorage.removeItem("token");
                  navigate("/login");
                }}
              >
                Sign in as Operator
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  if (!authorized) {
    return null;
  }

  const statIcons: Record<string, typeof Activity> = {
    tenants: Users,
    queries: Activity,
    databases: Database,
    health: Server,
  };

  const statCards = stats?.platform_stats || [
    { title: "Total Tenants", value: "0", change: "+0%", trend: "neutral", key: "tenants" },
    { title: "Total Queries", value: "0", change: "+0%", trend: "neutral", key: "queries" },
    { title: "Active Databases", value: "0", change: "+0%", trend: "neutral", key: "databases" },
    { title: "System Health", value: "—", change: "", trend: "neutral", key: "health" },
  ];

  const selectedTenant = tenants.find((t) => t.id === selectedTenantId) ?? null;
  const actionTarget = tenantDetail
    ? { id: tenantDetail.id, company: tenantDetail.company }
    : selectedTenant
      ? { id: selectedTenant.id, company: selectedTenant.company }
      : null;

  return (
    <div className="min-h-screen bg-background text-foreground">
      {/* Top Bar */}
      <header className="bg-card border-b border-border px-6 py-4 sticky top-0 z-10">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <Button asChild variant="ghost" size="icon">
              <Link to="/dashboard" aria-label="Back to dashboard">
                <ArrowLeft className="w-5 h-5" />
              </Link>
            </Button>
            <div>
              <h1 className="text-xl font-semibold text-foreground">Admin Control Center</h1>
              <p className="text-xs text-muted-foreground">Platform-wide multi-tenant observability</p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Badge variant="outline" className="gap-2 border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
              <div className="w-2 h-2 bg-emerald-500 rounded-full animate-pulse" />
              {health?.status === "healthy" ? "All Systems Operational" : "System Active"}
            </Badge>
            <Button
              onClick={fetchAdminData}
              variant="outline"
              size="sm"
              className="gap-2 text-xs"
              disabled={loadingData}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingData ? "animate-spin" : ""}`} />
              Refresh
            </Button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto p-6 space-y-6">
        {loadError && (
          <div className="flex items-center justify-between gap-4 rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
            <span>{loadError}</span>
            <Button variant="outline" size="sm" onClick={fetchAdminData} disabled={loadingData}>
              Retry
            </Button>
          </div>
        )}

        <Tabs defaultValue="overview" className="space-y-6">
          <TabsList>
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="tenants">Tenants</TabsTrigger>
            <TabsTrigger value="audit">Audit Log</TabsTrigger>
          </TabsList>

          <TabsContent value="overview" className="space-y-6">
            {/* Stats Grid */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
              {statCards.map((stat) => {
                const Icon = statIcons[stat.key] || Activity;
                return (
                  <Card key={stat.title}>
                    <CardContent className="p-6">
                      <div className="flex items-center justify-between mb-4">
                        <div className="w-10 h-10 rounded-lg bg-gradient-to-br from-blue-500 to-purple-600 flex items-center justify-center">
                          <Icon className="w-5 h-5 text-white" />
                        </div>
                        <span className="text-xs text-emerald-600 dark:text-emerald-400 font-medium">{stat.change}</span>
                      </div>
                      <h3 className="text-2xl font-bold mb-1 text-foreground">{stat.value}</h3>
                      <p className="text-sm text-muted-foreground">{stat.title}</p>
                    </CardContent>
                  </Card>
                );
              })}
            </div>

            {/* Live LLM gateway & cost telemetry (FE-1.1-B-T02) */}
            {telemetry ? (
              <LlmTelemetryPanel telemetry={telemetry} />
            ) : (
              <Card>
                <CardContent className="py-10 text-center text-sm text-muted-foreground">
                  {loadingData ? "Loading LLM gateway telemetry…" : "LLM gateway telemetry is unavailable."}
                </CardContent>
              </Card>
            )}

            <div className="grid lg:grid-cols-2 gap-6">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base font-semibold">Global Platform Activity Curve</CardTitle>
                </CardHeader>
                <CardContent>
                  <ResponsiveContainer width="100%" height={260}>
                    <AreaChart data={stats?.platform_activity ?? []}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                      <XAxis dataKey="name" stroke="var(--muted-foreground)" fontSize={12} />
                      <YAxis stroke="var(--muted-foreground)" fontSize={12} allowDecimals={false} />
                      <Tooltip
                        content={({ active, payload }) => {
                          if (active && payload && payload.length) {
                            const pt = payload[0].payload as PlatformActivityPoint;
                            return (
                              <div className="bg-popover text-popover-foreground p-2 border border-border rounded shadow-sm text-xs">
                                <p className="font-semibold">{pt.date} ({pt.name})</p>
                                <p className="text-muted-foreground">{pt.queries} Queries</p>
                              </div>
                            );
                          }
                          return null;
                        }}
                      />
                      <Area type="monotone" dataKey="queries" stroke="var(--chart-3)" fill="var(--chart-3)" fillOpacity={0.2} />
                    </AreaChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              {/* System Health Indicators */}
              <Card>
                <CardHeader>
                  <CardTitle className="text-base font-semibold">Service Health & Pool Metrics</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="p-4 rounded-lg border border-border bg-muted/40 flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <Server className="w-5 h-5 text-primary" />
                      <div>
                        <p className="font-medium text-sm text-foreground">Database Engine Pools</p>
                        <p className="text-xs text-muted-foreground">Live active connection pool instances</p>
                      </div>
                    </div>
                    <Badge variant="outline" className="font-mono text-xs">
                      {health?.active_db_pools ?? 0} active
                    </Badge>
                  </div>

                  <div className="p-4 rounded-lg border border-border bg-muted/40 flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <Layers className="w-5 h-5 text-primary" />
                      <div>
                        <p className="font-medium text-sm text-foreground">Cached Dashboards</p>
                        <p className="text-xs text-muted-foreground">In-memory Redis/TTL cache slots</p>
                      </div>
                    </div>
                    <Badge variant="outline" className="font-mono text-xs">
                      {health?.cached_dashboards_count ?? 0} cached
                    </Badge>
                  </div>

                  <div className="p-4 rounded-lg border border-border bg-muted/40 flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <CheckCircle className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
                      <div>
                        <p className="font-medium text-sm text-foreground">API Gateway Status</p>
                        <p className="text-xs text-muted-foreground">FastAPI ASGI Core Engine</p>
                      </div>
                    </div>
                    <Badge
                      variant="outline"
                      className={
                        health?.status === "healthy"
                          ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                          : "border-amber-500/40 bg-amber-500/15 text-amber-700 dark:text-amber-300"
                      }
                    >
                      {health?.status === "healthy" ? "Healthy" : health?.status || "Checking"}
                    </Badge>
                  </div>
                </CardContent>
              </Card>
            </div>
          </TabsContent>

          <TabsContent value="tenants">
            <Card>
              <CardHeader>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div>
                    <CardTitle className="text-base font-semibold">
                      Registered Tenants ({filteredTenants.length})
                    </CardTitle>
                    <p className="text-xs text-muted-foreground mt-1">Select a tenant to inspect usage and run audited actions</p>
                  </div>
                  <div className="relative">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
                    <Input
                      placeholder="Search tenants or admin emails..."
                      className="pl-10 w-full sm:w-[280px]"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                    />
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {loadingData && tenants.length === 0 ? (
                  <div className="py-12 text-center text-muted-foreground space-y-2">
                    <RefreshCw className="w-6 h-6 animate-spin mx-auto text-primary" />
                    <p className="text-sm font-medium">Loading tenants...</p>
                  </div>
                ) : filteredTenants.length > 0 ? (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Company</TableHead>
                        <TableHead>Plan</TableHead>
                        <TableHead>Users</TableHead>
                        <TableHead>Databases</TableHead>
                        <TableHead>Period cost</TableHead>
                        <TableHead>Quota used</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Joined</TableHead>
                        <TableHead className="sr-only">Open</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {filteredTenants.map((tenant) => (
                        <TableRow
                          key={tenant.id}
                          className="cursor-pointer hover:bg-muted/60 transition-colors"
                          onClick={() => openTenant(tenant.id)}
                        >
                          <TableCell>
                            <div>
                              <p className="font-medium text-sm text-foreground">{tenant.company}</p>
                              <p className="text-xs text-muted-foreground">{tenant.email}</p>
                            </div>
                          </TableCell>
                          <TableCell>
                            <Badge variant={tenant.plan === "Pro" ? "default" : "secondary"} className="text-xs">
                              {tenant.plan}
                            </Badge>
                          </TableCell>
                          <TableCell className="text-sm text-foreground">{tenant.users_count}</TableCell>
                          <TableCell className="text-sm text-foreground">{tenant.databases}</TableCell>
                          <TableCell className="text-sm font-medium text-foreground">
                            {formatUsd(tenant.period_cost_usd)}
                          </TableCell>
                          <TableCell>
                            <div className="flex items-center gap-2" title={`Quota source: ${tenant.quota_source ?? "default"}`}>
                              <div className="flex-1 bg-muted rounded-full h-2 max-w-[80px]">
                                <div
                                  className={`h-2 rounded-full ${tenant.usage >= 90 ? "bg-destructive" : "bg-primary"}`}
                                  style={{ width: `${Math.min(100, tenant.usage)}%` }}
                                />
                              </div>
                              <span className="text-xs text-muted-foreground">{tenant.usage}%</span>
                            </div>
                          </TableCell>
                          <TableCell>
                            <TenantStatusBadge status={tenant.status} />
                          </TableCell>
                          <TableCell className="text-xs text-muted-foreground whitespace-nowrap">{tenant.joined}</TableCell>
                          <TableCell>
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={`Open ${tenant.company}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                openTenant(tenant.id);
                              }}
                            >
                              <ChevronRight className="w-4 h-4" />
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                ) : (
                  <div className="py-12 text-center text-muted-foreground">
                    <Users className="w-10 h-10 mx-auto mb-2" />
                    <p className="font-medium text-base text-foreground">No Tenants Found</p>
                    <p className="text-xs mt-1">
                      {searchQuery ? "No tenants matched your search criteria." : "No tenants registered yet."}
                    </p>
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="audit">
            <Card>
              <CardHeader>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div>
                    <CardTitle className="text-base font-semibold">Platform Audit Log</CardTitle>
                    <p className="text-xs text-muted-foreground mt-1">Every superadmin action with operator and reason</p>
                  </div>
                  <div className="flex gap-2">
                    <Select
                      value={auditAction}
                      onValueChange={(v) => {
                        setAuditOffset(0);
                        setAuditAction(v);
                      }}
                    >
                      <SelectTrigger className="w-[180px]" aria-label="Filter by action">
                        <SelectValue placeholder="All actions" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={ALL_ACTIONS}>All actions</SelectItem>
                        {ADMIN_ACTIONS.map((a) => (
                          <SelectItem key={a} value={a}>
                            {ACTION_LABELS[a]}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Select
                      value={auditTenant}
                      onValueChange={(v) => {
                        setAuditOffset(0);
                        setAuditTenant(v);
                      }}
                    >
                      <SelectTrigger className="w-[180px]" aria-label="Filter by tenant">
                        <SelectValue placeholder="All tenants" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={ALL_ACTIONS}>All tenants</SelectItem>
                        {tenants.map((t) => (
                          <SelectItem key={t.id} value={String(t.id)}>
                            {t.company}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <AuditLogTable
                  page={auditPage}
                  loading={auditLoading}
                  tenantNames={tenantNames}
                  onPageChange={setAuditOffset}
                />
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </main>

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
        onAction={setPendingAction}
      />

      <TenantActionDialog
        open={pendingAction !== null}
        action={pendingAction}
        tenant={actionTarget}
        currentLimits={tenantDetail?.limits ?? null}
        submitting={submitting}
        onOpenChange={(open) => !open && setPendingAction(null)}
        onSubmit={submitAction}
      />
    </div>
  );
}
