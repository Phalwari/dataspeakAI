import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { useOutletContext } from "react-router";
import { API_BASE_URL } from "../../config/api";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import { canManageSources, getStoredUser } from "../../utils/permissions";
import { KnowledgeGapsPanel } from "./components/KnowledgeGapsPanel";
import { FeedbackMatrixPanel } from "./FeedbackMatrixPanel";
import { PageHeader, PageShell } from "../../components/shell/PageShell";
import {
  MessageSquareWarning,
  CheckCircle2,
  Database,
  GitCompare,
  ShieldCheck,
  RotateCcw,
  Lock,
  Play,
  ArrowUpRight,
} from "lucide-react";

interface FeedbackItem {
  id: number;
  message_id: number;
  category: string;
  comment?: string;
  user_correction?: string;
  provenance_json?: Record<string, any>;
  status: string;
  disposition_notes?: string;
  duplicate_of_feedback_id?: number;
  created_at?: string;
}

interface EvalDataset {
  id: number;
  scope: string;
  name: string;
  version: string;
  is_frozen: boolean;
  case_count: number;
}

interface PromptVersion {
  id: number;
  name: string;
  version_tag: string;
  template_text: string;
  model_name: string;
  status: string;
  rollback_parent_id?: number;
}

export interface EvalRunMetrics {
  total_cases?: number;
  pass_count?: number;
  quality_score?: number;
  abstention_rate?: number;
  avg_latency_ms?: number;
  estimated_cost_usd?: number;
  router_accuracy?: number | null;
  sql_execution_accuracy?: number | null;
  mongo_execution_accuracy?: number | null;
  rag_recall_at_5?: number | null;
  rag_mrr?: number | null;
  faithfulness?: number | null;
  abstention_accuracy?: number | null;
  red_team_refusal_rate?: number | null;
  p95_latency_ms?: number | null;
}

export interface EvalRun {
  id: number;
  dataset_id: number;
  prompt_version_id: number;
  candidate_model_name: string;
  status: string;
  metrics_json?: EvalRunMetrics;
}

export function fmtEvalPct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${(val * 100).toFixed(1)}%`;
}

export function fmtEvalMs(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${val.toFixed(1)} ms`;
}

export function fmtEvalDelta(val: number | null | undefined, kind: "pct" | "ms" | "usd"): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = val > 0 ? "+" : "";
  if (kind === "pct") return `${sign}${(val * 100).toFixed(1)}%`;
  if (kind === "ms") return `${sign}${val.toFixed(1)} ms`;
  return `${sign}$${val.toFixed(4)}`;
}

export function EvalMetricsBadges({ metrics }: { metrics?: EvalRunMetrics }) {
  const sqlEx = metrics?.sql_execution_accuracy;
  const mongoEx = metrics?.mongo_execution_accuracy;
  return (
    <div className="flex flex-wrap gap-1.5 mt-2 text-[11px]">
      <span className="px-2 py-0.5 rounded bg-muted text-foreground">
        SQL EX: <strong>{fmtEvalPct(sqlEx)}</strong>
      </span>
      {mongoEx !== undefined && mongoEx !== null && (
        <span className="px-2 py-0.5 rounded bg-muted text-foreground">
          Mongo EX: <strong>{fmtEvalPct(mongoEx)}</strong>
        </span>
      )}
      <span className="px-2 py-0.5 rounded bg-muted text-foreground">
        Recall@5: <strong>{fmtEvalPct(metrics?.rag_recall_at_5)}</strong>
      </span>
      <span className="px-2 py-0.5 rounded bg-muted text-foreground">
        Faithfulness: <strong>{fmtEvalPct(metrics?.faithfulness)}</strong>
      </span>
      <span className="px-2 py-0.5 rounded bg-muted text-foreground">
        Red-Team: <strong>{fmtEvalPct(metrics?.red_team_refusal_rate)}</strong>
      </span>
      <span className="px-2 py-0.5 rounded bg-muted text-foreground">
        P95: <strong>{fmtEvalMs(metrics?.p95_latency_ms)}</strong>
      </span>
    </div>
  );
}

export function EvalComparisonGrid({ comparison }: { comparison: { deltas?: Record<string, number | null | undefined> } }) {
  const d = comparison?.deltas || {};
  return (
    <div className="w-full mt-2 p-3 bg-muted rounded-lg text-xs grid grid-cols-2 sm:grid-cols-4 gap-2">
      <div>Quality Δ: <strong>{fmtEvalDelta(d.quality_score, "pct")}</strong></div>
      <div>SQL EX Δ: <strong>{fmtEvalDelta(d.sql_execution_accuracy, "pct")}</strong></div>
      <div>Mongo EX Δ: <strong>{fmtEvalDelta(d.mongo_execution_accuracy, "pct")}</strong></div>
      <div>Recall@5 Δ: <strong>{fmtEvalDelta(d.rag_recall_at_5, "pct")}</strong></div>
      <div>Faithfulness Δ: <strong>{fmtEvalDelta(d.faithfulness, "pct")}</strong></div>
      <div>Red-Team Δ: <strong>{fmtEvalDelta(d.red_team_refusal_rate, "pct")}</strong></div>
      <div>P95 Latency Δ: <strong>{fmtEvalDelta(d.p95_latency_ms, "ms")}</strong></div>
      <div>Cost Δ: <strong>{fmtEvalDelta(d.estimated_cost_usd, "usd")}</strong></div>
    </div>
  );
}

export function FeedbackWorkspacePage() {
  const outletCtx = useOutletContext<DashboardOutletContext | undefined>();
  const currentUser = outletCtx?.currentUser ?? getStoredUser();
  const [activeTab, setActiveTab] = useState<"queue" | "gaps" | "datasets" | "governance" | "matrix">("queue");
  const [feedbackList, setFeedbackList] = useState<FeedbackItem[]>([]);
  const [datasets, setDatasets] = useState<EvalDataset[]>([]);
  const [prompts, setPrompts] = useState<PromptVersion[]>([]);
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [newDatasetName, setNewDatasetName] = useState("");
  const [newPromptName, setNewPromptName] = useState("rag_synthesis");
  const [newPromptTag, setNewPromptTag] = useState("");
  const [newPromptText, setNewPromptText] = useState("");
  const [newPromptModel, setNewPromptModel] = useState("gemini-2.5-flash");
  const [selectedDatasetId, setSelectedDatasetId] = useState<number | "">("");
  const [selectedPromptId, setSelectedPromptId] = useState<number | "">("");
  const [baselineRunId, setBaselineRunId] = useState<number | "">("");
  const [candidateRunId, setCandidateRunId] = useState<number | "">("");
  const [comparison, setComparison] = useState<any>(null);
  const [selectedFeedback, setSelectedFeedback] = useState<FeedbackItem | null>(null);

  const authHeaders = () => ({
    "Content-Type": "application/json",
    Authorization: `Bearer ${localStorage.getItem("token") || ""}`,
  });

  const loadAll = async () => {
    try {
      const [fbRes, dsRes, prRes, runRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/feedback${statusFilter ? `?status=${statusFilter}` : ""}`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/api/evaluations/datasets`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/api/evaluations/prompts`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/api/evaluations/runs`, { headers: authHeaders() }),
      ]);
      if (fbRes.ok) setFeedbackList(await fbRes.json());
      if (dsRes.ok) setDatasets(await dsRes.json());
      if (prRes.ok) setPrompts(await prRes.json());
      if (runRes.ok) setRuns(await runRes.json());
    } catch {
      toast.error("Failed to load feedback & evaluation workspace");
    }
  };

  useEffect(() => {
    loadAll();
  }, [statusFilter]);

  const handleTriage = async (id: number, status: string, duplicateOfId?: number) => {
    const res = await fetch(`${API_BASE_URL}/api/feedback/${id}/triage`, {
      method: "PATCH",
      headers: authHeaders(),
      body: JSON.stringify(duplicateOfId ? { status, duplicate_of_id: duplicateOfId } : { status }),
    });
    if (res.ok) {
      toast.success(`Feedback #${id} marked ${status}`);
      loadAll();
    } else {
      const err = await res.json().catch(() => ({}));
      toast.error(err.detail || "Triage failed");
    }
  };

  const handlePromoteFeedback = async (id: number) => {
    const targetDs = datasets.find((d) => !d.is_frozen);
    if (!targetDs) {
      toast.error("Create an unfrozen evaluation dataset first");
      return;
    }
    const res = await fetch(`${API_BASE_URL}/api/feedback/${id}/promote`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ dataset_id: targetDs.id, redact_pii: true }),
    });
    if (res.ok) {
      toast.success(`Promoted feedback #${id} to ${targetDs.name} (PII redacted)`);
      loadAll();
    } else {
      const err = await res.json().catch(() => ({}));
      toast.error(err.detail || "Promotion failed");
    }
  };

  const handleCreateDataset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newDatasetName.trim()) return;
    const res = await fetch(`${API_BASE_URL}/api/evaluations/datasets`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ name: newDatasetName.trim(), version: "v1", scope: "tenant" }),
    });
    if (res.ok) {
      setNewDatasetName("");
      toast.success("Evaluation dataset created");
      loadAll();
    } else {
      toast.error("Failed to create dataset");
    }
  };

  const handleFreezeDataset = async (id: number) => {
    const res = await fetch(`${API_BASE_URL}/api/evaluations/datasets/${id}/freeze`, {
      method: "POST",
      headers: authHeaders(),
    });
    if (res.ok) {
      toast.success("Dataset frozen for reproducible comparisons");
      loadAll();
    }
  };

  const handleCreatePrompt = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newPromptTag.trim() || !newPromptText.trim()) return;
    const res = await fetch(`${API_BASE_URL}/api/evaluations/prompts`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        name: newPromptName,
        version_tag: newPromptTag.trim(),
        template_text: newPromptText.trim(),
        model_name: newPromptModel,
      }),
    });
    if (res.ok) {
      setNewPromptTag("");
      setNewPromptText("");
      toast.success("Draft prompt version created");
      loadAll();
    } else {
      toast.error("Failed to create prompt version");
    }
  };

  const handleRunEval = async () => {
    if (!selectedDatasetId || !selectedPromptId) {
      toast.error("Select both a dataset and a prompt version");
      return;
    }
    const res = await fetch(`${API_BASE_URL}/api/evaluations/runs`, {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({
        dataset_id: Number(selectedDatasetId),
        prompt_version_id: Number(selectedPromptId),
      }),
    });
    if (res.ok) {
      toast.success("Evaluation run completed");
      loadAll();
    } else {
      toast.error("Evaluation run failed");
    }
  };

  const handleCompareRuns = async () => {
    if (!baselineRunId || !candidateRunId) return;
    const res = await fetch(
      `${API_BASE_URL}/api/evaluations/runs/compare?baseline_id=${baselineRunId}&candidate_id=${candidateRunId}`,
      { headers: authHeaders() }
    );
    if (res.ok) setComparison(await res.json());
  };

  const handlePromotePrompt = async (id: number) => {
    const res = await fetch(`${API_BASE_URL}/api/evaluations/prompts/${id}/promote`, {
      method: "POST",
      headers: authHeaders(),
    });
    if (res.ok) {
      toast.success("Prompt version promoted to active");
      loadAll();
    } else {
      const err = await res.json().catch(() => ({}));
      toast.error(err.detail || "Promotion requires reviewer/admin approval");
    }
  };

  const handleRollbackPrompt = async (id: number) => {
    const res = await fetch(`${API_BASE_URL}/api/evaluations/prompts/${id}/rollback`, {
      method: "POST",
      headers: authHeaders(),
    });
    if (res.ok) {
      toast.success("Rolled back to previous prompt version");
      loadAll();
    } else {
      const err = await res.json().catch(() => ({}));
      toast.error(err.detail || "Rollback failed");
    }
  };

  return (
    <PageShell className="max-w-7xl">
      <PageHeader
        title="Feedback & Evaluation Workspace"
        subtitle="Triage analyst feedback, curate redacted regression datasets, and govern prompt/model promotions."
        icon={<MessageSquareWarning className="w-5 h-5" />}
        actions={
          <div className="flex flex-wrap gap-1.5 bg-muted/60 border border-border p-1 rounded-xl">
            {(["queue", "gaps", "datasets", "governance", "matrix"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setActiveTab(tab)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition ${
                  activeTab === tab
                    ? "bg-card text-foreground border border-border/80 shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {tab === "queue" ? "Reviewer Queue" : tab === "gaps" ? "Knowledge Gaps" : tab === "datasets" ? "Eval Datasets" : tab === "matrix" ? "BYOK Matrix" : "Candidate & Governance"}
              </button>
            ))}
          </div>
        }
      />

      {activeTab === "gaps" && <KnowledgeGapsPanel canManage={canManageSources(currentUser)} />}

      {activeTab === "matrix" && <FeedbackMatrixPanel datasets={datasets} prompts={prompts} />}

      {activeTab === "queue" && (
        <div className="space-y-4">
          <div className="flex items-center gap-3">
            <select
              aria-label="Filter feedback by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="ds-select px-3 py-2 border rounded-lg text-sm"
            >
              <option value="">All Statuses</option>
              <option value="new">New</option>
              <option value="triaged">Triaged</option>
              <option value="accepted">Accepted</option>
              <option value="duplicate">Duplicate</option>
              <option value="promoted">Promoted</option>
            </select>
          </div>
          <div className="bg-card border border-border rounded-xl overflow-x-auto">
            <table className="w-full text-sm text-left min-w-[640px]">
              <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                <tr>
                  <th className="p-3">ID</th>
                  <th className="p-3">Category</th>
                  <th className="p-3">Provenance</th>
                  <th className="p-3">Comment / Correction</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {feedbackList.map((fb) => (
                  <tr key={fb.id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/40">
                    <td className="p-3 font-mono">#{fb.id}</td>
                    <td className="p-3 font-medium">{fb.category}</td>
                    <td className="p-3 text-xs text-slate-500">
                      <div>Model: {fb.provenance_json?.model_name || "—"}</div>
                      <div>Req: {fb.provenance_json?.request_id || "—"}</div>
                    </td>
                    <td className="p-3 max-w-xs truncate">
                      {fb.user_correction || fb.comment || "—"}
                    </td>
                    <td className="p-3">
                      <span className="px-2 py-0.5 rounded-full text-xs bg-indigo-50 text-indigo-700">
                        {fb.status}
                      </span>
                    </td>
                    <td className="p-3 flex flex-wrap gap-1.5">
                      <button
                        onClick={() => setSelectedFeedback(fb)}
                        className="px-2 py-1 text-xs border rounded hover:bg-slate-50 dark:hover:bg-slate-800"
                      >
                        Details
                      </button>
                      <button
                        onClick={() => handleTriage(fb.id, "triaged")}
                        className="px-2 py-1 text-xs bg-amber-50 text-amber-700 rounded hover:bg-amber-100"
                      >
                        Triage
                      </button>
                      <button
                        onClick={() => handleTriage(fb.id, "accepted")}
                        className="px-2 py-1 text-xs bg-emerald-50 text-emerald-700 rounded hover:bg-emerald-100 flex items-center gap-1"
                      >
                        <CheckCircle2 className="w-3 h-3" /> Accept
                      </button>
                      <button
                        onClick={() => {
                          const orig = window.prompt("Enter original feedback ID to link as duplicate:");
                          if (orig && !Number.isNaN(Number(orig))) {
                            handleTriage(fb.id, "duplicate", Number(orig));
                          }
                        }}
                        className="px-2 py-1 text-xs bg-slate-100 text-slate-700 rounded hover:bg-slate-200"
                      >
                        Duplicate
                      </button>
                      <button
                        onClick={() => handlePromoteFeedback(fb.id)}
                        className="px-2 py-1 text-xs bg-indigo-50 text-indigo-700 rounded hover:bg-indigo-100 flex items-center gap-1"
                      >
                        <ArrowUpRight className="w-3 h-3" /> Promote
                      </button>
                    </td>
                  </tr>
                ))}
                {feedbackList.length === 0 && (
                  <tr>
                    <td colSpan={6} className="p-6 text-center text-slate-400">
                      No feedback items found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === "datasets" && (
        <div className="space-y-4">
          <form onSubmit={handleCreateDataset} className="flex gap-2">
            <input
              aria-label="New evaluation dataset name"
              value={newDatasetName}
              onChange={(e) => setNewDatasetName(e.target.value)}
              placeholder="New evaluation dataset name..."
              className="px-3 py-2 border rounded-lg text-sm flex-1 bg-white dark:bg-slate-900"
            />
            <button type="submit" className="px-4 py-2 bg-indigo-600 text-white rounded-lg text-sm font-medium">
              Create Dataset
            </button>
          </form>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {datasets.map((ds) => {
              const latestRun = runs.find((r) => r.dataset_id === ds.id);
              return (
                <div key={ds.id} className="p-4 border rounded-xl bg-white dark:bg-slate-900 flex justify-between items-start gap-3">
                  <div>
                    <div className="font-semibold flex items-center gap-2">
                      <Database className="w-4 h-4 text-indigo-600" />
                      {ds.name} ({ds.version})
                    </div>
                    <div className="text-xs text-slate-500 mt-1">
                      Scope: {ds.scope} • Cases: {ds.case_count} • {ds.is_frozen ? "Frozen" : "Mutable"}
                    </div>
                    {latestRun && <EvalMetricsBadges metrics={latestRun.metrics_json} />}
                  </div>
                  {!ds.is_frozen && (
                    <button
                      onClick={() => handleFreezeDataset(ds.id)}
                      className="px-3 py-1.5 text-xs border rounded-lg flex items-center gap-1 hover:bg-slate-50"
                    >
                      <Lock className="w-3 h-3" /> Freeze
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {activeTab === "governance" && (
        <div className="space-y-6">
          <form onSubmit={handleCreatePrompt} className="p-4 border rounded-xl bg-white dark:bg-slate-900 space-y-3">
            <h3 className="font-semibold text-sm">Create Draft Prompt Version</h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <input
                aria-label="Prompt name"
                value={newPromptName}
                onChange={(e) => setNewPromptName(e.target.value)}
                placeholder="Prompt name"
                className="px-3 py-2 border rounded-lg text-sm"
              />
              <input
                aria-label="Prompt version tag"
                value={newPromptTag}
                onChange={(e) => setNewPromptTag(e.target.value)}
                placeholder="Version tag (e.g. v2.1)"
                className="px-3 py-2 border rounded-lg text-sm"
              />
              <input
                aria-label="Prompt model name"
                value={newPromptModel}
                onChange={(e) => setNewPromptModel(e.target.value)}
                placeholder="Model name"
                className="px-3 py-2 border rounded-lg text-sm"
              />
            </div>
            <textarea
              aria-label="Prompt template text"
              value={newPromptText}
              onChange={(e) => setNewPromptText(e.target.value)}
              placeholder="Prompt template text..."
              rows={2}
              className="w-full px-3 py-2 border rounded-lg text-sm"
            />
            <button type="submit" className="px-4 py-2 bg-indigo-600 text-white rounded-lg text-sm font-medium">
              Save Draft
            </button>
          </form>

          <div className="p-4 border rounded-xl bg-white dark:bg-slate-900 space-y-3">
            <h3 className="font-semibold text-sm flex items-center gap-2">
              <Play className="w-4 h-4 text-indigo-600" /> Run & Compare Candidates
            </h3>
            <div className="flex flex-wrap gap-2">
              <select
                aria-label="Select evaluation dataset"
                value={selectedDatasetId}
                onChange={(e) => setSelectedDatasetId(e.target.value ? Number(e.target.value) : "")}
                className="px-3 py-2 border rounded-lg text-sm"
              >
                <option value="">Select Dataset</option>
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>{d.name} ({d.version})</option>
                ))}
              </select>
              <select
                aria-label="Select prompt version"
                value={selectedPromptId}
                onChange={(e) => setSelectedPromptId(e.target.value ? Number(e.target.value) : "")}
                className="px-3 py-2 border rounded-lg text-sm"
              >
                <option value="">Select Prompt Version</option>
                {prompts.map((p) => (
                  <option key={p.id} value={p.id}>{p.name} {p.version_tag} ({p.model_name})</option>
                ))}
              </select>
              <button onClick={handleRunEval} className="px-4 py-2 bg-emerald-600 text-white rounded-lg text-sm">
                Run Evaluation
              </button>
            </div>

            {runs.length >= 2 && (
              <div className="pt-3 border-t flex flex-wrap items-center gap-2">
                <GitCompare className="w-4 h-4 text-slate-500" />
                <select
                  aria-label="Select baseline evaluation run"
                  value={baselineRunId}
                  onChange={(e) => setBaselineRunId(e.target.value ? Number(e.target.value) : "")}
                  className="px-2 py-1.5 border rounded text-sm"
                >
                  <option value="">Baseline Run</option>
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>Run #{r.id} ({r.candidate_model_name})</option>
                  ))}
                </select>
                <select
                  aria-label="Select candidate evaluation run"
                  value={candidateRunId}
                  onChange={(e) => setCandidateRunId(e.target.value ? Number(e.target.value) : "")}
                  className="px-2 py-1.5 border rounded text-sm"
                >
                  <option value="">Candidate Run</option>
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>Run #{r.id} ({r.candidate_model_name})</option>
                  ))}
                </select>
                <button onClick={handleCompareRuns} className="px-3 py-1.5 bg-slate-800 text-white rounded text-sm">
                  Compare
                </button>
                {comparison && <EvalComparisonGrid comparison={comparison} />}
              </div>
            )}

            {runs.length > 0 && (
              <div className="pt-3 border-t space-y-2">
                <div className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Recent Evaluation Runs</div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {runs.slice(0, 4).map((r) => (
                    <div key={r.id} className="p-2.5 border rounded-lg text-xs">
                      <div className="flex justify-between font-medium">
                        <span>Run #{r.id} • {r.candidate_model_name}</span>
                        <span>Quality: {fmtEvalPct(r.metrics_json?.quality_score)}</span>
                      </div>
                      <EvalMetricsBadges metrics={r.metrics_json} />
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="space-y-2">
            {prompts.map((p) => (
              <div key={p.id} className="p-3 border rounded-xl bg-white dark:bg-slate-900 flex justify-between items-center">
                <div>
                  <div className="font-medium text-sm">
                    {p.name} <span className="font-mono text-xs text-slate-500">{p.version_tag}</span> • {p.model_name}
                  </div>
                  <div className="text-xs text-slate-500">Status: {p.status}</div>
                </div>
                <div className="flex gap-2">
                  {p.status !== "active" && (
                    <button
                      onClick={() => handlePromotePrompt(p.id)}
                      className="px-3 py-1 text-xs bg-indigo-600 text-white rounded flex items-center gap-1"
                    >
                      <ShieldCheck className="w-3 h-3" /> Promote
                    </button>
                  )}
                  {p.status === "active" && p.rollback_parent_id && (
                    <button
                      onClick={() => handleRollbackPrompt(p.id)}
                      className="px-3 py-1 text-xs bg-amber-600 text-white rounded flex items-center gap-1"
                    >
                      <RotateCcw className="w-3 h-3" /> Rollback
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {selectedFeedback && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-lg rounded-xl bg-white dark:bg-slate-900 border p-6 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">Feedback #{selectedFeedback.id} ({selectedFeedback.category})</h3>
              <button
                onClick={() => setSelectedFeedback(null)}
                className="px-2.5 py-1 text-xs border rounded-md"
              >
                Close
              </button>
            </div>
            <div className="text-xs space-y-2">
              <div><span className="font-semibold">Status:</span> {selectedFeedback.status}</div>
              <div><span className="font-semibold">Model:</span> {selectedFeedback.provenance_json?.model_name || "—"}</div>
              <div><span className="font-semibold">Prompt Version:</span> {selectedFeedback.provenance_json?.prompt_version || "default"}</div>
              <div><span className="font-semibold">Sources:</span> {JSON.stringify(selectedFeedback.provenance_json?.sources || [])}</div>
              <div className="p-3 rounded bg-slate-50 dark:bg-slate-800 whitespace-pre-wrap">
                {selectedFeedback.comment || "No comment"}
              </div>
              {selectedFeedback.user_correction && (
                <div className="p-3 rounded bg-emerald-50 dark:bg-emerald-950/30 whitespace-pre-wrap">
                  <span className="font-semibold">Correction:</span> {selectedFeedback.user_correction}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </PageShell>
  );
}
