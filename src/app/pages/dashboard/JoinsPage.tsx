import { useEffect, useState } from "react";
import { toast } from "sonner";
import { GitMerge } from "lucide-react";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { DATA_GOVERNANCE_TABS, PageHeader, PageShell, PageSubNav } from "../../components/shell/PageShell";

interface DatabaseConnection {
  id: number;
  name: string;
  db_type: string;
}

interface ApprovedJoin {
  id: number;
  connection_id: number;
  source_table: string;
  target_table: string;
  source_columns: string[];
  target_columns: string[];
  direction: string;
  cardinality?: string | null;
  status: "pending_review" | "approved" | "deprecated" | "rejected";
  source_kind?: string;
  description?: string | null;
}

interface ResolveStep {
  join_id: number;
  version?: number;
  left_table: string;
  left_columns: string[];
  right_table: string;
  right_columns: string[];
  cardinality?: string;
}

interface ResolvePathResult {
  status: "resolved" | "clarification_required" | "not_found";
  steps?: ResolveStep[];
  candidate_paths?: Array<Array<{ join_id?: number; source_table?: string; target_table?: string; left_table?: string; right_table?: string }>>;
  detail?: string;
}

export function JoinsPage() {
  const [connections, setConnections] = useState<DatabaseConnection[]>([]);
  const [selectedConnId, setSelectedConnId] = useState<number | "">("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [joins, setJoins] = useState<ApprovedJoin[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);

  // Create join form
  const [showCreate, setShowCreate] = useState(false);
  const [sourceTable, setSourceTable] = useState("");
  const [targetTable, setTargetTable] = useState("");
  const [sourceCols, setSourceCols] = useState("");
  const [targetCols, setTargetCols] = useState("");
  const [joinType, setJoinType] = useState("inner");
  const [description, setDescription] = useState("");

  // Path resolver
  const [pathSource, setPathSource] = useState("");
  const [pathTarget, setPathTarget] = useState("");
  const [resolvedResult, setResolvedResult] = useState<ResolvePathResult | null>(null);
  const [resolving, setResolving] = useState(false);

  const token = localStorage.getItem("token");
  const headers = {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
  };

  const fetchConnections = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/databases`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data: DatabaseConnection[] = await res.json();
        setConnections(data);
        if (data.length > 0 && selectedConnId === "") {
          setSelectedConnId(data[0].id);
        }
      }
    } catch {
      toast.error("Failed to load database connections");
    }
  };

  const fetchJoins = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (selectedConnId !== "") params.set("connection_id", String(selectedConnId));
      if (statusFilter) params.set("status", statusFilter);
      const qs = params.toString();
      const res = await fetch(`${API_BASE_URL}/api/joins${qs ? `?${qs}` : ""}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setJoins(await res.json());
      } else {
        toast.error("Failed to load governed joins");
      }
    } catch {
      toast.error("Failed to load governed joins");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchConnections();
  }, []);

  useEffect(() => {
    fetchJoins();
  }, [selectedConnId, statusFilter]);

  const handleSyncFromCatalog = async () => {
    if (selectedConnId === "") {
      toast.error("Select a database connection first");
      return;
    }
    setSyncing(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/joins/sync/${selectedConnId}`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        toast.success(`Synced ${data.synced_count ?? data.created ?? 0} new joins`);
        fetchJoins();
      } else {
        toast.error("Failed to sync joins from catalog");
      }
    } catch {
      toast.error("Failed to sync joins from catalog");
    } finally {
      setSyncing(false);
    }
  };

  const handleCreateJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedConnId === "") {
      toast.error("Select a database connection first");
      return;
    }
    try {
      const res = await fetch(`${API_BASE_URL}/api/joins`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          connection_id: selectedConnId,
          source_table: sourceTable.trim(),
          target_table: targetTable.trim(),
          source_columns: sourceCols.split(",").map((s) => s.trim()).filter(Boolean),
          target_columns: targetCols.split(",").map((s) => s.trim()).filter(Boolean),
          direction: joinType,
          description: description.trim() || undefined,
        }),
      });
      if (res.ok) {
        toast.success("Governed join created");
        setShowCreate(false);
        setSourceTable("");
        setTargetTable("");
        setSourceCols("");
        setTargetCols("");
        setDescription("");
        fetchJoins();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to create join");
      }
    } catch {
      toast.error("Failed to create join");
    }
  };

  const handleReviewJoin = async (joinId: number, status: "approved" | "deprecated") => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/joins/${joinId}/review`, {
        method: "POST",
        headers,
        body: JSON.stringify({ status }),
      });
      if (res.ok) {
        toast.success(`Join ${status}`);
        fetchJoins();
      } else {
        toast.error("Failed to update join status");
      }
    } catch {
      toast.error("Failed to update join status");
    }
  };

  const handleResolvePath = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedConnId === "") {
      toast.error("Select a database connection first");
      return;
    }
    setResolving(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/joins/resolve-path`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          connection_id: selectedConnId,
          source_table: pathSource.trim(),
          target_table: pathTarget.trim(),
        }),
      });
      if (res.ok) {
        const data = await res.json();
        setResolvedResult(data);
      } else {
        const err = await res.json().catch(() => ({}));
        setResolvedResult({ status: "not_found", detail: err.detail || "No approved join path found between those tables." });
        toast.error(err.detail || "Failed to resolve join path");
      }
    } catch {
      toast.error("Failed to resolve join path");
    } finally {
      setResolving(false);
    }
  };

  const statusBadge = (status: string) => {
    if (status === "approved") return "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300";
    if (status === "deprecated") return "bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300";
    return "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300";
  };

  return (
    <PageShell className="max-w-6xl">
      <PageHeader
        title="Governed Joins"
        subtitle="Manage approved cross-table join paths and resolve multi-hop relationships."
        icon={<GitMerge className="w-5 h-5" />}
        subNav={<PageSubNav items={DATA_GOVERNANCE_TABS} label="Data Governance navigation" />}
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleSyncFromCatalog}
              disabled={syncing || selectedConnId === ""}
            >
              {syncing ? "Syncing..." : "Sync from Catalog"}
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => setShowCreate((v) => !v)}
            >
              {showCreate ? "Cancel" : "New Join"}
            </Button>
          </div>
        }
      />

      {/* Filters */}
      <div className="flex flex-wrap gap-3 items-center">
        <select
          value={selectedConnId}
          onChange={(e) => setSelectedConnId(e.target.value ? Number(e.target.value) : "")}
          className="px-3 py-2 text-sm rounded-md border bg-background"
        >
          <option value="">All Connections</option>
          {connections.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.db_type})
            </option>
          ))}
        </select>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-2 text-sm rounded-md border bg-background"
        >
          <option value="">All Statuses</option>
          <option value="pending_review">Pending</option>
          <option value="approved">Approved</option>
          <option value="deprecated">Deprecated</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      {/* Create Join Form */}
      {showCreate && (
        <form onSubmit={handleCreateJoin} className="p-4 rounded-lg border bg-card space-y-4">
          <h2 className="text-base font-medium">Create Governed Join</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <input
              required
              placeholder="Source table (e.g. orders)"
              value={sourceTable}
              onChange={(e) => setSourceTable(e.target.value)}
              className="px-3 py-2 text-sm rounded-md border bg-background"
            />
            <input
              required
              placeholder="Target table (e.g. customers)"
              value={targetTable}
              onChange={(e) => setTargetTable(e.target.value)}
              className="px-3 py-2 text-sm rounded-md border bg-background"
            />
            <input
              required
              placeholder="Source columns (comma-separated, e.g. customer_id)"
              value={sourceCols}
              onChange={(e) => setSourceCols(e.target.value)}
              className="px-3 py-2 text-sm rounded-md border bg-background"
            />
            <input
              required
              placeholder="Target columns (comma-separated, e.g. id)"
              value={targetCols}
              onChange={(e) => setTargetCols(e.target.value)}
              className="px-3 py-2 text-sm rounded-md border bg-background"
            />
            <select
              value={joinType}
              onChange={(e) => setJoinType(e.target.value)}
              className="px-3 py-2 text-sm rounded-md border bg-background"
            >
              <option value="inner">INNER JOIN</option>
              <option value="left">LEFT JOIN</option>
            </select>
            <input
              placeholder="Description (optional)"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="px-3 py-2 text-sm rounded-md border bg-background"
            />
          </div>
          <button
            type="submit"
            className="px-4 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground"
          >
            Save Join
          </button>
        </form>
      )}

      {/* Joins Table */}
      <div className="rounded-lg border bg-card overflow-x-auto">
        {loading ? (
          <div className="p-6 text-sm text-muted-foreground">Loading governed joins...</div>
        ) : joins.length === 0 ? (
          <div className="p-6 text-sm text-muted-foreground">
            No governed joins found. Sync from catalog or create one above.
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead className="border-b bg-muted/40 text-left">
              <tr>
                <th className="p-3 font-medium">Source</th>
                <th className="p-3 font-medium">Target</th>
                <th className="p-3 font-medium">Type</th>
                <th className="p-3 font-medium">Status</th>
                <th className="p-3 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {joins.map((j) => (
                <tr key={j.id} className="hover:bg-muted/20">
                  <td className="p-3 font-mono text-xs">
                    {j.source_table} ({j.source_columns.join(", ")})
                  </td>
                  <td className="p-3 font-mono text-xs">
                    {j.target_table} ({j.target_columns.join(", ")})
                  </td>
                  <td className="p-3 uppercase text-xs">{j.direction}</td>
                  <td className="p-3">
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${statusBadge(j.status)}`}>
                      {j.status}
                    </span>
                  </td>
                  <td className="p-3 text-right space-x-2">
                    {j.status !== "approved" && (
                      <button
                        onClick={() => handleReviewJoin(j.id, "approved")}
                        className="px-2.5 py-1 text-xs rounded border hover:bg-emerald-50 dark:hover:bg-emerald-950"
                      >
                        Approve
                      </button>
                    )}
                    {j.status !== "deprecated" && (
                      <button
                        onClick={() => handleReviewJoin(j.id, "deprecated")}
                        className="px-2.5 py-1 text-xs rounded border hover:bg-rose-50 dark:hover:bg-rose-950"
                      >
                        Deprecate
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Path Resolver */}
      <form onSubmit={handleResolvePath} className="p-4 rounded-lg border bg-card space-y-3">
        <h2 className="text-base font-medium">Test Join Path Resolution</h2>
        <div className="flex flex-wrap gap-3">
          <input
            required
            placeholder="From table"
            value={pathSource}
            onChange={(e) => setPathSource(e.target.value)}
            className="px-3 py-2 text-sm rounded-md border bg-background flex-1 min-w-[180px]"
          />
          <input
            required
            placeholder="To table"
            value={pathTarget}
            onChange={(e) => setPathTarget(e.target.value)}
            className="px-3 py-2 text-sm rounded-md border bg-background flex-1 min-w-[180px]"
          />
          <button
            type="submit"
            disabled={resolving || selectedConnId === ""}
            className="px-4 py-2 text-sm font-medium rounded-md border bg-background hover:bg-muted disabled:opacity-50"
          >
            {resolving ? "Resolving..." : "Resolve Path"}
          </button>
        </div>

        {resolvedResult !== null && (
          <div className="pt-2 space-y-2 text-xs">
            {resolvedResult.status === "resolved" && resolvedResult.steps && resolvedResult.steps.length > 0 ? (
              <div className="p-2 rounded bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800 font-mono">
                {resolvedResult.steps.map((s) => `${s.left_table} (${s.left_columns.join(", ")}) -> ${s.right_table} (${s.right_columns.join(", ")})`).join(" | ")}
              </div>
            ) : resolvedResult.status === "clarification_required" && resolvedResult.candidate_paths ? (
              <div className="space-y-1">
                <p className="font-medium text-amber-700 dark:text-amber-300">
                  {resolvedResult.detail || "Multiple join paths found — clarification required:"}
                </p>
                {resolvedResult.candidate_paths.map((cp, idx) => (
                  <div key={idx} className="p-2 rounded bg-muted/40 font-mono">
                    {cp.map((hop) => `${hop.left_table ?? hop.source_table} -> ${hop.right_table ?? hop.target_table}`).join(" | ")}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground">{resolvedResult.detail || "No approved join path found between those tables."}</p>
            )}
          </div>
        )}
      </form>
    </PageShell>
  );
}
