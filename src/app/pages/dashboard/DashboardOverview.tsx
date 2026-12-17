import { useState, useEffect, useMemo } from "react";
import { Link, useNavigate, useOutletContext } from "react-router";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import { OnboardingChecklist } from "../../components/walkthrough/OnboardingChecklist";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import {
  TrendingUp,
  Database,
  Activity,
  Crown,
  MessagesSquare,
  FileText,
  MessageSquare,
  PlusCircle,
  Upload,
  RefreshCw,
  CheckCircle2,
  XCircle,
  ArrowRight,
  Sparkles,
  PieChart as PieChartIcon,
  CalendarDays,
  SlidersHorizontal,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { StatCard } from "../../components/cosmic";
import { PageHeader, PageShell } from "../../components/shell/PageShell";
import { KPI_ART, engineLogos, fileTypeLogos, logosOr, type SourceLogo } from "../../utils/sourceLogos";
import { Button } from "../../components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import {
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";

const CHART_AXIS = { fill: "var(--muted-foreground)", fontSize: 12 };
const CHART_GRID = "var(--overview-chart-grid)";

interface OverviewData {
  total_queries: number;
  connected_databases: number;
  uploaded_documents: number;
  api_calls_today: number;
  subscription_plan: string;
  database_activity?: Array<{
    name: string;
    db_type?: string;
    queries: number;
  }>;
  recent_queries: Array<{
    id: number;
    question: string;
    database: string;
    status: string;
    time: string;
    created_at: string;
  }>;
}

interface DailyUsagePoint {
  date: string;
  requests: number;
  tokens?: number;
  errors?: number;
}

interface UsageReport {
  daily: DailyUsagePoint[];
}

interface ChartBucketPoint {
  label: string;
  rangeLabel: string;
  requests: number;
  tokens: number;
  errors: number;
}

interface SourceBreakdownItem {
  key: string;
  name: string;
  tag: string;
  value: number;
  color: string;
  gradientFrom: string;
  gradientTo: string;
}

const DONUT_PALETTE = [
  { color: "#e91e78", gradientFrom: "#f43f8e", gradientTo: "#d81b60" }, // Hot Magenta-Pink
  { color: "#e67e00", gradientFrom: "#fb923c", gradientTo: "#d97706" }, // Rich Warm Orange (from pic)
  { color: "#10b981", gradientFrom: "#34d399", gradientTo: "#059669" }, // Vivid Emerald
  { color: "#3b82f6", gradientFrom: "#60a5fa", gradientTo: "#2563eb" }, // Electric Royal Blue
  { color: "#06b6d4", gradientFrom: "#22d3ee", gradientTo: "#0891b2" }, // Bright Aqua-Cyan
  { color: "#8b5cf6", gradientFrom: "#c084fc", gradientTo: "#7c3aed" }, // Luminous Violet
] as const;

const ENGINE_META: Record<string, { name: string; tag: string }> = {
  postgresql: { name: "PostgreSQL", tag: "PG" },
  postgres: { name: "PostgreSQL", tag: "PG" },
  mysql: { name: "MySQL", tag: "MY" },
  mariadb: { name: "MariaDB", tag: "MD" },
  mongodb: { name: "MongoDB", tag: "MG" },
  sqlite: { name: "SQLite", tag: "SQ" },
  mssql: { name: "SQL Server", tag: "MS" },
  oracle: { name: "Oracle DB", tag: "OR" },
};

const RANGE_OPTIONS = [
  { value: "1", label: "Today" },
  { value: "3", label: "Last 3 Days" },
  { value: "7", label: "Last 7 Days" },
  { value: "14", label: "Last 14 Days" },
  { value: "30", label: "Last 30 Days" },
  { value: "90", label: "Last 90 Days" },
  { value: "custom", label: "Custom range..." },
] as const;

function parseIsoDateLocal(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, (m || 1) - 1, d || 1);
}

function formatShortDate(iso: string): string {
  return parseIsoDateLocal(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

function toIsoLocal(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function DashboardOverview() {
  const navigate = useNavigate();
  const outletCtx = useOutletContext<DashboardOutletContext | undefined>();
  const [data, setData] = useState<OverviewData | null>(null);
  const [datasetCount, setDatasetCount] = useState(0);
  const [widgetKeyCount, setWidgetKeyCount] = useState(0);
  const [documentLogos, setDocumentLogos] = useState<SourceLogo[]>([]);
  const [dailyUsage, setDailyUsage] = useState<DailyUsagePoint[]>([]);
  const [hoveredSourceIndex, setHoveredSourceIndex] = useState<number | null>(null);
  const [selectedSourceIndex, setSelectedSourceIndex] = useState<number | null>(null);
  const [rangePreset, setRangePreset] = useState<string>("90");
  const [customStartDate, setCustomStartDate] = useState<string>(() => {
    const d = new Date();
    d.setDate(d.getDate() - 60);
    return toIsoLocal(d);
  });
  const [customEndDate, setCustomEndDate] = useState<string>(() => toIsoLocal(new Date()));
  const [usageRefreshKey, setUsageRefreshKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [usageLoading, setUsageLoading] = useState(true);
  const [usageError, setUsageError] = useState<string | null>(null);

  const fetchOverview = async () => {
    setLoading(true);
    setError(null);
    try {
      const token = localStorage.getItem("token");
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const [overviewRes, datasetsRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/overview`, { headers }),
        fetch(`${API_BASE_URL}/api/files/datasets`, { headers }),
      ]);

      if (!overviewRes.ok) {
        throw new Error(`Failed to load overview: ${overviewRes.statusText}`);
      }
      if (!datasetsRes.ok) {
        throw new Error(`Failed to load uploaded datasets: ${datasetsRes.statusText}`);
      }

      const [overviewJson, datasetsJson] = await Promise.all([
        overviewRes.json(),
        datasetsRes.json(),
      ]);
      if (!Array.isArray(datasetsJson)) {
        throw new Error("The uploaded dataset response is invalid");
      }
      setData(overviewJson);
      setDatasetCount(datasetsJson.length);
    } catch (err: any) {
      console.error("Dashboard overview fetch error:", err);
      setError(err.message || "Failed to load dashboard overview");
      toast.error("Could not load live dashboard analytics");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchOverview();
  }, []);

  // File-type logos & optional widget key count for OnboardingChecklist.
  useEffect(() => {
    let cancelled = false;
    const token = localStorage.getItem("token");
    if (!token) return;
    const headers = { Authorization: `Bearer ${token}` };
    fetch(`${API_BASE_URL}/api/documents`, { headers })
      .then((res) => (res.ok ? res.json() : []))
      .then((docs) => {
        if (!cancelled && Array.isArray(docs)) setDocumentLogos(fileTypeLogos(docs));
      })
      .catch(() => {});
    fetch(`${API_BASE_URL}/api/keys/widget`, { headers })
      .then((res) => (res.ok ? res.json() : []))
      .then((keys) => {
        if (!cancelled && Array.isArray(keys)) setWidgetKeyCount(keys.length);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    const fetchUsage = async () => {
      setUsageLoading(true);
      setUsageError(null);
      try {
        const token = localStorage.getItem("token");
        const params =
          rangePreset === "custom"
            ? new URLSearchParams({
                start_date: customStartDate,
                end_date: customEndDate,
              })
            : new URLSearchParams({
                days: String(Math.max(1, Math.min(730, Number(rangePreset) || 90))),
              });
        const res = await fetch(
          `${API_BASE_URL}/api/overview/query-timeline?${params.toString()}`,
          {
            headers: token ? { Authorization: `Bearer ${token}` } : {},
          }
        );
        if (!res.ok) {
          throw new Error(`Failed to load query timeline: ${res.statusText}`);
        }

        const usage: UsageReport = await res.json();
        if (!Array.isArray(usage.daily)) {
          throw new Error("The query timeline response is invalid");
        }
        if (!cancelled) setDailyUsage(usage.daily);
      } catch (err: any) {
        if (!cancelled) {
          console.error("Dashboard query timeline fetch error:", err);
          setUsageError(err.message || "Failed to load query timeline");
          toast.error("Could not load query analytics");
        }
      } finally {
        if (!cancelled) setUsageLoading(false);
      }
    };

    fetchUsage();
    return () => {
      cancelled = true;
    };
  }, [rangePreset, customStartDate, customEndDate, usageRefreshKey]);

  const handleRefresh = () => {
    fetchOverview();
    setUsageRefreshKey((key) => key + 1);
  };

  const { chartData, rangeTotalRequests, bucketLabel } = useMemo(() => {
    const filtered = dailyUsage;
    const total = filtered.reduce((acc, item) => acc + (item.requests || 0), 0);

    // > 120 days -> Monthly buckets (clean for 6mo-2yr custom ranges)
    if (filtered.length > 120) {
      const monthMap = new Map<string, ChartBucketPoint>();
      for (const item of filtered) {
        const dt = parseIsoDateLocal(item.date);
        const key = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
        const monthLbl = dt.toLocaleDateString("en-US", { month: "short", year: "2-digit" });
        const existing = monthMap.get(key);
        if (existing) {
          existing.requests += item.requests || 0;
          existing.tokens += item.tokens || 0;
          existing.errors += item.errors || 0;
        } else {
          monthMap.set(key, {
            label: monthLbl,
            rangeLabel: dt.toLocaleDateString("en-US", { month: "long", year: "numeric" }),
            requests: item.requests || 0,
            tokens: item.tokens || 0,
            errors: item.errors || 0,
          });
        }
      }
      return {
        chartData: Array.from(monthMap.values()),
        rangeTotalRequests: total,
        bucketLabel: "Monthly query execution volume",
      };
    }

    // 22-120 days -> Weekly buckets
    if (filtered.length > 21) {
      const buckets: ChartBucketPoint[] = [];
      for (let i = 0; i < filtered.length; i += 7) {
        const chunk = filtered.slice(i, i + 7);
        if (chunk.length === 0) continue;
        const first = formatShortDate(chunk[0].date);
        const last = formatShortDate(chunk[chunk.length - 1].date);
        const label = first === last ? first : `${first}–${last}`;
        buckets.push({
          label,
          rangeLabel: label,
          requests: chunk.reduce((sum, p) => sum + (p.requests || 0), 0),
          tokens: chunk.reduce((sum, p) => sum + (p.tokens || 0), 0),
          errors: chunk.reduce((sum, p) => sum + (p.errors || 0), 0),
        });
      }
      return {
        chartData: buckets,
        rangeTotalRequests: total,
        bucketLabel: "Daily & weekly query execution volume",
      };
    }

    const dailyPoints: ChartBucketPoint[] = filtered.map((item) => {
      const formatted = formatShortDate(item.date);
      return {
        label: formatted,
        rangeLabel: formatted,
        requests: item.requests || 0,
        tokens: item.tokens || 0,
        errors: item.errors || 0,
      };
    });
    return {
      chartData: dailyPoints,
      rangeTotalRequests: total,
      bucketLabel: "Daily query execution volume",
    };
  }, [dailyUsage]);

  const sourceData = useMemo<SourceBreakdownItem[]>(() => {
    const rawItems: Array<{ key: string; name: string; tag: string; value: number }> = [];

    if ((data?.uploaded_documents ?? 0) > 0) {
      rawItems.push({
        key: "documents",
        name: "Documents & PDFs",
        tag: "PDF",
        value: data?.uploaded_documents ?? 0,
      });
    }

    if (datasetCount > 0) {
      rawItems.push({
        key: "datasets",
        name: "CSV & Spreadsheets",
        tag: "CSV",
        value: datasetCount,
      });
    }

    const dbList = (data?.database_activity ?? []).filter((d) => Boolean(d.db_type));
    if (dbList.length > 0) {
      const countsByEngine = new Map<string, number>();
      for (const db of dbList) {
        const key = (db.db_type || "other").toLowerCase();
        countsByEngine.set(key, (countsByEngine.get(key) ?? 0) + 1);
      }
      for (const [engineKey, count] of countsByEngine.entries()) {
        const meta = ENGINE_META[engineKey] ?? {
          name: engineKey.toUpperCase(),
          tag: engineKey.slice(0, 2).toUpperCase(),
        };
        const existing = rawItems.find((i) => i.name === meta.name);
        if (existing) {
          existing.value += count;
        } else {
          rawItems.push({
            key: `db-${engineKey}`,
            name: meta.name,
            tag: meta.tag,
            value: count,
          });
        }
      }
    } else if ((data?.connected_databases ?? 0) > 0) {
      rawItems.push({
        key: "databases",
        name: "Connected Databases",
        tag: "DB",
        value: data?.connected_databases ?? 0,
      });
    }

    rawItems.sort((a, b) => b.value - a.value);

    return rawItems.map((item, idx) => {
      const swatch = DONUT_PALETTE[idx % DONUT_PALETTE.length];
      return {
        ...item,
        color: swatch.color,
        gradientFrom: swatch.gradientFrom,
        gradientTo: swatch.gradientTo,
      };
    });
  }, [data, datasetCount]);

  const sourceTotal = sourceData.reduce((total, source) => total + source.value, 0);
  const activeSourceIndex = hoveredSourceIndex ?? selectedSourceIndex;
  const activeSource =
    activeSourceIndex === null ? null : sourceData[activeSourceIndex] ?? null;

  if (loading) {
    return (
      <div className="premium-overview w-full space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <div className="h-8 w-56 rounded-lg bg-muted animate-pulse mb-2" />
            <div className="h-4 w-80 rounded-lg bg-muted/70 animate-pulse" />
          </div>
          <div className="h-9 w-24 rounded-xl bg-muted animate-pulse" />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {[1, 2, 3, 4, 5].map((i) => (
            <Card key={i} className="overview-kpi-card rounded-2xl animate-pulse">
              <CardContent className="p-5">
                <div className="flex items-center justify-between mb-5">
                  <div className="w-10 h-10 rounded-xl bg-muted" />
                </div>
                <div className="h-4 w-24 rounded bg-muted/80 mb-2" />
                <div className="h-8 w-16 rounded bg-muted mb-2" />
                <div className="h-3 w-28 rounded bg-muted/60" />
              </CardContent>
            </Card>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          {[1, 2].map((i) => (
            <Card key={i} className="overview-chart-card rounded-3xl animate-pulse">
              <CardHeader className="pt-6 px-7">
                <div className="h-6 w-44 rounded bg-muted" />
                <div className="h-4 w-64 rounded bg-muted/60 mt-2" />
              </CardHeader>
              <CardContent className="px-7 pb-6">
                <div className="h-[260px] rounded-2xl bg-muted/40" />
              </CardContent>
            </Card>
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[420px] space-y-4 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-destructive/10 text-destructive">
          <XCircle className="h-6 w-6" />
        </div>
        <div className="text-foreground font-semibold text-lg">{error}</div>
        <p className="text-muted-foreground text-sm max-w-md">
          Unable to connect to the analytics service. Please verify your connection or try again.
        </p>
        <Button onClick={fetchOverview} variant="outline" className="gap-2">
          <RefreshCw className="w-4 h-4" /> Try Again
        </Button>
      </div>
    );
  }

  const databaseLogos = engineLogos((data?.database_activity ?? []).map((d) => d.db_type));
  const statCards: Array<{
    title: string;
    value: string;
    detail: string;
    icon: typeof Activity;
    logos?: SourceLogo[];
  }> = [
    {
      title: "Total Queries",
      value: (data?.total_queries ?? 0).toLocaleString(),
      detail: "All-time workspace activity",
      icon: MessagesSquare,
      logos: [KPI_ART.queries],
    },
    {
      title: "Total Databases",
      value: (data?.connected_databases ?? 0).toString(),
      detail: data?.connected_databases
        ? databaseLogos.map((l) => l.alt).join(", ") || "Active data engines"
        : "None connected yet",
      icon: Database,
      logos: logosOr(data?.connected_databases ? databaseLogos : [], KPI_ART.database),
    },
    {
      title: "Total Documents",
      value: (data?.uploaded_documents ?? 0).toString(),
      detail: "Indexed for semantic search",
      icon: FileText,
      logos: logosOr(data?.uploaded_documents ? documentLogos : [], KPI_ART.documents),
    },
    {
      title: "API Calls Today",
      value: (data?.api_calls_today ?? 0).toLocaleString(),
      detail: "Requests today (UTC)",
      icon: Activity,
      logos: [KPI_ART.api],
    },
    {
      title: "Subscription Plan",
      value: data?.subscription_plan || "Starter",
      detail: "Active workspace tier",
      icon: Crown,
      logos: [KPI_ART.plan],
    },
  ];

  const hasQueries = (data?.total_queries ?? 0) > 0;
  const hasDatabases = (data?.connected_databases ?? 0) > 0;
  const hasDocuments = (data?.uploaded_documents ?? 0) > 0;
  const hasChartActivity = chartData.length > 0 && rangeTotalRequests > 0;

  return (
    <PageShell className="premium-overview">
      <PageHeader
        title="Dashboard Overview"
        subtitle="Real-time workspace activity, query execution volume, and connected engine breakdown."
        badge={
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs font-semibold text-emerald-600 dark:text-emerald-400">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" />
            Live telemetry
          </span>
        }
        actions={
          <Button
            onClick={handleRefresh}
            variant="outline"
            size="sm"
            disabled={loading || usageLoading}
            className="gap-2 rounded-xl"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading || usageLoading ? "animate-spin" : ""}`} /> Refresh
          </Button>
        }
      />

      {/* KPI Stats Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {statCards.map((stat) => (
          <StatCard
            key={stat.title}
            icon={<stat.icon />}
            logos={stat.logos}
            label={stat.title}
            value={stat.value}
            title={stat.value}
            note={stat.detail}
          />
        ))}
      </div>

      {/* Onboarding Checklist & Guided System Walkthrough Launcher */}
      <OnboardingChecklist
        subscriptionPlan={data?.subscription_plan}
        connectedDatabases={data?.connected_databases ?? 0}
        datasetCount={datasetCount}
        uploadedDocuments={data?.uploaded_documents ?? 0}
        totalQueries={data?.total_queries ?? 0}
        widgetKeyCount={widgetKeyCount}
        walkthroughCompletedAt={outletCtx?.walkthroughCompletedAt}
        onStartWalkthrough={() => {
          if (outletCtx?.startWalkthrough) {
            outletCtx.startWalkthrough();
          } else {
            navigate("/dashboard/billing");
          }
        }}
      />

      {/* Onboarding Banner if Zero Activity */}
      {(!hasQueries || !hasDatabases) && (
        <Card className="overflow-hidden rounded-2xl border border-border bg-card">
          <CardContent className="p-6">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div>
                <h3 className="text-base font-semibold text-foreground mb-1">
                  Get Started with DataSpeakAI
                </h3>
                <p className="text-sm text-muted-foreground">
                  {!hasDatabases
                    ? "Connect your SQL or NoSQL database to start running natural language queries."
                    : "Your database is connected! Ask your first data question in Conversational Chat."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                {!hasDatabases && (
                  <Button asChild size="sm" className="gap-2 bg-primary hover:bg-primary/90 text-primary-foreground">
                    <Link to="/dashboard/databases">
                      <PlusCircle className="w-4 h-4" /> Connect Database
                    </Link>
                  </Button>
                )}
                {!hasDocuments && (
                  <Button asChild size="sm" variant="outline" className="gap-2 bg-card">
                    <Link to="/dashboard/upload-documents">
                      <Upload className="w-4 h-4" /> Upload Document
                    </Link>
                  </Button>
                )}
                <Button asChild size="sm" variant="outline" className="gap-2 bg-card">
                  <Link to="/dashboard/chat">
                    <MessageSquare className="w-4 h-4" /> Start Chat
                  </Link>
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Primary Charts Row */}
      <div className="grid grid-cols-1 items-stretch gap-6 xl:grid-cols-2">
        {/* Query Analytics Card */}
        <Card className="overview-chart-card overflow-hidden rounded-3xl border">
          <CardHeader className="space-y-4 pb-2 pt-6 sm:px-7">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2.5">
                  <TrendingUp
                    className="overview-chart-heading-icon h-5 w-5 shrink-0"
                    aria-hidden="true"
                  />
                  <CardTitle className="text-lg font-bold tracking-tight text-foreground">
                    Query Analytics
                  </CardTitle>
                </div>
                <p className="mt-1 text-sm text-muted-foreground">
                  {bucketLabel}{" "}
                  <span className="font-medium tabular-nums text-foreground/80">
                    ({rangeTotalRequests.toLocaleString()} total)
                  </span>
                </p>
              </div>
            </div>

            {/* Heavy Radix SaaS Range Dropdown + Custom Date Pickers */}
            <div className="flex flex-wrap items-center gap-2.5">
              <Select value={rangePreset} onValueChange={setRangePreset}>
                <SelectTrigger
                  aria-label="Query analytics date range"
                  className="overview-chart-control h-10 w-48 rounded-xl border px-3.5 text-sm font-semibold shadow-xs"
                >
                  <div className="flex items-center gap-2">
                    <CalendarDays className="h-4 w-4 text-violet-500 shrink-0" />
                    <SelectValue placeholder="Select range" />
                  </div>
                </SelectTrigger>
                <SelectContent
                  align="start"
                  sideOffset={6}
                  className="min-w-[215px] rounded-2xl border border-violet-500/25 bg-popover/95 p-1.5 shadow-xl backdrop-blur-xl"
                >
                  {RANGE_OPTIONS.filter((opt) => opt.value !== "custom").map((opt) => (
                    <SelectItem
                      key={opt.value}
                      value={opt.value}
                      className="cursor-pointer rounded-xl py-2.5 pl-3 pr-9 text-sm font-medium transition-colors focus:bg-violet-500/12 focus:text-violet-700 dark:focus:bg-violet-500/20 dark:focus:text-violet-200"
                    >
                      {opt.label}
                    </SelectItem>
                  ))}
                  <SelectSeparator className="my-1.5 bg-violet-500/15" />
                  <SelectItem
                    value="custom"
                    className="cursor-pointer rounded-xl py-2.5 pl-3 pr-9 text-sm font-semibold text-violet-600 dark:text-violet-300 transition-colors focus:bg-violet-500/15 focus:text-violet-700 dark:focus:text-violet-200"
                  >
                    <span className="inline-flex items-center gap-2">
                      <SlidersHorizontal className="h-3.5 w-3.5" />
                      Custom range...
                    </span>
                  </SelectItem>
                </SelectContent>
              </Select>

              {rangePreset === "custom" && (
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="date"
                    aria-label="Custom start date"
                    value={customStartDate}
                    max={customEndDate}
                    onChange={(e) => setCustomStartDate(e.target.value)}
                    className="overview-chart-control h-10 rounded-xl border px-3 text-sm font-medium shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                  <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    to
                  </span>
                  <input
                    type="date"
                    aria-label="Custom end date"
                    value={customEndDate}
                    min={customStartDate}
                    onChange={(e) => setCustomEndDate(e.target.value)}
                    className="overview-chart-control h-10 rounded-xl border px-3 text-sm font-medium shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                </div>
              )}
            </div>
          </CardHeader>

          <CardContent className="px-4 pb-6 pt-3 sm:px-7">
            {usageLoading ? (
              <div
                className="h-[260px] animate-pulse rounded-2xl bg-muted/40"
                aria-label="Loading query analytics"
              />
            ) : usageError ? (
              <div
                role="alert"
                className="flex h-[260px] flex-col items-center justify-center gap-3 text-center"
              >
                <p className="text-sm font-medium text-foreground">
                  Query analytics could not be loaded
                </p>
                <p className="max-w-sm text-xs text-muted-foreground">{usageError}</p>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setUsageRefreshKey((key) => key + 1)}
                  className="gap-2 rounded-xl"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Retry
                </Button>
              </div>
            ) : hasChartActivity ? (
              <ResponsiveContainer width="100%" height={260}>
                <AreaChart data={chartData} margin={{ top: 14, right: 14, bottom: 4, left: -16 }}>
                  <defs>
                    <linearGradient id="overviewQueryLineGradient" x1="0" y1="0" x2="1" y2="0">
                      <stop offset="0%" stopColor="#6366f1" />
                      <stop offset="52%" stopColor="#8b5cf6" />
                      <stop offset="100%" stopColor="#ec4899" />
                    </linearGradient>
                    <linearGradient id="overviewQueryAreaGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#8b5cf6" stopOpacity={0.38} />
                      <stop offset="55%" stopColor="#6366f1" stopOpacity={0.14} />
                      <stop offset="100%" stopColor="#ec4899" stopOpacity={0.0} />
                    </linearGradient>
                    <filter id="overviewLineGlow" x="-10%" y="-20%" width="120%" height="140%">
                      <feGaussianBlur stdDeviation="3.5" result="coloredBlur" />
                      <feMerge>
                        <feMergeNode in="coloredBlur" />
                        <feMergeNode in="SourceGraphic" />
                      </feMerge>
                    </filter>
                  </defs>
                  <CartesianGrid
                    stroke={CHART_GRID}
                    strokeDasharray="4 4"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="label"
                    tick={CHART_AXIS}
                    tickLine={false}
                    axisLine={false}
                    minTickGap={22}
                    dy={8}
                  />
                  <YAxis
                    tick={CHART_AXIS}
                    tickLine={false}
                    axisLine={false}
                    allowDecimals={false}
                  />
                  <Tooltip
                    cursor={{
                      stroke: "var(--overview-chart-accent-strong)",
                      strokeWidth: 1.5,
                      strokeDasharray: "4 4",
                    }}
                    content={({ active, payload }) => {
                      if (!active || !payload?.length) return null;
                      const pt = payload[0].payload as ChartBucketPoint;
                      return (
                        <div className="rounded-xl border border-violet-500/30 bg-popover/95 px-3.5 py-2.5 text-xs shadow-lg backdrop-blur-md">
                          <p className="font-semibold text-foreground">{pt.rangeLabel}</p>
                          <div className="mt-1.5 flex items-center justify-between gap-5">
                            <span className="text-muted-foreground">Executions</span>
                            <span className="font-bold tabular-nums text-violet-500 dark:text-violet-400">
                              {pt.requests.toLocaleString()}
                            </span>
                          </div>
                          {pt.tokens > 0 && (
                            <div className="mt-0.5 flex items-center justify-between gap-5">
                              <span className="text-muted-foreground">Tokens</span>
                              <span className="font-medium tabular-nums text-foreground">
                                {pt.tokens.toLocaleString()}
                              </span>
                            </div>
                          )}
                        </div>
                      );
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="requests"
                    stroke="url(#overviewQueryLineGradient)"
                    strokeWidth={3.25}
                    filter="url(#overviewLineGlow)"
                    animationDuration={900}
                    animationEasing="ease-out"
                    dot={{
                      r: 4.5,
                      fill: "#8b5cf6",
                      stroke: "var(--card)",
                      strokeWidth: 2.2,
                    }}
                    activeDot={{
                      r: 6.5,
                      fill: "#ec4899",
                      stroke: "#ffffff",
                      strokeWidth: 2.5,
                    }}
                    fillOpacity={1}
                    fill="url(#overviewQueryAreaGradient)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-[260px] flex-col items-center justify-center gap-2 text-center text-sm text-muted-foreground">
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-violet-500/10 text-violet-500">
                  <TrendingUp className="h-5 w-5" />
                </div>
                <p className="font-medium text-foreground">No query executions in this range</p>
                <p className="max-w-xs text-xs text-muted-foreground">
                  Try selecting a wider date preset (e.g. Last 30 Days) or run a query in AI Assistant.
                </p>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Top Data Sources Donut Card */}
        <Card className="overview-chart-card overflow-hidden rounded-3xl border">
          <CardHeader className="pb-2 pt-6 sm:px-7">
            <div className="flex items-center gap-2.5">
              <PieChartIcon
                className="overview-chart-inventory-icon h-5 w-5 shrink-0"
                aria-hidden="true"
              />
              <CardTitle className="text-lg font-bold tracking-tight text-foreground">
                Top Data Sources
              </CardTitle>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">
              Share of connected sources by engine
            </p>
          </CardHeader>

          <CardContent className="px-4 pb-6 pt-4 sm:px-7">
            {sourceTotal > 0 ? (
              <div className="flex flex-col items-center gap-6 sm:flex-row sm:gap-7">
                {/* Interactive Donut */}
                <div className="source-donut relative h-[240px] w-full max-w-[240px] shrink-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <defs>
                        {sourceData.map((source) => (
                          <linearGradient
                            key={`grad-${source.key}`}
                            id={`donut-grad-${source.key}`}
                            x1="0"
                            y1="0"
                            x2="1"
                            y2="1"
                          >
                            <stop offset="0%" stopColor={source.gradientFrom} />
                            <stop offset="100%" stopColor={source.gradientTo} />
                          </linearGradient>
                        ))}
                      </defs>
                      <Pie
                        data={sourceData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={66}
                        outerRadius={104}
                        paddingAngle={4}
                        cornerRadius={7}
                        startAngle={90}
                        endAngle={-270}
                        stroke="var(--card)"
                        strokeWidth={2.5}
                        onMouseLeave={() => setHoveredSourceIndex(null)}
                      >
                        {sourceData.map((source, index) => {
                          const isActive = activeSourceIndex === index;
                          return (
                            <Cell
                              key={source.key}
                              fill={`url(#donut-grad-${source.key})`}
                              fillOpacity={activeSourceIndex === null || isActive ? 1 : 0.3}
                              stroke={isActive ? source.gradientFrom : "var(--card)"}
                              strokeWidth={isActive ? 3 : 2.5}
                              style={{
                                cursor: "pointer",
                                filter: isActive
                                  ? `drop-shadow(0 0 14px ${source.color}aa)`
                                  : "none",
                                transition:
                                  "fill-opacity 180ms ease, filter 200ms ease, stroke-width 180ms ease",
                              }}
                              onMouseEnter={() => setHoveredSourceIndex(index)}
                              onClick={() =>
                                setSelectedSourceIndex((cur) => (cur === index ? null : index))
                              }
                            />
                          );
                        })}
                      </Pie>
                    </PieChart>
                  </ResponsiveContainer>

                  {/* Donut Center Display */}
                  <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-4 text-center">
                    {activeSource ? (
                      <>
                        <span className="max-w-[8.5rem] truncate text-xs font-semibold uppercase tracking-widest text-muted-foreground">
                          {activeSource.name}
                        </span>
                        <strong className="mt-1 text-xl font-bold tracking-tight tabular-nums text-foreground">
                          {activeSource.value.toLocaleString()}{" "}
                          {activeSource.value === 1 ? "Source" : "Sources"}
                        </strong>
                        <span
                          className="mt-0.5 text-sm font-bold tabular-nums"
                          style={{ color: activeSource.color }}
                        >
                          {Math.round((activeSource.value / sourceTotal) * 100)}% of sources
                        </span>
                      </>
                    ) : (
                      <>
                        <strong className="text-2xl font-bold tracking-tight tabular-nums text-foreground">
                          {sourceTotal.toLocaleString()}
                        </strong>
                        <span className="mt-0.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground">
                          {sourceTotal === 1 ? "Source" : "Sources"}
                        </span>
                      </>
                    )}
                  </div>
                </div>

                {/* Engine Breakdown Legend */}
                <div className="min-w-0 w-full flex-1 space-y-1.5">
                  {sourceData.map((source, index) => {
                    const percentage = Math.round((source.value / sourceTotal) * 100);
                    const isActive = activeSourceIndex === index;
                    const isSelected = selectedSourceIndex === index;
                    return (
                      <button
                        type="button"
                        key={source.key}
                        className={`source-legend-item flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                          isActive ? "is-active" : ""
                        }`}
                        aria-label={`${source.name}: ${source.value} sources, ${percentage}% of all sources`}
                        title={`${percentage}% of all connected sources`}
                        aria-pressed={isSelected}
                        onMouseEnter={() => setHoveredSourceIndex(index)}
                        onMouseLeave={() => setHoveredSourceIndex(null)}
                        onFocus={() => setHoveredSourceIndex(index)}
                        onBlur={() => setHoveredSourceIndex(null)}
                        onClick={() =>
                          setSelectedSourceIndex((current) =>
                            current === index ? null : index
                          )
                        }
                      >
                        <span className="flex min-w-0 items-center gap-3">
                          <span
                            className="flex h-7 min-w-9 shrink-0 items-center justify-center rounded-lg border px-1.5 text-xs font-bold tracking-wide shadow-2xs"
                            style={{
                              color: source.color,
                              background: `linear-gradient(135deg, ${source.gradientFrom}26, ${source.gradientTo}18)`,
                              borderColor: `${source.color}55`,
                            }}
                          >
                            {source.tag}
                          </span>
                          <span
                            className={`min-w-0 truncate text-sm font-semibold transition-colors ${
                              isActive
                                ? "text-violet-600 dark:text-violet-300"
                                : "text-foreground"
                            }`}
                          >
                            {source.name}
                            <span className="ml-1.5 font-normal tabular-nums text-muted-foreground">
                              ({source.value.toLocaleString()})
                            </span>
                          </span>
                        </span>
                        <span
                          className="shrink-0 text-sm font-bold tabular-nums transition-colors"
                          style={{
                            color: isActive ? source.color : "var(--muted-foreground)",
                          }}
                        >
                          {percentage}%
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : (
              <div className="flex h-[240px] flex-col items-center justify-center gap-2 text-center text-sm text-muted-foreground">
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-teal-500/10 text-teal-500">
                  <Database className="h-5 w-5" />
                </div>
                <p className="font-medium text-foreground">No data sources connected yet</p>
                <p className="max-w-xs text-xs text-muted-foreground">
                  Connect PostgreSQL, MySQL, MongoDB, or upload PDFs/CSVs to see your engine breakdown.
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent Activity */}
      <Card className="overview-kpi-card overflow-hidden rounded-2xl border">
        <CardHeader className="flex flex-row items-center justify-between gap-3">
          <div>
            <CardTitle className="text-base font-semibold">Recent Activity</CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">
              A live feed of your latest workspace queries
            </p>
          </div>
          {data?.recent_queries && data.recent_queries.length > 0 && (
            <Button asChild variant="ghost" size="sm" className="gap-1 text-xs text-primary">
              <Link to="/dashboard/logs">
                View logs <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          )}
        </CardHeader>
        <CardContent className="pt-0">
          {data?.recent_queries && data.recent_queries.length > 0 ? (
            <div className="divide-y divide-border/70">
              {data.recent_queries.slice(0, 6).map((query) => (
                <div
                  key={query.id}
                  className="flex items-center justify-between gap-4 rounded-xl px-2 py-3.5 transition-colors hover:bg-muted/40"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                        query.status === "success"
                          ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                          : "bg-rose-500/10 text-rose-600 dark:text-rose-400"
                      }`}
                    >
                      {query.status === "success" ? (
                        <CheckCircle2 className="h-4 w-4" />
                      ) : (
                        <XCircle className="h-4 w-4" />
                      )}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-foreground">
                        {query.question}
                      </p>
                      <p className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
                        <span className="truncate">{query.database}</span>
                        <span aria-hidden="true">·</span>
                        <span className="shrink-0 tabular-nums">
                          {query.time || "Recently"}
                        </span>
                      </p>
                    </div>
                  </div>
                  <div className="shrink-0">
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                        query.status === "success"
                          ? "border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                          : "border-rose-500/25 bg-rose-500/10 text-rose-700 dark:text-rose-300"
                      }`}
                    >
                      {query.status === "success" ? "Completed" : "Failed"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center py-10 text-center text-muted-foreground">
              <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-violet-500/10 text-violet-500">
                <MessageSquare className="h-5 w-5" />
              </div>
              <p className="font-medium text-foreground">No recent activity</p>
              <p className="mt-1 mb-4 max-w-sm text-xs text-muted-foreground">
                You haven&apos;t run any natural language queries yet. Head over to Chat to ask
                questions against your connected databases.
              </p>
              <Button asChild size="sm" className="gap-2 bg-primary hover:bg-primary/90 text-primary-foreground">
                <Link to="/dashboard/chat">
                  <MessageSquare className="w-4 h-4" /> Start First Chat
                </Link>
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Quick Action Cards */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {[
          {
            title: "Connect a database",
            description: "Query PostgreSQL, MySQL, or MongoDB with AI.",
            href: "/dashboard/databases",
            icon: Database,
            color: "#2563eb",
          },
          {
            title: "Generate insights",
            description: "Surface KPI trends, anomalies, and forecasts.",
            href: "/dashboard/ai-insights",
            icon: Sparkles,
            color: "#8b5cf6",
          },
          {
            title: "Upload and ask",
            description: "Search answers across PDFs and spreadsheets.",
            href: "/dashboard/upload-documents",
            icon: Upload,
            color: "#e11d74",
          },
        ].map((action) => (
          <Link
            key={action.title}
            to={action.href}
            className="overview-kpi-card group flex items-center gap-4 rounded-2xl border p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border"
              style={{
                color: action.color,
                backgroundColor: `${action.color}18`,
                borderColor: `${action.color}35`,
              }}
            >
              <action.icon className="h-5 w-5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold text-foreground">
                {action.title}
              </span>
              <span className="mt-0.5 block text-xs text-muted-foreground">
                {action.description}
              </span>
            </span>
            <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-1 group-hover:text-violet-500" />
          </Link>
        ))}
      </section>
    </PageShell>
  );
}
