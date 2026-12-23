import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, Play, Plus, Trash2 } from "lucide-react";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Badge } from "../../components/ui/badge";

interface DatasetOpt {
  id: number;
  name: string;
  is_frozen: boolean;
}

interface PromptOpt {
  id: number;
  name: string;
  version_tag: string;
}

interface CandidateDraft {
  provider: string;
  model: string;
  key_source: "system" | "own";
}

interface MatrixCandidateResult {
  provider: string;
  model: string;
  key_source: string;
  status: string;
  cost_usd?: number;
  metrics?: {
    sql_execution_accuracy?: number;
    faithfulness?: number;
    abstention_accuracy?: number;
    p95_latency_ms?: number;
  };
  delta?: {
    sql_execution_accuracy?: number | null;
    estimated_cost_usd?: number | null;
  };
  error?: string | null;
}

interface MatrixRunRow {
  id: number;
  name: string;
  status: string;
  candidates_json?: MatrixCandidateResult[];
}

function authHeaders() {
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${localStorage.getItem("token") || ""}`,
  };
}

function fmtPct(v?: number | null): string {
  if (v === undefined || v === null) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

export function FeedbackMatrixPanel({
  datasets,
  prompts,
}: {
  datasets: DatasetOpt[];
  prompts: PromptOpt[];
}) {
  const [runs, setRuns] = useState<MatrixRunRow[]>([]);
  const [name, setName] = useState("BYOK Model-Swap Run");
  const [datasetId, setDatasetId] = useState<number>(datasets[0]?.id ?? 0);
  const [promptId, setPromptId] = useState<number>(prompts[0]?.id ?? 0);
  const [candidates, setCandidates] = useState<CandidateDraft[]>([
    { provider: "gemini", model: "gemini-2.5-flash", key_source: "system" },
    { provider: "groq", model: "llama-3.3-70b", key_source: "own" },
  ]);
  const [running, setRunning] = useState(false);

  const loadRuns = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/evaluations/matrix-runs`, {
        headers: authHeaders(),
      });
      if (res.ok) setRuns(await res.json());
    } catch {
      toast.error("Failed to load evaluation matrix runs");
    }
  }, []);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  useEffect(() => {
    if (!datasetId && datasets[0]?.id) setDatasetId(datasets[0].id);
  }, [datasetId, datasets]);

  useEffect(() => {
    if (!promptId && prompts[0]?.id) setPromptId(prompts[0].id);
  }, [promptId, prompts]);

  const handleRunMatrix = async () => {
    if (!datasetId || !promptId || candidates.length < 2) {
      toast.error("Select a dataset, prompt version, and 2-4 candidates");
      return;
    }
    setRunning(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/evaluations/matrix-runs`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
          dataset_id: datasetId,
          prompt_version_id: promptId,
          name: name.trim() || "BYOK Model-Swap Run",
          candidates,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Matrix run failed");
        return;
      }
      setRuns((prev) => [data, ...prev]);
      toast.success("Model-swap matrix run completed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-5" data-testid="byok-matrix-panel">
      <Card className="border-border bg-card shadow-xs">
        <CardHeader className="pb-3">
          <CardTitle className="text-base font-semibold">BYOK Model-Swap Matrix</CardTitle>
          <CardDescription className="text-xs">
            Compare 2–4 system or BYOK models side-by-side on SQL EX, faithfulness, latency, and cost.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 md:grid-cols-3">
            <Input
              aria-label="Matrix run name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Run label"
            />
            <select
              aria-label="Evaluation dataset"
              className="ds-select rounded-lg border px-3 py-2 text-xs"
              value={datasetId}
              onChange={(e) => setDatasetId(Number(e.target.value))}
            >
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Prompt version"
              className="ds-select rounded-lg border px-3 py-2 text-xs"
              value={promptId}
              onChange={(e) => setPromptId(Number(e.target.value))}
            >
              {prompts.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.version_tag})
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-2">
            {candidates.map((cand, idx) => (
              <div key={idx} className="grid gap-2 md:grid-cols-4 items-center">
                <Input
                  value={cand.provider}
                  onChange={(e) =>
                    setCandidates((prev) =>
                      prev.map((c, i) => (i === idx ? { ...c, provider: e.target.value } : c))
                    )
                  }
                  placeholder="Provider"
                />
                <Input
                  value={cand.model}
                  onChange={(e) =>
                    setCandidates((prev) =>
                      prev.map((c, i) => (i === idx ? { ...c, model: e.target.value } : c))
                    )
                  }
                  placeholder="Model"
                />
                <select
                  className="ds-select rounded-lg border px-3 py-2 text-xs"
                  value={cand.key_source}
                  onChange={(e) =>
                    setCandidates((prev) =>
                      prev.map((c, i) =>
                        i === idx ? { ...c, key_source: e.target.value as "system" | "own" } : c
                      )
                    )
                  }
                >
                  <option value="system">System key</option>
                  <option value="own">BYOK key</option>
                </select>
                <div className="flex justify-end">
                  {candidates.length > 2 && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setCandidates((prev) => prev.filter((_, i) => i !== idx))}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-2">
            {candidates.length < 4 && (
              <Button
                variant="outline"
                size="sm"
                onClick={() =>
                  setCandidates((prev) => [
                    ...prev,
                    { provider: "openai", model: "gpt-4o-mini", key_source: "own" },
                  ])
                }
              >
                <Plus className="mr-1 h-3.5 w-3.5" /> Add candidate
              </Button>
            )}
            <Button size="sm" onClick={handleRunMatrix} disabled={running}>
              <Play className="mr-1.5 h-3.5 w-3.5" /> Run matrix
            </Button>
          </div>
        </CardContent>
      </Card>

      {runs.map((run) => (
        <Card key={run.id} className="border-border bg-card shadow-xs">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm font-semibold">{run.name}</CardTitle>
              <Badge variant="secondary">{run.status}</Badge>
            </div>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted-foreground">
                  <th className="py-2 pr-3">Model</th>
                  <th className="py-2 pr-3">Key</th>
                  <th className="py-2 pr-3">SQL EX</th>
                  <th className="py-2 pr-3">EX Delta</th>
                  <th className="py-2 pr-3">Faithfulness</th>
                  <th className="py-2 pr-3">P95 ms</th>
                  <th className="py-2 pr-3">Cost USD</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {(run.candidates_json || []).map((c, i) => {
                  const exDelta = c.delta?.sql_execution_accuracy ?? null;
                  const regressed = exDelta !== null && exDelta < -0.0001;
                  return (
                    <tr key={i} className="border-b border-border/60 last:border-0">
                      <td className="py-2 pr-3 font-medium">{c.model}</td>
                      <td className="py-2 pr-3 text-muted-foreground">{c.key_source}</td>
                      <td className="py-2 pr-3">{fmtPct(c.metrics?.sql_execution_accuracy)}</td>
                      <td className="py-2 pr-3">{fmtPct(exDelta)}</td>
                      <td className="py-2 pr-3">{fmtPct(c.metrics?.faithfulness)}</td>
                      <td className="py-2 pr-3">{c.metrics?.p95_latency_ms ?? "—"}</td>
                      <td className="py-2 pr-3">${(c.cost_usd ?? 0).toFixed(4)}</td>
                      <td className="py-2">
                        {c.status === "failed" ? (
                          <Badge variant="destructive">Failed</Badge>
                        ) : regressed ? (
                          <Badge variant="destructive" className="gap-1">
                            <AlertTriangle className="h-3 w-3" /> Regression
                          </Badge>
                        ) : (
                          <Badge className="gap-1">
                            <CheckCircle2 className="h-3 w-3" /> OK
                          </Badge>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
