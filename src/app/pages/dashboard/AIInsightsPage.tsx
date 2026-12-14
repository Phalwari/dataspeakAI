import React, { useState, useEffect, useCallback } from "react";
import { Link, useNavigate, useOutletContext } from "react-router";
import { API_BASE_URL } from "../../config/api";
import { toast } from "sonner";
import {
  Sparkles,
  RefreshCw,
  AlertTriangle,
  CheckCircle2,
  TrendingUp,
  Target,
  Database,
  ArrowRight,
  Check,
  EyeOff,
  Eye,
  Loader2,
  Clock,
  ShieldAlert,
  Flame,
  FileText,
  ChevronDown,
  ChevronUp,
  ThumbsUp,
  ThumbsDown,
  MessageSquare,
  BarChart3,
  ExternalLink,
  Bell,
  BookmarkCheck,
  BookOpenCheck,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Badge } from "../../components/ui/badge";
import { StatCard } from "../../components/cosmic";
import { KPI_ART } from "../../utils/sourceLogos";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import { Skeleton } from "../../components/ui/skeleton";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "../../components/ui/dialog";
import { getStoredUser } from "../../utils/permissions";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import {
  InsightMiniChart,
  type InsightChartPayload,
} from "./ai-insights/InsightMiniChart";
import {
  ActionExecuteModal,
  type ExecutableRecommendation,
  type RecommendationExecuteOverrides,
} from "./ai-insights/ActionExecuteModal";

interface InsightSourceChip {
  type: string;
  id?: number | null;
  name: string;
}

interface InsightEvidencePayload {
  metrics?: Array<Record<string, any>>;
  sql?: string | null;
  time_window?: string | null;
  chat_samples?: string[];
}

interface GeneratedInsight {
  id: number;
  tenant_id: number;
  database_id?: number | null;
  database_name?: string | null;
  title: string;
  category: "Revenue" | "Performance" | "Customer Success" | "Operational" | string;
  severity: "critical" | "warning" | "alert" | "opportunity" | string;
  summary: string;
  impact_score: number;
  confidence_score: number;
  status: "active" | "dismissed" | "actioned" | "archived" | string;
  created_at: string;
  chart_json?: InsightChartPayload | null;
  sources_json?: InsightSourceChip[];
  evidence_json?: InsightEvidencePayload | null;
  generation_mode?: string | null;
  llm_provider?: string | null;
  helpful_vote?: number | null;
  recommendations: ExecutableRecommendation[];
}

interface SummaryStats {
  total_insights: number;
  critical_count: number;
  opportunities_count: number;
  pending_actions_count: number;
}

type StatusTab = "active" | "dismissed" | "archived";

const EXECUTABLE_ACTION_LABELS: Record<
  string,
  { label: string; icon: React.ReactNode }
> = {
  create_alert: {
    label: "Create Alert",
    icon: <Bell className="w-3 h-3" aria-hidden="true" />,
  },
  save_analysis: {
    label: "Save Analysis",
    icon: <BookmarkCheck className="w-3 h-3" aria-hidden="true" />,
  },
  resolve_knowledge_gap: {
    label: "Publish FAQ Answer",
    icon: <BookOpenCheck className="w-3 h-3" aria-hidden="true" />,
  },
};

export function AIInsightsPage() {
  const navigate = useNavigate();
  const outletCtx = useOutletContext<DashboardOutletContext | undefined>();
  const currentUser = outletCtx?.currentUser ?? getStoredUser();

  const [insights, setInsights] = useState<GeneratedInsight[]>([]);
  const [summary, setSummary] = useState<SummaryStats>({
    total_insights: 0,
    critical_count: 0,
    opportunities_count: 0,
    pending_actions_count: 0,
  });
  const [databasesList, setDatabasesList] = useState<any[]>([]);
  const [selectedDb, setSelectedDb] = useState<string>("all");
  const [selectedCategory, setSelectedCategory] = useState<string>("All");
  const [selectedSeverity, setSelectedSeverity] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<StatusTab>("active");
  const [hasConnectedSources, setHasConnectedSources] = useState<boolean>(true);
  const [loading, setLoading] = useState<boolean>(true);
  const [hasLoadedOnce, setHasLoadedOnce] = useState<boolean>(false);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [refreshConfirmOpen, setRefreshConfirmOpen] = useState<boolean>(false);
  const [streamProgress, setStreamProgress] = useState<{
    stage: string;
    message: string;
  } | null>(null);
  const [mutatingRecId, setMutatingRecId] = useState<number | null>(null);
  const [votingInsightId, setVotingInsightId] = useState<number | null>(null);
  const [expandedEvidence, setExpandedEvidence] = useState<Record<number, boolean>>({});
  const [executeModalRec, setExecuteModalRec] =
    useState<ExecutableRecommendation | null>(null);
  const [executingRec, setExecutingRec] = useState<boolean>(false);

  const token = localStorage.getItem("token") || "";

  const fetchDatabases = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/databases`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setDatabasesList(Array.isArray(data) ? data : []);
      }
    } catch {
      // Non-blocking fallback
    }
  }, [token]);

  const fetchInsights = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (selectedDb && selectedDb !== "all") {
        params.append("database_id", selectedDb);
      }
      params.append("include_global", "false");
      if (selectedCategory && selectedCategory !== "All") {
        params.append("category", selectedCategory);
      }
      if (selectedSeverity && selectedSeverity !== "all") {
        params.append("severity", selectedSeverity);
      }
      params.append("status", statusFilter);

      const res = await fetch(`${API_BASE_URL}/api/insights?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });

      if (res.ok) {
        const data = await res.json();
        setInsights(Array.isArray(data.insights) ? data.insights : []);
        if (data.summary) {
          setSummary(data.summary);
        }
        setHasConnectedSources(data.has_connected_sources ?? true);
      } else {
        toast.error("Failed to load live AI insights.", { position: "top-right" });
      }
    } catch {
      toast.error("Network error fetching AI insights.", { position: "top-right" });
    } finally {
      setLoading(false);
      setHasLoadedOnce(true);
    }
  }, [token, selectedDb, selectedCategory, selectedSeverity, statusFilter]);

  const runPostRefreshFallback = useCallback(
    async (params: URLSearchParams) => {
      const res = await fetch(
        `${API_BASE_URL}/api/insights/refresh?${params.toString()}`,
        {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        }
      );
      if (res.ok) {
        const data = await res.json();
        toast.success(
          data.refreshed_count > 0
            ? `Synthesized ${data.refreshed_count} fresh business insights.`
            : "Telemetry scanned. System is in healthy equilibrium.",
          { position: "top-right" }
        );
        await fetchInsights();
      } else {
        toast.error("Failed to refresh AI insights.", { position: "top-right" });
      }
    },
    [token, fetchInsights]
  );

  const runRefresh = useCallback(async () => {
    setRefreshing(true);
    setStreamProgress({
      stage: "connecting",
      message: "Connecting to Decision Hub synthesis stream...",
    });

    const params = new URLSearchParams();
    if (selectedDb && selectedDb !== "all") {
      params.append("database_id", selectedDb);
    }

    try {
      const res = await fetch(
        `${API_BASE_URL}/api/insights/refresh/stream?${params.toString()}`,
        {
          method: "GET",
          headers: { Authorization: `Bearer ${token}` },
        }
      );

      if (!res.ok || !res.body) {
        await runPostRefreshFallback(params);
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let completed = false;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, "\n");

        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() ?? "";

        for (const chunk of chunks) {
          const dataLine = chunk
            .split("\n")
            .find((line) => line.startsWith("data:"));
          if (!dataLine) continue;
          try {
            const evt = JSON.parse(dataLine.slice(5).trim());
            if (evt.stage === "error") {
              toast.error(evt.message || "Insights refresh failed.", {
                position: "top-right",
              });
              completed = true;
            } else if (evt.stage === "complete") {
              completed = true;
              setStreamProgress({
                stage: "complete",
                message: evt.message || "Synthesis complete.",
              });
              toast.success(
                evt.refreshed_count > 0
                  ? `Synthesized ${evt.refreshed_count} fresh business insights.`
                  : "Telemetry scanned. System is in healthy equilibrium.",
                { position: "top-right" }
              );
              await fetchInsights();
            } else if (evt.stage || evt.message) {
              setStreamProgress({
                stage: evt.stage || "working",
                message: evt.message || "Analyzing sources...",
              });
            }
          } catch {
            // Ignore malformed SSE keepalive frames
          }
        }
      }

      if (!completed) {
        await fetchInsights();
      }
    } catch {
      try {
        await runPostRefreshFallback(params);
      } catch {
        toast.error("Error connecting to insights synthesis service.", {
          position: "top-right",
        });
      }
    } finally {
      setRefreshing(false);
      setStreamProgress(null);
    }
  }, [selectedDb, token, fetchInsights, runPostRefreshFallback]);

  const handleRefreshClick = () => {
    if (summary.total_insights > 0) {
      setRefreshConfirmOpen(true);
    } else {
      void runRefresh();
    }
  };

  const handleToggleInsightStatus = async (
    insightId: number,
    currentStatus: string
  ) => {
    const newStatus = currentStatus === "dismissed" ? "active" : "dismissed";
    try {
      const res = await fetch(`${API_BASE_URL}/api/insights/${insightId}/status`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ status: newStatus }),
      });

      if (res.ok) {
        toast.success(
          newStatus === "dismissed"
            ? "Insight dismissed."
            : "Insight restored to active view.",
          { position: "top-right" }
        );
        setInsights((prev) =>
          prev.map((i) => (i.id === insightId ? { ...i, status: newStatus } : i))
        );
        void fetchInsights();
      } else {
        toast.error("Could not update insight status.", { position: "top-right" });
      }
    } catch {
      toast.error("Network error updating insight status.", {
        position: "top-right",
      });
    }
  };

  const handleToggleRecommendation = async (
    recId: number,
    currentStatus: string
  ) => {
    const newStatus = currentStatus === "completed" ? "pending" : "completed";
    setMutatingRecId(recId);
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/insights/recommendations/${recId}/status`,
        {
          method: "PUT",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ status: newStatus }),
        }
      );

      if (res.ok) {
        toast.success(
          newStatus === "completed"
            ? "Action step completed!"
            : "Action step marked pending.",
          { position: "top-right" }
        );
        setInsights((prev) =>
          prev.map((insight) => ({
            ...insight,
            recommendations: insight.recommendations.map((rec) =>
              rec.id === recId ? { ...rec, status: newStatus } : rec
            ),
          }))
        );
        setSummary((prev) => ({
          ...prev,
          pending_actions_count: Math.max(
            0,
            prev.pending_actions_count + (newStatus === "completed" ? -1 : 1)
          ),
        }));
      } else {
        toast.error("Could not update recommendation status.", {
          position: "top-right",
        });
      }
    } catch {
      toast.error("Error updating recommendation.", { position: "top-right" });
    } finally {
      setMutatingRecId(null);
    }
  };

  const handleExecuteRecommendation = async (
    overrides: RecommendationExecuteOverrides
  ) => {
    if (!executeModalRec) return;
    setExecutingRec(true);
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/insights/recommendations/${executeModalRec.id}/execute`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify(overrides),
        }
      );

      if (res.ok) {
        const data = await res.json();
        toast.success(data.message || "Action executed successfully.", {
          position: "top-right",
        });
        setInsights((prev) =>
          prev.map((insight) => ({
            ...insight,
            recommendations: insight.recommendations.map((rec) =>
              rec.id === executeModalRec.id
                ? {
                    ...rec,
                    status: "completed",
                    executed_resource_type: data.executed_resource_type,
                    executed_resource_id: data.executed_resource_id,
                    executed_resource_url: data.executed_resource_url,
                    executed_at: data.executed_at || new Date().toISOString(),
                  }
                : rec
            ),
          }))
        );
        if (!data.already_executed) {
          setSummary((prev) => ({
            ...prev,
            pending_actions_count: Math.max(0, prev.pending_actions_count - 1),
          }));
        }
        setExecuteModalRec(null);
      } else {
        const errData = await res.json().catch(() => ({}));
        toast.error(errData.detail || "Failed to execute recommendation.", {
          position: "top-right",
        });
      }
    } catch {
      toast.error("Network error executing recommendation.", {
        position: "top-right",
      });
    } finally {
      setExecutingRec(false);
    }
  };

  const handleFeedbackVote = async (insightId: number, vote: 1 | -1) => {
    const targetInsight = insights.find((i) => i.id === insightId);
    const nextVote = targetInsight?.helpful_vote === vote ? 0 : vote;
    setVotingInsightId(insightId);
    try {
      const res = await fetch(`${API_BASE_URL}/api/insights/${insightId}/feedback`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ helpful_vote: nextVote }),
      });

      if (res.ok) {
        setInsights((prev) =>
          prev.map((i) =>
            i.id === insightId ? { ...i, helpful_vote: nextVote } : i
          )
        );
        toast.success(
          nextVote === 0 ? "Feedback cleared." : "Feedback recorded.",
          { position: "top-right" }
        );
      } else {
        toast.error("Could not save feedback.", { position: "top-right" });
      }
    } catch {
      toast.error("Network error saving feedback.", { position: "top-right" });
    } finally {
      setVotingInsightId(null);
    }
  };

  useEffect(() => {
    void fetchDatabases();
  }, [fetchDatabases]);

  useEffect(() => {
    void fetchInsights();
  }, [fetchInsights]);

  const getSeverityBadge = (severity: string) => {
    switch (severity.toLowerCase()) {
      case "critical":
        return (
          <Badge className="bg-red-100 text-red-800 border-red-300 dark:bg-red-950/50 dark:text-red-300 dark:border-red-800 font-semibold gap-1 px-2.5 py-0.5">
            <Flame className="w-3.5 h-3.5 text-red-600 dark:text-red-400" />
            CRITICAL
          </Badge>
        );
      case "warning":
        return (
          <Badge className="bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800 font-semibold gap-1 px-2.5 py-0.5">
            <AlertTriangle className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
            WARNING
          </Badge>
        );
      case "alert":
        return (
          <Badge className="bg-orange-100 text-orange-800 border-orange-300 dark:bg-orange-950/50 dark:text-orange-300 dark:border-orange-800 font-semibold gap-1 px-2.5 py-0.5">
            <ShieldAlert className="w-3.5 h-3.5 text-orange-600 dark:text-orange-400" />
            ALERT
          </Badge>
        );
      case "opportunity":
      default:
        return (
          <Badge className="bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800 font-semibold gap-1 px-2.5 py-0.5">
            <TrendingUp className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
            OPPORTUNITY
          </Badge>
        );
    }
  };

  const getPriorityBadge = (priority: string) => {
    switch (priority.toLowerCase()) {
      case "high":
        return (
          <Badge className="bg-red-50 text-red-700 border-red-200 dark:bg-red-950/40 dark:text-red-300 dark:border-red-800 text-[10px] font-bold">
            HIGH PRIORITY
          </Badge>
        );
      case "low":
        return (
          <Badge className="bg-muted text-muted-foreground border-border text-[10px]">
            LOW
          </Badge>
        );
      case "medium":
      default:
        return (
          <Badge className="bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800 text-[10px]">
            MEDIUM
          </Badge>
        );
    }
  };

  const getCardBorder = (severity: string, isInactive: boolean) => {
    if (isInactive) return "border-border opacity-70 bg-muted/30";
    switch (severity.toLowerCase()) {
      case "critical":
        return "border-red-200 dark:border-red-900/60 hover:border-red-400 bg-card shadow-sm border-l-4 border-l-red-500";
      case "warning":
        return "border-amber-200 dark:border-amber-900/60 hover:border-amber-400 bg-card shadow-sm border-l-4 border-l-amber-500";
      case "alert":
        return "border-orange-200 dark:border-orange-900/60 hover:border-orange-400 bg-card shadow-sm border-l-4 border-l-orange-500";
      case "opportunity":
      default:
        return "border-emerald-200 dark:border-emerald-900/60 hover:border-emerald-400 bg-card shadow-sm border-l-4 border-l-emerald-500";
    }
  };

  const categories = [
    "All",
    "Revenue",
    "Performance",
    "Customer Success",
    "Operational",
  ];

  const selectedDbObj = databasesList.find(
    (d) => String(d.id) === selectedDb
  );
  const selectedDbLabel = selectedDbObj?.name || (selectedDb !== "all" ? `Database #${selectedDb}` : null);
  const showInitialSkeletons = loading && !hasLoadedOnce;

  return (
    <div className="premium-page premium-ai-insights-page space-y-6 max-w-7xl mx-auto pb-12 min-w-0">
      {/* Top Header & Global Actions */}
      <div className="premium-page-header flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2.5">
            <div className="p-2 bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400 rounded-xl shrink-0">
              <Sparkles className="w-6 h-6" />
            </div>
            <div className="min-w-0">
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground">
                AI Insights Decision Hub
              </h1>
              <p className="text-sm text-muted-foreground mt-0.5">
                Cross-source business intelligence, visual evidence, and one-click operational playbooks
              </p>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Select value={selectedDb} onValueChange={setSelectedDb}>
            <SelectTrigger
              aria-label="Filter by database"
              className="w-full sm:w-56 h-9 font-medium text-xs bg-card"
            >
              <SelectValue placeholder="Scope: All Databases" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Databases (Global)</SelectItem>
              {databasesList.map((db) => (
                <SelectItem key={db.id} value={db.id.toString()}>
                  {db.name} ({db.db_type})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Button
            onClick={handleRefreshClick}
            disabled={refreshing || loading}
            size="sm"
            className="gap-2 bg-primary hover:bg-primary/90 text-primary-foreground shadow-xs"
          >
            {refreshing ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                Analyzing Sources...
              </>
            ) : (
              <>
                <RefreshCw className="w-4 h-4" />
                Refresh AI Insights
              </>
            )}
          </Button>
        </div>
      </div>

      {/* Live SSE Stage Progress Banner */}
      {streamProgress && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center gap-3 rounded-xl border border-indigo-200 bg-indigo-50/70 px-4 py-3 text-xs font-medium text-indigo-900 dark:border-indigo-900/60 dark:bg-indigo-950/30 dark:text-indigo-200"
        >
          <Loader2 className="w-4 h-4 animate-spin shrink-0 text-indigo-600 dark:text-indigo-400" />
          <div className="min-w-0">
            <span className="uppercase tracking-wider font-bold mr-2">
              {streamProgress.stage}
            </span>
            <span>{streamProgress.message}</span>
          </div>
        </div>
      )}

      {/* Executive KPI Summary Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <StatCard
          logos={[KPI_ART.insight]}
          label="Active Insights"
          value={
            showInitialSkeletons ? (
              <Skeleton className="h-7 w-14" data-testid="kpi-skeleton" />
            ) : (
              summary.total_insights
            )
          }
          note="Findings on your data"
        />
        <StatCard
          logos={[KPI_ART.warning]}
          label="Critical / Warnings"
          value={
            showInitialSkeletons ? (
              <Skeleton className="h-7 w-14" data-testid="kpi-skeleton" />
            ) : (
              summary.critical_count
            )
          }
          note="Need a look first"
        />
        <StatCard
          logos={[KPI_ART.growth]}
          label="Growth Opportunities"
          value={
            showInitialSkeletons ? (
              <Skeleton className="h-7 w-14" data-testid="kpi-skeleton" />
            ) : (
              summary.opportunities_count
            )
          }
          note="Upside worth acting on"
        />
        <StatCard
          logos={[KPI_ART.target]}
          label="Pending Action Items"
          value={
            showInitialSkeletons ? (
              <Skeleton className="h-7 w-14" data-testid="kpi-skeleton" />
            ) : (
              summary.pending_actions_count
            )
          }
          note="Recommended next steps"
        />
      </div>

      {/* Category Tabs, Status Segmented Toggle & Severity Filter */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 border-b border-border pb-3">
        <div className="flex items-center gap-1.5 flex-wrap" role="group" aria-label="Filter by category">
          {categories.map((cat) => {
            const active = selectedCategory === cat;
            return (
              <button
                key={cat}
                type="button"
                aria-pressed={active}
                onClick={() => setSelectedCategory(cat)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                  active
                    ? "bg-foreground text-background shadow-xs"
                    : "bg-muted text-muted-foreground hover:bg-muted/80"
                }`}
              >
                {cat}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {loading && hasLoadedOnce && (
            <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground mr-1">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Updating...
            </span>
          )}

          {/* Status Segmented Toggle */}
          <div
            role="group"
            aria-label="Filter by insight status"
            className="inline-flex rounded-lg border border-border bg-muted/40 p-0.5"
          >
            {(
              [
                { value: "active", label: "Active" },
                { value: "dismissed", label: "Dismissed" },
                { value: "archived", label: "History" },
              ] as const
            ).map((tab) => {
              const isCurrent = statusFilter === tab.value;
              return (
                <button
                  key={tab.value}
                  type="button"
                  aria-pressed={isCurrent}
                  onClick={() => setStatusFilter(tab.value)}
                  className={`px-2.5 py-1 rounded-md text-xs font-semibold transition-colors cursor-pointer ${
                    isCurrent
                      ? "bg-card text-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>

          <Select value={selectedSeverity} onValueChange={setSelectedSeverity}>
            <SelectTrigger
              aria-label="Filter by severity"
              className="w-36 h-8 text-xs font-medium bg-card"
            >
              <SelectValue placeholder="All Severities" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Severities</SelectItem>
              <SelectItem value="critical">Critical</SelectItem>
              <SelectItem value="warning">Warning</SelectItem>
              <SelectItem value="alert">Alert</SelectItem>
              <SelectItem value="opportunity">Opportunity</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {/* Main Content Area */}
      {loading && !hasLoadedOnce ? (
        <div className="space-y-4">
          {[1, 2, 3].map((i) => (
            <Card key={i} className="p-6 space-y-4">
              <div className="flex justify-between items-center">
                <Skeleton className="h-6 w-1/3" />
                <Skeleton className="h-6 w-24" />
              </div>
              <Skeleton className="h-16 w-full" />
              <div className="grid md:grid-cols-2 gap-3 pt-2">
                <Skeleton className="h-12 w-full" />
                <Skeleton className="h-12 w-full" />
              </div>
            </Card>
          ))}
        </div>
      ) : !hasConnectedSources ? (
        <Card className="border-dashed border-2 bg-card p-8 sm:p-12 text-center">
          <div className="mx-auto w-14 h-14 rounded-2xl bg-indigo-50 border border-indigo-100 dark:bg-indigo-950/60 dark:border-indigo-900 flex items-center justify-center mb-4">
            <Sparkles className="w-7 h-7 text-indigo-600 dark:text-indigo-400" />
          </div>
          <h3 className="text-xl font-bold text-foreground">
            No Data Sources Connected Yet
          </h3>
          <p className="text-sm text-muted-foreground max-w-md mx-auto mt-1.5 mb-6">
            DataSpeakAI&apos;s Decision Hub monitors SQL databases, document
            knowledge bases, and chat gaps across your connected sources.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3">
            <Button onClick={() => navigate("/dashboard/databases")} className="gap-2">
              <Database className="w-4 h-4" />
              Connect SQL Database
            </Button>
            <Button
              onClick={() => navigate("/dashboard/knowledge-base")}
              variant="outline"
              className="gap-2"
            >
              <FileText className="w-4 h-4" />
              Upload Documents
            </Button>
          </div>
        </Card>
      ) : insights.length === 0 ? (
        <Card className="border-dashed border-2 bg-muted/20 p-8 sm:p-12 text-center">
          <div className="mx-auto w-12 h-12 rounded-full bg-emerald-100 dark:bg-emerald-950/50 flex items-center justify-center mb-3">
            <CheckCircle2 className="w-6 h-6 text-emerald-600 dark:text-emerald-400" />
          </div>
          <h3 className="text-lg font-bold text-foreground">
            {selectedDbLabel && statusFilter === "active"
              ? `No insights generated for ${selectedDbLabel} yet`
              : statusFilter === "dismissed"
              ? "No Dismissed Insights"
              : statusFilter === "archived"
              ? "No Archived Insights Yet"
              : "Zero Unresolved Anomalies"}
          </h3>
          <p className="text-sm text-muted-foreground max-w-md mx-auto mt-1 mb-5">
            {selectedDbLabel && statusFilter === "active"
              ? `Generate fresh Decision Hub insights specifically scoped to ${selectedDbLabel}.`
              : "Adjust your filters or run a fresh cross-source scan."}
          </p>
          <div className="flex flex-wrap justify-center gap-3">
            {(selectedCategory !== "All" ||
              selectedSeverity !== "all" ||
              statusFilter !== "active") && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSelectedCategory("All");
                  setSelectedSeverity("all");
                  setStatusFilter("active");
                }}
              >
                Reset Filters
              </Button>
            )}
            <Button
              size="sm"
              onClick={() => void runRefresh()}
              disabled={refreshing}
              className="gap-2"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              {selectedDbLabel ? `Generate for ${selectedDbLabel}` : "Re-Scan Telemetry"}
            </Button>
          </div>
        </Card>
      ) : (
        <div className="space-y-4">
          {insights.map((insight) => {
            const isInactive =
              insight.status === "dismissed" || insight.status === "archived";
            const isDismissed = insight.status === "dismissed";
            const isEvidenceOpen = Boolean(expandedEvidence[insight.id]);
            const evidence = insight.evidence_json;
            const hasEvidence =
              Boolean(evidence) &&
              (Boolean(evidence?.sql) ||
                Boolean(evidence?.time_window) ||
                (evidence?.metrics?.length ?? 0) > 0 ||
                (evidence?.chat_samples?.length ?? 0) > 0);
            const sources = Array.isArray(insight.sources_json)
              ? insight.sources_json
              : [];
            const engineLabel =
              insight.generation_mode === "llm" && insight.llm_provider
                ? `AI · ${insight.llm_provider}`
                : "Deterministic";

            const chatParams = new URLSearchParams();
            if (insight.database_id) {
              chatParams.set("database_id", String(insight.database_id));
              chatParams.set("source", "database");
            }
            chatParams.set(
              "prompt",
              `Explain "${insight.title}" and what caused it`
            );
            const chatHref = `/dashboard/chat?${chatParams.toString()}`;

            return (
              <Card
                key={insight.id}
                className={`transition-all duration-200 min-w-0 ${getCardBorder(
                  insight.severity,
                  isInactive
                )}`}
              >
                <CardHeader className="pb-3 pt-5 px-4 sm:px-6">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1.5 flex-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        {getSeverityBadge(insight.severity)}
                        <Badge
                          variant="outline"
                          className="text-xs bg-muted/40 border-border font-medium"
                        >
                          {insight.category}
                        </Badge>
                        {insight.database_name &&
                          !sources.some(
                            (s) =>
                              s.type === "database" &&
                              s.name.toLowerCase() === insight.database_name?.toLowerCase()
                          ) && (
                            <span className="text-xs text-muted-foreground flex items-center gap-1 font-mono">
                              <Database className="w-3 h-3" />
                              {insight.database_name}
                            </span>
                          )}
                        {sources.map((src, idx) => (
                          <Badge
                            key={`${src.type}-${src.id ?? idx}`}
                            variant="outline"
                            className="text-[11px] bg-background border-border text-muted-foreground gap-1"
                          >
                            {src.type === "database" ? (
                              <Database className="w-3 h-3" />
                            ) : src.type === "chat" ? (
                              <MessageSquare className="w-3 h-3" />
                            ) : (
                              <FileText className="w-3 h-3" />
                            )}
                            {src.name}
                          </Badge>
                        ))}
                        {isDismissed && (
                          <Badge className="bg-muted text-muted-foreground text-[10px]">
                            DISMISSED
                          </Badge>
                        )}
                        {insight.status === "archived" && (
                          <Badge className="bg-muted text-muted-foreground text-[10px]">
                            ARCHIVED
                          </Badge>
                        )}
                      </div>
                      <CardTitle className="text-base sm:text-lg font-bold text-foreground pt-1">
                        {insight.title}
                      </CardTitle>
                    </div>

                    <div className="flex items-center gap-2 flex-shrink-0">
                      <div className="text-right hidden sm:block">
                        <div className="text-xs font-bold text-foreground">
                          Impact: {insight.impact_score.toFixed(1)}/10
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {Math.round(insight.confidence_score * 100)}% Confidence
                        </div>
                      </div>

                      {insight.status !== "archived" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() =>
                            void handleToggleInsightStatus(
                              insight.id,
                              insight.status
                            )
                          }
                          aria-label={
                            isDismissed ? "Restore insight" : "Dismiss insight"
                          }
                          className="h-8 w-8 p-0 text-muted-foreground hover:text-foreground"
                          title={
                            isDismissed ? "Restore insight" : "Dismiss insight"
                          }
                        >
                          {isDismissed ? (
                            <Eye className="w-4 h-4" />
                          ) : (
                            <EyeOff className="w-4 h-4" />
                          )}
                        </Button>
                      )}
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="px-4 sm:px-6 pb-6 pt-0 space-y-4 min-w-0">
                  <p className="text-sm text-foreground/90 leading-relaxed bg-muted/40 p-3.5 rounded-lg border border-border">
                    {insight.summary}
                  </p>

                  {insight.chart_json && (
                    <InsightMiniChart chart={insight.chart_json} />
                  )}

                  {/* Collapsible Evidence & Provenance Drawer */}
                  {hasEvidence && (
                    <div className="rounded-lg border border-border bg-muted/20">
                      <button
                        type="button"
                        aria-expanded={isEvidenceOpen}
                        onClick={() =>
                          setExpandedEvidence((prev) => ({
                            ...prev,
                            [insight.id]: !prev[insight.id],
                          }))
                        }
                        className="w-full flex items-center justify-between px-3.5 py-2.5 text-xs font-semibold text-foreground hover:bg-muted/40 rounded-lg transition-colors cursor-pointer"
                      >
                        <span>Evidence &amp; Provenance</span>
                        {isEvidenceOpen ? (
                          <ChevronUp className="w-4 h-4 text-muted-foreground" />
                        ) : (
                          <ChevronDown className="w-4 h-4 text-muted-foreground" />
                        )}
                      </button>

                      {isEvidenceOpen && evidence && (
                        <div className="px-3.5 pb-3.5 pt-1 space-y-3 border-t border-border text-xs">
                          {evidence.time_window && (
                            <div className="text-muted-foreground">
                              <span className="font-semibold text-foreground">
                                Time Window:{" "}
                              </span>
                              {evidence.time_window}
                            </div>
                          )}

                          {evidence.metrics && evidence.metrics.length > 0 && (
                            <div className="overflow-x-auto">
                              <table className="w-full text-left border-collapse text-xs">
                                <thead>
                                  <tr className="border-b border-border text-muted-foreground">
                                    {Object.keys(evidence.metrics[0]).map((col) => (
                                      <th
                                        key={col}
                                        className="py-1.5 pr-3 font-semibold capitalize"
                                      >
                                        {col.replace(/_/g, " ")}
                                      </th>
                                    ))}
                                  </tr>
                                </thead>
                                <tbody>
                                  {evidence.metrics.map((row, rIdx) => (
                                    <tr
                                      key={rIdx}
                                      className="border-b border-border/50 last:border-0"
                                    >
                                      {Object.keys(evidence.metrics![0]).map(
                                        (col) => (
                                          <td
                                            key={col}
                                            className="py-1.5 pr-3 font-mono text-foreground"
                                          >
                                            {String(row[col] ?? "—")}
                                          </td>
                                        )
                                      )}
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}

                          {evidence.sql && (
                            <div>
                              <div className="font-semibold text-muted-foreground mb-1">
                                SQL / Recipe
                              </div>
                              <pre className="overflow-x-auto rounded-md border border-border bg-background p-2.5 text-[11px] font-mono text-foreground">
                                {evidence.sql}
                              </pre>
                            </div>
                          )}

                          {evidence.chat_samples &&
                            evidence.chat_samples.length > 0 && (
                              <div>
                                <div className="font-semibold text-muted-foreground mb-1">
                                  Sample Questions
                                </div>
                                <ul className="list-disc pl-4 space-y-1 text-muted-foreground">
                                  {evidence.chat_samples.map((sample, sIdx) => (
                                    <li key={sIdx}>{sample}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Tactical Action Playbook */}
                  {insight.recommendations &&
                    insight.recommendations.length > 0 && (
                      <div className="space-y-2 pt-1">
                        <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                          <Target className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
                          Tactical Action Playbook (
                          {insight.recommendations.length})
                        </div>

                        <div className="grid gap-2">
                          {insight.recommendations.map((rec) => {
                            const isCompleted = rec.status === "completed";
                            const actionKind =
                              rec.action_payload_json?.action_kind || "";
                            const execMeta = EXECUTABLE_ACTION_LABELS[actionKind];

                            return (
                              <div
                                key={rec.id}
                                className={`flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-lg border transition-all ${
                                  isCompleted
                                    ? "bg-muted/40 border-border opacity-80"
                                    : "bg-card border-border hover:border-border/80 shadow-2xs"
                                }`}
                              >
                                <div className="flex items-start gap-3 flex-1 min-w-0">
                                  <button
                                    type="button"
                                    aria-label={
                                      isCompleted
                                        ? `Mark "${rec.action_step}" as pending`
                                        : `Mark "${rec.action_step}" as completed`
                                    }
                                    disabled={mutatingRecId === rec.id}
                                    onClick={() =>
                                      void handleToggleRecommendation(
                                        rec.id,
                                        rec.status
                                      )
                                    }
                                    className={`mt-0.5 w-5 h-5 rounded-md border flex items-center justify-center transition-colors flex-shrink-0 cursor-pointer ${
                                      isCompleted
                                        ? "bg-emerald-600 border-emerald-600 text-white"
                                        : "border-border hover:border-foreground/40 bg-background"
                                    }`}
                                  >
                                    {isCompleted && (
                                      <Check className="w-3.5 h-3.5" />
                                    )}
                                  </button>

                                  <div className="space-y-1 min-w-0">
                                    <div className="flex flex-wrap items-center gap-2">
                                      {getPriorityBadge(rec.priority)}
                                      <span
                                        className={`text-xs font-semibold ${
                                          isCompleted
                                            ? "line-through text-muted-foreground"
                                            : "text-foreground"
                                        }`}
                                      >
                                        {rec.action_step}
                                      </span>
                                    </div>
                                  </div>
                                </div>

                                <div className="flex items-center gap-2 self-start sm:self-auto shrink-0">
                                  {rec.executed_resource_url ? (
                                    <div className="inline-flex items-center gap-2">
                                      <Badge className="bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800 text-[11px] font-semibold">
                                        Executed
                                      </Badge>
                                      <Link
                                        to={rec.executed_resource_url}
                                        className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700 dark:text-indigo-400 dark:hover:text-indigo-300 underline-offset-2 hover:underline"
                                      >
                                        View
                                        <ArrowRight className="w-3 h-3" />
                                      </Link>
                                    </div>
                                  ) : execMeta ? (
                                    <Button
                                      variant="outline"
                                      size="sm"
                                      onClick={() => setExecuteModalRec(rec)}
                                      className="h-7 text-xs font-semibold text-indigo-600 hover:text-indigo-700 hover:bg-indigo-50 dark:text-indigo-400 dark:hover:bg-indigo-950/40 border-indigo-200 dark:border-indigo-800 gap-1"
                                    >
                                      {execMeta.icon}
                                      {execMeta.label}
                                    </Button>
                                  ) : (
                                    rec.action_url &&
                                    !isCompleted && (
                                      <Button
                                        variant="outline"
                                        size="sm"
                                        onClick={() => navigate(rec.action_url!)}
                                        className="h-7 text-xs font-semibold text-indigo-600 hover:text-indigo-700 hover:bg-indigo-50 dark:text-indigo-400 dark:hover:bg-indigo-950/40 border-indigo-200 dark:border-indigo-800 gap-1"
                                      >
                                        Take Action
                                        <ArrowRight className="w-3 h-3" />
                                      </Button>
                                    )
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                  {/* Footer: Deep-Dive Links, Timestamp, Engine Badge & Feedback */}
                  <div className="flex flex-wrap items-center justify-between gap-3 pt-2 text-[11px] text-muted-foreground border-t border-border">
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        {new Date(insight.created_at).toLocaleString()}
                      </span>
                      <Badge
                        variant="outline"
                        className="text-[10px] font-mono bg-muted/40 border-border text-muted-foreground"
                      >
                        {engineLabel}
                      </Badge>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={chatHref}
                        className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-xs font-medium text-foreground hover:bg-muted transition-colors"
                      >
                        <MessageSquare className="w-3 h-3" />
                        Ask AI Chat
                        <ArrowRight className="w-3 h-3" />
                      </Link>

                      {insight.database_id && (
                        <Link
                          to={`/dashboard/insights?connection_id=${insight.database_id}`}
                          className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-xs font-medium text-foreground hover:bg-muted transition-colors"
                        >
                          <BarChart3 className="w-3 h-3" />
                          Open DB Insights
                          <ExternalLink className="w-3 h-3" />
                        </Link>
                      )}

                      <div className="inline-flex items-center gap-1 ml-1">
                        <button
                          type="button"
                          aria-label="Mark insight helpful"
                          aria-pressed={insight.helpful_vote === 1}
                          disabled={votingInsightId === insight.id}
                          onClick={() => void handleFeedbackVote(insight.id, 1)}
                          className={`p-1.5 rounded-md border transition-colors cursor-pointer ${
                            insight.helpful_vote === 1
                              ? "bg-emerald-100 border-emerald-300 text-emerald-700 dark:bg-emerald-950/50 dark:border-emerald-800 dark:text-emerald-300"
                              : "bg-background border-border text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          <ThumbsUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label="Mark insight not helpful"
                          aria-pressed={insight.helpful_vote === -1}
                          disabled={votingInsightId === insight.id}
                          onClick={() => void handleFeedbackVote(insight.id, -1)}
                          className={`p-1.5 rounded-md border transition-colors cursor-pointer ${
                            insight.helpful_vote === -1
                              ? "bg-red-100 border-red-300 text-red-700 dark:bg-red-950/50 dark:border-red-800 dark:text-red-300"
                              : "bg-background border-border text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          <ThumbsDown className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* Refresh Confirmation Dialog */}
      <Dialog open={refreshConfirmOpen} onOpenChange={setRefreshConfirmOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Refresh AI Insights?</DialogTitle>
            <DialogDescription>
              You currently have {insights.length} active insight
              {insights.length === 1 ? "" : "s"}. Running a fresh synthesis will
              archive un-dismissed insights into History and generate new ones
              from your latest data.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setRefreshConfirmOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={() => {
                setRefreshConfirmOpen(false);
                void runRefresh();
              }}
            >
              Refresh Now
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* One-Click Action Execution Confirmation Modal */}
      <ActionExecuteModal
        open={executeModalRec !== null}
        onOpenChange={(open) => {
          if (!open && !executingRec) setExecuteModalRec(null);
        }}
        recommendation={executeModalRec}
        currentUser={currentUser}
        executing={executingRec}
        onConfirm={handleExecuteRecommendation}
      />
    </div>
  );
}
