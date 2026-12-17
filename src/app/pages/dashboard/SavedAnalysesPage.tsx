import { useCallback, useEffect, useState } from "react";
import { API_BASE_URL } from "../../config/api";
import { toast } from "sonner";
import {
  Archive,
  BookmarkCheck,
  CalendarClock,
  Clock,
  Eye,
  Pause,
  Play,
  Plus,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { ANALYTICS_HUB_TABS, PageHeader, PageShell, PageSubNav } from "../../components/shell/PageShell";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Textarea } from "../../components/ui/textarea";

interface SavedAnalysis {
  id: number;
  title: string;
  description?: string | null;
  analysis_type: "query_template" | "metric_recipe" | "dashboard" | "rag_query";
  source_id?: number | null;
  parameters_json: Record<string, unknown>;
  version: number;
  visibility: "private" | "shared";
  shared_with_user_ids_json: number[];
  is_archived: boolean;
  updated_at: string;
}

interface SnapshotMetric {
  name: string;
  value: number | string | null;
  unit?: string | null;
}

interface SnapshotResults {
  columns: string[];
  rows: Record<string, unknown>[];
  row_count?: number;
  is_truncated?: boolean;
}

const COMPLETENESS_LABELS: Record<string, string> = {
  complete: "Complete",
  partial: "Partial — some parts failed",
  failed: "Failed",
  definition_only: "Definition only — nothing executable",
};

function formatSnapshotValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") {
    return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value);
  }
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function SnapshotView({ snapshot }: { snapshot: Record<string, unknown> }) {
  const metrics = Array.isArray(snapshot.metrics) ? (snapshot.metrics as SnapshotMetric[]) : [];
  const results = (snapshot.results && typeof snapshot.results === "object"
    ? snapshot.results
    : null) as SnapshotResults | null;
  const completeness = String(snapshot.completeness || "");
  const columns = results?.columns ?? [];
  const rows = results?.rows ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 text-xs text-slate-600">
        {completeness && (
          <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
            {COMPLETENESS_LABELS[completeness] ?? completeness}
          </span>
        )}
        {typeof snapshot.generated_at === "string" && (
          <span>Generated {new Date(snapshot.generated_at).toLocaleString()}</span>
        )}
      </div>

      {metrics.length > 0 && (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {metrics.map((m, i) => (
            <div key={`${m.name}-${i}`} className="rounded-lg border border-slate-200 p-3">
              <p className="text-xs text-slate-500">{m.name}</p>
              <p className="text-lg font-semibold text-slate-900">
                {formatSnapshotValue(m.value)}
                {m.unit ? <span className="ml-1 text-xs font-normal text-slate-500">{m.unit}</span> : null}
              </p>
            </div>
          ))}
        </div>
      )}

      {results && (
        <div className="max-h-72 overflow-auto rounded-lg border border-slate-200">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-slate-50">
              <tr>
                {columns.map((col) => (
                  <th key={col} className="px-3 py-2 font-medium text-slate-600">{col}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i} className="border-t border-slate-100">
                  {columns.map((col) => (
                    <td key={col} className="px-3 py-1.5 text-slate-800">{formatSnapshotValue(row?.[col])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="border-t border-slate-100 px-3 py-1.5 text-xs text-slate-500">
            {results.row_count ?? rows.length} row{(results.row_count ?? rows.length) === 1 ? "" : "s"}
            {results.is_truncated ? " (truncated)" : ""}
          </p>
        </div>
      )}

      {metrics.length === 0 && !results && (
        <p className="text-sm text-slate-600">
          {completeness === "definition_only"
            ? "This analysis has no executable SQL query or metric yet, so the snapshot only records its definition."
            : "This snapshot has no results."}
        </p>
      )}

      <details className="rounded-lg border border-slate-200">
        <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-slate-600">Raw snapshot JSON</summary>
        <pre className="max-h-64 overflow-auto rounded-b-lg bg-slate-900 p-3 text-xs text-slate-100">
          {JSON.stringify(snapshot, null, 2)}
        </pre>
      </details>
    </div>
  );
}

interface AnalysisRun {
  id: number;
  analysis_id: number;
  run_key: string;
  status: "pending" | "running" | "completed" | "failed" | "cancelled";
  snapshot_json?: Record<string, unknown> | null;
  failure_reason?: string | null;
  created_at: string;
}

interface AnalysisSchedule {
  id: number;
  analysis_id: number;
  timezone: string;
  recurrence: "daily" | "weekly" | "monthly" | "cron";
  recipients_json: string[];
  is_paused: boolean;
  pause_reason?: string | null;
  next_run_at?: string | null;
  retention_days: number;
}

export function SavedAnalysesPage() {
  const [scope, setScope] = useState<"mine" | "shared" | "archived">("mine");
  const [items, setItems] = useState<SavedAnalysis[]>([]);
  const [loading, setLoading] = useState(true);

  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [analysisType, setAnalysisType] = useState<SavedAnalysis["analysis_type"]>("query_template");
  const [sourceId, setSourceId] = useState("");
  const [visibility, setVisibility] = useState<"private" | "shared">("private");

  const [selectedAnalysis, setSelectedAnalysis] = useState<SavedAnalysis | null>(null);
  const [editTarget, setEditTarget] = useState<SavedAnalysis | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editVisibility, setEditVisibility] = useState<"private" | "shared">("private");
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [snapshotModal, setSnapshotModal] = useState<Record<string, unknown> | null>(null);

  const [scheduleTarget, setScheduleTarget] = useState<SavedAnalysis | null>(null);
  const [schedule, setSchedule] = useState<AnalysisSchedule | null>(null);
  const [tz, setTz] = useState("UTC");
  const [recurrence, setRecurrence] = useState<AnalysisSchedule["recurrence"]>("weekly");
  const [recipientsText, setRecipientsText] = useState("");
  const [nextRunsPreview, setNextRunsPreview] = useState<string[]>([]);

  const authHeaders = () => ({
    Authorization: `Bearer ${localStorage.getItem("token") || ""}`,
    "Content-Type": "application/json",
  });

  const loadAnalyses = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses?scope=${scope}`, {
        headers: authHeaders(),
      });
      if (!res.ok) throw new Error("Failed to load saved analyses");
      setItems(await res.json());
    } catch (err: any) {
      toast.error(err.message || "Failed to load saved analyses");
    } finally {
      setLoading(false);
    }
  }, [scope]);

  useEffect(() => {
    loadAnalyses();
  }, [loadAnalyses]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
          title,
          description: description || null,
          analysis_type: analysisType,
          source_id: sourceId ? Number(sourceId) : null,
          parameters_json: {},
          visibility,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to create analysis");
      }
      toast.success("Saved analysis created");
      setShowCreate(false);
      setTitle("");
      setDescription("");
      setSourceId("");
      loadAnalyses();
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editTarget) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses/${editTarget.id}`, {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({
          title: editTitle,
          description: editDescription || null,
          visibility: editVisibility,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to update analysis");
      }
      toast.success("Saved analysis updated");
      setEditTarget(null);
      loadAnalyses();
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const handleRerun = async (item: SavedAnalysis) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses/${item.id}/rerun`, {
        method: "POST",
        headers: authHeaders(),
      });
      if (!res.ok) throw new Error("Failed to rerun analysis");
      const run: AnalysisRun = await res.json();
      toast.success(`Run #${run.id} completed`);
      if (selectedAnalysis?.id === item.id) {
        loadRuns(item.id);
      }
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const handleArchive = async (item: SavedAnalysis) => {
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/analyses/${item.id}/archive?archived=${!item.is_archived}`,
        { method: "POST", headers: authHeaders() }
      );
      if (!res.ok) throw new Error("Failed to update archive state");
      toast.success(item.is_archived ? "Analysis restored" : "Analysis archived");
      loadAnalyses();
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const loadRuns = async (analysisId: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses/${analysisId}/runs`, {
        headers: authHeaders(),
      });
      if (!res.ok) throw new Error("Failed to load runs");
      setRuns(await res.json());
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const handleCancelRun = async (runId: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses/runs/${runId}/cancel`, {
        method: "POST",
        headers: authHeaders(),
      });
      if (!res.ok) throw new Error("Failed to cancel run");
      toast.success("Run cancelled");
      if (selectedAnalysis) loadRuns(selectedAnalysis.id);
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const openScheduleDrawer = async (item: SavedAnalysis) => {
    setScheduleTarget(item);
    setNextRunsPreview([]);
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses/${item.id}/schedule`, {
        headers: authHeaders(),
      });
      if (res.ok) {
        const data: AnalysisSchedule | null = await res.json();
        setSchedule(data);
        if (data) {
          setTz(data.timezone);
          setRecurrence(data.recurrence);
          setRecipientsText((data.recipients_json || []).join(", "));
          const prevRes = await fetch(`${API_BASE_URL}/api/analyses/${item.id}/schedule/preview`, {
            headers: authHeaders(),
          });
          if (prevRes.ok) {
            const prevData = await prevRes.json();
            setNextRunsPreview(prevData.next_runs || []);
          }
        } else {
          setTz("UTC");
          setRecurrence("weekly");
          setRecipientsText("");
        }
      }
    } catch {
      toast.error("Failed to load schedule");
    }
  };

  const saveSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!scheduleTarget) return;
    try {
      const recipients = recipientsText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await fetch(`${API_BASE_URL}/api/analyses/${scheduleTarget.id}/schedule`, {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({
          timezone: tz,
          recurrence,
          recipients_json: recipients,
          is_paused: schedule?.is_paused ?? false,
          retention_days: schedule?.retention_days ?? 90,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to save schedule");
      }
      toast.success("Schedule saved");
      openScheduleDrawer(scheduleTarget);
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const togglePauseSchedule = async () => {
    if (!scheduleTarget || !schedule) return;
    const action = schedule.is_paused ? "resume" : "pause";
    try {
      const res = await fetch(`${API_BASE_URL}/api/analyses/${scheduleTarget.id}/schedule/${action}`, {
        method: "POST",
        headers: authHeaders(),
      });
      if (!res.ok) throw new Error(`Failed to ${action} schedule`);
      toast.success(`Schedule ${action}d`);
      openScheduleDrawer(scheduleTarget);
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  return (
    <PageShell>
      <PageHeader
        title="Saved Analyses & Scheduled Reports"
        subtitle="Versioned analyses, reproducible snapshots, and timezone-aware report schedules."
        icon={<BookmarkCheck className="h-5 w-5" />}
        subNav={<PageSubNav items={ANALYTICS_HUB_TABS} label="Analytics Hub navigation" />}
        actions={
          <Button onClick={() => setShowCreate(true)} size="sm" className="gap-2">
            <Plus className="h-4 w-4" />
            New Saved Analysis
          </Button>
        }
      />

      <div className="flex gap-2 border-b border-border pb-2">
        {(["mine", "shared", "archived"] as const).map((tab) => (
          <button
            key={tab}
            type="button"
            onClick={() => setScope(tab)}
            className={`rounded-md px-3 py-1.5 text-sm font-medium capitalize transition-colors ${
              scope === tab
                ? "bg-primary/10 text-primary border border-primary/20"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            {tab === "mine" ? "My Analyses" : tab}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="text-sm text-muted-foreground py-8">Loading saved analyses...</div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          No saved analyses in this view yet.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {items.map((item) => (
            <div
              key={item.id}
              className="rounded-xl border border-border bg-card text-card-foreground p-4 shadow-xs space-y-3"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="font-semibold text-foreground">{item.title}</h3>
                  {item.description && (
                    <p className="text-xs text-muted-foreground mt-0.5">{item.description}</p>
                  )}
                </div>
                <span className="rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium text-muted-foreground tabular-nums">
                  v{item.version} · {item.visibility}
                </span>
              </div>

              <div className="text-xs text-muted-foreground">
                Type: <span className="font-medium text-foreground">{item.analysis_type}</span>
                {item.source_id ? ` · Source #${item.source_id}` : ""}
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-hairline">
                <button
                  type="button"
                  onClick={() => handleRerun(item)}
                  className="inline-flex items-center gap-1 rounded-md bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary hover:bg-primary/20"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Rerun
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedAnalysis(item);
                    loadRuns(item.id);
                  }}
                  className="inline-flex items-center gap-1 rounded-md bg-muted px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted/80"
                >
                  <Clock className="h-3.5 w-3.5" /> Runs
                </button>
                <button
                  type="button"
                  onClick={() => openScheduleDrawer(item)}
                  className="inline-flex items-center gap-1 rounded-md bg-muted px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted/80"
                >
                  <CalendarClock className="h-3.5 w-3.5" /> Schedule
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEditTarget(item);
                    setEditTitle(item.title);
                    setEditDescription(item.description || "");
                    setEditVisibility((item.visibility as "private" | "shared") || "private");
                  }}
                  className="inline-flex items-center gap-1 rounded-md bg-muted px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted/80"
                >
                  Edit
                </button>
                <button
                  type="button"
                  onClick={() => handleArchive(item)}
                  className="inline-flex items-center gap-1 rounded-md bg-muted px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted/80"
                >
                  <Archive className="h-3.5 w-3.5" /> {item.is_archived ? "Restore" : "Archive"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {selectedAnalysis && (
        <div className="rounded-xl border border-border bg-card text-card-foreground p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-foreground">
              Run History — {selectedAnalysis.title}
            </h2>
            <button
              type="button"
              onClick={() => setSelectedAnalysis(null)}
              className="text-xs text-muted-foreground hover:text-foreground"
            >
              Close
            </button>
          </div>
          {runs.length === 0 ? (
            <p className="text-xs text-muted-foreground">No runs recorded yet.</p>
          ) : (
            <div className="divide-y divide-border">
              {runs.map((run) => (
                <div key={run.id} className="flex items-center justify-between py-2 text-xs">
                  <div>
                    <span className="font-medium text-foreground tabular-nums">Run #{run.id}</span> ·{" "}
                    <span className="uppercase font-semibold">{run.status}</span>
                    {run.failure_reason && (
                      <span className="text-destructive ml-2">{run.failure_reason}</span>
                    )}
                  </div>
                  <div className="flex gap-2">
                    {run.snapshot_json && (
                      <button
                        type="button"
                        onClick={() => setSnapshotModal(run.snapshot_json || null)}
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        <Eye className="h-3.5 w-3.5" /> Snapshot
                      </button>
                    )}
                    {(run.status === "pending" || run.status === "running") && (
                      <button
                        type="button"
                        onClick={() => handleCancelRun(run.id)}
                        className="inline-flex items-center gap-1 text-destructive hover:underline"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Cancel
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <form
            onSubmit={handleCreate}
            className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground p-6 space-y-4 shadow-xl"
          >
            <h2 className="text-lg font-semibold text-foreground">New Saved Analysis</h2>
            <Input
              required
              aria-label="Analysis title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Analysis title"
              className="h-10"
            />
            <Textarea
              aria-label="Analysis description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Description (optional)"
            />
            <div className="grid grid-cols-2 gap-3">
              <select
                aria-label="Analysis type"
                value={analysisType}
                onChange={(e) => setAnalysisType(e.target.value as any)}
                className="ds-select rounded-lg border px-3 py-2 text-sm h-10"
              >
                <option value="query_template">Query Template</option>
                <option value="metric_recipe">Metric Recipe</option>
                <option value="dashboard">Dashboard</option>
                <option value="rag_query">RAG Query</option>
                <option value="report_snapshot">Report Snapshot</option>
              </select>
              <Input
                type="number"
                aria-label="Source ID"
                value={sourceId}
                onChange={(e) => setSourceId(e.target.value)}
                placeholder="Source ID (optional)"
                className="h-10"
              />
            </div>
            <select
              aria-label="Analysis visibility"
              value={visibility}
              onChange={(e) => setVisibility(e.target.value as any)}
              className="ds-select w-full rounded-lg border px-3 py-2 text-sm h-10"
            >
              <option value="private">Private (default)</option>
              <option value="shared">Shared</option>
            </select>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setShowCreate(false)}>
                Cancel
              </Button>
              <Button type="submit">Create</Button>
            </div>
          </form>
        </div>
      )}

      {scheduleTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <form
            onSubmit={saveSchedule}
            className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground p-6 space-y-4 shadow-xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold text-foreground">
                Schedule: {scheduleTarget.title}
              </h2>
              {schedule && (
                <Button type="button" variant="outline" size="sm" onClick={togglePauseSchedule} className="gap-1">
                  {schedule.is_paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
                  {schedule.is_paused ? "Resume" : "Pause"}
                </Button>
              )}
            </div>
            <Input
              aria-label="IANA Timezone"
              value={tz}
              onChange={(e) => setTz(e.target.value)}
              placeholder="IANA Timezone (e.g. America/New_York)"
              className="h-10"
            />
            <select
              aria-label="Schedule recurrence"
              value={recurrence}
              onChange={(e) => setRecurrence(e.target.value as any)}
              className="ds-select w-full rounded-lg border px-3 py-2 text-sm h-10"
            >
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
            <Input
              aria-label="Recipient emails"
              value={recipientsText}
              onChange={(e) => setRecipientsText(e.target.value)}
              placeholder="Verified tenant emails (comma-separated)"
              className="h-10"
            />
            {nextRunsPreview.length > 0 && (
              <div className="rounded-lg bg-muted p-3 text-xs text-muted-foreground space-y-1">
                <div className="font-medium text-foreground">Next Scheduled Runs ({tz || "UTC"}):</div>
                {nextRunsPreview.map((r) => {
                  try {
                    return <div key={r}>{new Date(r).toLocaleString(undefined, { timeZone: tz || "UTC" })}</div>;
                  } catch {
                    return <div key={r}>{new Date(r).toLocaleString()}</div>;
                  }
                })}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setScheduleTarget(null)}>
                Close
              </Button>
              <Button type="submit">Save Schedule</Button>
            </div>
          </form>
        </div>
      )}

      {editTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <form
            onSubmit={handleUpdate}
            className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground p-6 space-y-4 shadow-xl"
          >
            <h2 className="text-lg font-semibold text-foreground">Edit Saved Analysis (v{editTarget.version})</h2>
            <Input
              required
              value={editTitle}
              onChange={(e) => setEditTitle(e.target.value)}
              placeholder="Analysis title"
              className="h-10"
            />
            <Textarea
              value={editDescription}
              onChange={(e) => setEditDescription(e.target.value)}
              placeholder="Description"
            />
            <select
              value={editVisibility}
              onChange={(e) => setEditVisibility(e.target.value as "private" | "shared")}
              className="ds-select w-full rounded-lg border px-3 py-2 text-sm h-10"
            >
              <option value="private">Private</option>
              <option value="shared">Shared</option>
            </select>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setEditTarget(null)}>
                Cancel
              </Button>
              <Button type="submit">Save Changes</Button>
            </div>
          </form>
        </div>
      )}

      {snapshotModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-xl border border-border bg-card text-card-foreground p-6 space-y-4 shadow-xl">
            <h2 className="text-lg font-semibold text-foreground">Report Snapshot</h2>
            <SnapshotView snapshot={snapshotModal} />
            <div className="flex justify-end">
              <Button type="button" variant="outline" onClick={() => setSnapshotModal(null)}>
                Close
              </Button>
            </div>
          </div>
        </div>
      )}
    </PageShell>
  );
}
