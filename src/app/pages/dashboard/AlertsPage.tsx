import React, { useEffect, useState } from "react";
import { API_BASE_URL } from "../../config/api";
import { toast } from "sonner";
import { Bell, Plus, Play, Pause, VolumeX, CheckCircle2, AlertTriangle, ThumbsDown, Activity } from "lucide-react";

interface AlertRule {
  id: number;
  name: string;
  description?: string;
  rule_type: string;
  comparison_op: string;
  threshold_value?: number;
  anomaly_z_threshold: number;
  cadence: string;
  status: string;
  last_evaluated_at?: string;
  last_triggered_at?: string;
}

interface AlertEvent {
  id: number;
  rule_id: number;
  severity: string;
  title: string;
  summary: string;
  status: string;
  contributors_json?: Array<{ segment: string; current_value?: number; baseline_value?: number; delta: number; pct_change?: number }>;
  created_at?: string;
}

export function AlertsPage() {
  const [rules, setRules] = useState<AlertRule[]>([]);
  const [events, setEvents] = useState<AlertEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [ruleType, setRuleType] = useState<"threshold" | "anomaly">("threshold");
  const [comparisonOp, setComparisonOp] = useState("gt");
  const [thresholdValue, setThresholdValue] = useState("100");
  const [cadence, setCadence] = useState("daily");
  const [evalRule, setEvalRule] = useState<AlertRule | null>(null);
  const [evalObserved, setEvalObserved] = useState("");
  // M10: evaluations default to preview-only so a manual check never fires
  // events or emails unless the user explicitly unticks "Preview only".
  const [evalPreview, setEvalPreview] = useState(true);
  const [evaluating, setEvaluating] = useState(false);

  const token = localStorage.getItem("token") || "";
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Authorization: `Bearer ${token}`,
  };

  const fetchData = async () => {
    setLoading(true);
    try {
      const [rRes, eRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/alerts/rules`, { headers }),
        fetch(`${API_BASE_URL}/api/alerts/events`, { headers }),
      ]);
      if (rRes.ok) setRules(await rRes.json());
      if (eRes.ok) setEvents(await eRes.json());
    } catch {
      toast.error("Failed to load alerts data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      toast.error("Could not create alert rule");
      return;
    }
    try {
      const res = await fetch(`${API_BASE_URL}/api/alerts/rules`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          name: name.trim(),
          rule_type: ruleType,
          comparison_op: comparisonOp,
          threshold_value: ruleType === "threshold" ? Number(thresholdValue) : null,
          cadence,
          status: "preview",
        }),
      });
      if (!res.ok) throw new Error("Failed to create rule");
      toast.success("Alert rule created in preview mode");
      setName("");
      fetchData();
    } catch {
      toast.error("Could not create alert rule");
    }
  };

  const updateRuleStatus = async (id: number, status: string) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/alerts/rules/${id}`, {
        method: "PATCH",
        headers,
        body: JSON.stringify({ status }),
      });
      if (!res.ok) throw new Error();
      toast.success(`Rule updated to ${status}`);
      fetchData();
    } catch {
      toast.error("Failed to update rule status");
    }
  };

  const acknowledgeEvent = async (id: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/alerts/events/${id}/acknowledge`, {
        method: "POST",
        headers,
      });
      if (!res.ok) throw new Error();
      toast.success("Alert acknowledged");
      fetchData();
    } catch {
      toast.error("Failed to acknowledge alert");
    }
  };

  const handleEvaluateRule = async () => {
    if (!evalRule) return;
    setEvaluating(true);
    try {
      const body: Record<string, unknown> = {};
      if (evalObserved.trim() !== "") {
        body.observed_value = Number(evalObserved);
      }
      const res = await fetch(`${API_BASE_URL}/api/alerts/rules/${evalRule.id}/evaluate?preview=${evalPreview}`, {
        method: "POST",
        headers,
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error();
      const data = await res.json();
      const status = data?.run?.status || "evaluated";
      const errorMessage: string | undefined = data?.run?.error_message || undefined;
      const label = `Evaluation ${evalPreview ? "(preview) " : ""}completed: ${status}`;
      if (errorMessage) {
        toast.error(label, { description: errorMessage });
      } else {
        toast.success(label);
      }
      setEvalRule(null);
      setEvalObserved("");
      fetchData();
    } catch {
      toast.error("Failed to evaluate alert rule");
    } finally {
      setEvaluating(false);
    }
  };

  const markFalsePositive = async (id: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/alerts/events/${id}/feedback`, {
        method: "POST",
        headers,
        body: JSON.stringify({ is_false_positive: true, comment: "Marked from Alerts UI" }),
      });
      if (!res.ok) throw new Error();
      toast.success("False-positive feedback recorded");
    } catch {
      toast.error("Failed to submit feedback");
    }
  };

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <Bell className="w-6 h-6 text-indigo-500" />
            KPI Alerts & Anomaly Investigation
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Define deterministic threshold and seasonal anomaly rules over approved metrics.
          </p>
        </div>
      </div>

      <form onSubmit={handleCreateRule} className="grid grid-cols-1 md:grid-cols-6 gap-3 p-4 rounded-xl border bg-card">
        <input
          aria-label="Alert rule name"
          className="md:col-span-2 px-3 py-2 rounded-lg border bg-background text-sm"
          placeholder="Alert rule name (e.g. Revenue Drop)"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <select
          aria-label="Alert rule type"
          className="px-3 py-2 rounded-lg border bg-background text-sm"
          value={ruleType}
          onChange={(e) => setRuleType(e.target.value as "threshold" | "anomaly")}
        >
          <option value="threshold">Threshold</option>
          <option value="anomaly">Seasonal Anomaly</option>
        </select>
        {ruleType === "threshold" ? (
          <>
            <select
              aria-label="Threshold comparison operator"
              className="px-3 py-2 rounded-lg border bg-background text-sm"
              value={comparisonOp}
              onChange={(e) => setComparisonOp(e.target.value)}
            >
              <option value="gt">&gt; Greater than</option>
              <option value="lt">&lt; Less than</option>
              <option value="gte">&gt;= At least</option>
              <option value="lte">&lt;= At most</option>
            </select>
            <input
              type="number"
              step="any"
              aria-label="Threshold value"
              className="px-3 py-2 rounded-lg border bg-background text-sm"
              value={thresholdValue}
              onChange={(e) => setThresholdValue(e.target.value)}
              placeholder="Threshold"
            />
          </>
        ) : (
          <select
            aria-label="Anomaly detection cadence"
            className="md:col-span-2 px-3 py-2 rounded-lg border bg-background text-sm"
            value={cadence}
            onChange={(e) => setCadence(e.target.value)}
          >
            <option value="hourly">Hourly</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
          </select>
        )}
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700"
        >
          <Plus className="w-4 h-4" /> Create Rule
        </button>
      </form>

      {loading ? (
        <div className="text-sm text-muted-foreground">Loading alert rules and events...</div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="space-y-3">
            <h2 className="text-lg font-semibold">Alert Rules ({rules.length})</h2>
            {rules.length === 0 ? (
              <div className="p-4 rounded-xl border text-sm text-muted-foreground">No alert rules configured yet.</div>
            ) : (
              rules.map((r) => (
                <div key={r.id} className="p-4 rounded-xl border bg-card flex items-center justify-between gap-3">
                  <div>
                    <div className="font-medium">{r.name}</div>
                    <div className="text-xs text-muted-foreground">
                      {r.rule_type} · {r.cadence} · status: <span className="font-semibold">{r.status}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => {
                        setEvalRule(r);
                        setEvalObserved("");
                        setEvalPreview(true);
                      }}
                      title="Evaluate"
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs rounded-lg border hover:bg-muted"
                    >
                      <Activity className="w-3.5 h-3.5 text-indigo-600" /> Evaluate
                    </button>
                    <button
                      onClick={() => updateRuleStatus(r.id, "active")}
                      title="Activate"
                      className="p-1.5 rounded-lg border hover:bg-muted"
                    >
                      <Play className="w-4 h-4 text-emerald-600" />
                    </button>
                    <button
                      onClick={() => updateRuleStatus(r.id, "paused")}
                      title="Pause"
                      className="p-1.5 rounded-lg border hover:bg-muted"
                    >
                      <Pause className="w-4 h-4 text-amber-600" />
                    </button>
                    <button
                      onClick={() => updateRuleStatus(r.id, "muted")}
                      title="Mute"
                      className="p-1.5 rounded-lg border hover:bg-muted"
                    >
                      <VolumeX className="w-4 h-4 text-slate-500" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="space-y-3">
            <h2 className="text-lg font-semibold">Recent Alert Events ({events.length})</h2>
            {events.length === 0 ? (
              <div className="p-4 rounded-xl border text-sm text-muted-foreground">No alert events triggered yet.</div>
            ) : (
              events.map((ev) => (
                <div key={ev.id} className="p-4 rounded-xl border bg-card space-y-2">
                  <div className="flex items-center justify-between">
                    <div className="font-medium flex items-center gap-1.5">
                      <AlertTriangle className="w-4 h-4 text-amber-500" />
                      {ev.title}
                    </div>
                    <span className="text-xs px-2 py-0.5 rounded-full border">{ev.status}</span>
                  </div>
                  <p className="text-xs text-muted-foreground">{ev.summary}</p>
                  {ev.contributors_json && ev.contributors_json.length > 0 && (
                    <div className="rounded-lg bg-muted/40 p-2 space-y-1">
                      <div className="text-[11px] font-medium text-muted-foreground">Top Contributing Segments</div>
                      <div className="flex flex-wrap gap-1.5">
                        {ev.contributors_json.map((c, idx) => (
                          <span key={idx} className="text-[11px] px-2 py-0.5 rounded border bg-background">
                            {c.segment}: {c.current_value ?? "—"} vs {c.baseline_value ?? "—"} ({c.delta >= 0 ? "+" : ""}{c.delta}{c.pct_change !== undefined ? `, ${c.pct_change}%` : ""})
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                  <div className="flex items-center gap-2 pt-1">
                    {ev.status === "open" && (
                      <button
                        onClick={() => acknowledgeEvent(ev.id)}
                        className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-md border hover:bg-muted"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> Acknowledge
                      </button>
                    )}
                    <button
                      onClick={() => markFalsePositive(ev.id)}
                      className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-md border hover:bg-muted"
                    >
                      <ThumbsDown className="w-3.5 h-3.5 text-rose-500" /> False Positive
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {evalRule && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
          <div className="bg-background border rounded-xl max-w-md w-full p-5 space-y-4">
            <h3 className="text-lg font-semibold">Evaluate Rule: {evalRule.name}</h3>
            <p className="text-xs text-muted-foreground">
              Leave Observed Value blank to evaluate against the linked live metric, or enter a value to test.
            </p>
            <input
              type="number"
              step="any"
              placeholder="Observed value (optional)"
              value={evalObserved}
              onChange={(e) => setEvalObserved(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border bg-background text-sm"
            />
            <label className="flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={evalPreview}
                onChange={(e) => setEvalPreview(e.target.checked)}
              />
              Preview only (do not emit alert event)
            </label>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setEvalRule(null)}
                className="px-3 py-1.5 text-sm border rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={handleEvaluateRule}
                disabled={evaluating}
                className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
              >
                {evaluating ? "Evaluating..." : "Run Evaluation"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
