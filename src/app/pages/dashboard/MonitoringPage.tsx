import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Gauge } from "lucide-react";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { DATA_GOVERNANCE_TABS, PageHeader, PageShell, PageSubNav } from "../../components/shell/PageShell";

interface DriftEvent {
  id: number;
  connection_id: number;
  snapshot_id: number;
  event_type: string;
  severity: "info" | "warning" | "breaking";
  target_table: string;
  target_column?: string | null;
  summary: string;
  measurements_json: Record<string, unknown>;
  status: "open" | "acknowledged" | "repaired" | "dismissed";
  repair_mapping_json?: Record<string, unknown> | null;
  created_at: string;
}

interface SourceDependency {
  id: number;
  connection_id: number;
  dependent_type: string;
  dependent_id: number;
  dependent_name: string;
  table_name: string;
  column_name?: string | null;
  health_status: "healthy" | "stale" | "invalid";
  status_reason?: string | null;
}

interface DatabaseConnection {
  id: number;
  name: string;
  db_type: string;
}

interface QualityRule {
  id: number;
  connection_id: number;
  table_name: string;
  column_name: string | null;
  rule_type: string;
  threshold: number | null;
  is_enabled: boolean;
}

interface SchemaSnapshot {
  id: number;
  connection_id: number;
  version: number;
  schema_hash: string;
  table_count: number;
  collected_at: string | null;
}

export function MonitoringPage() {
  const [connections, setConnections] = useState<DatabaseConnection[]>([]);
  const [selectedConnId, setSelectedConnId] = useState<number | "">("");
  const [scanning, setScanning] = useState(false);
  const [events, setEvents] = useState<DriftEvent[]>([]);
  const [deps, setDeps] = useState<SourceDependency[]>([]);
  const [qualityRules, setQualityRules] = useState<QualityRule[]>([]);
  const [snapshots, setSnapshots] = useState<SchemaSnapshot[]>([]);
  const [severityFilter, setSeverityFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [repairEvent, setRepairEvent] = useState<DriftEvent | null>(null);
  const [newColumnName, setNewColumnName] = useState("");
  const [previewData, setPreviewData] = useState<{ affected_dependents: Array<{ id: number; dependent_name: string; dependent_type: string; current_health: string }> } | null>(null);

  const token = localStorage.getItem("token");

  const fetchSnapshots = async (connId: number | "") => {
    if (connId === "") {
      setSnapshots([]);
      return;
    }
    try {
      const res = await fetch(`${API_BASE_URL}/api/monitoring/databases/${connId}/snapshots`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setSnapshots(await res.json());
      } else {
        setSnapshots([]);
      }
    } catch {
      setSnapshots([]);
    }
  };

  const fetchData = async () => {
    setLoading(true);
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const evUrl = severityFilter
        ? `${API_BASE_URL}/api/monitoring/events?severity=${encodeURIComponent(severityFilter)}`
        : `${API_BASE_URL}/api/monitoring/events`;
      const [evRes, depRes, qrRes] = await Promise.all([
        fetch(evUrl, { headers }),
        fetch(`${API_BASE_URL}/api/monitoring/dependencies`, { headers }),
        fetch(`${API_BASE_URL}/api/monitoring/rules`, { headers }),
      ]);
      if (evRes.ok) setEvents(await evRes.json());
      if (depRes.ok) setDeps(await depRes.json());
      if (qrRes.ok) setQualityRules(await qrRes.json());
      await fetchSnapshots(selectedConnId);
    } catch {
      toast.error("Failed to load monitoring data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetch(`${API_BASE_URL}/api/databases`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : []))
      .then((list: DatabaseConnection[]) => {
        setConnections(list);
        if (list.length > 0) setSelectedConnId((prev) => (prev === "" ? list[0].id : prev));
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    fetchData();
  }, [severityFilter]);

  useEffect(() => {
    fetchSnapshots(selectedConnId);
  }, [selectedConnId]);

  const handleScanNow = async () => {
    if (selectedConnId === "") {
      toast.error("Select a database connection first");
      return;
    }
    setScanning(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/monitoring/databases/${selectedConnId}/scan`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({}),
      });
      if (res.ok) {
        const data = await res.json();
        toast.success(`Scan complete: ${data.events_detected ?? 0} drift event(s) detected`);
        fetchData();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Schema scan failed");
      }
    } catch {
      toast.error("Schema scan failed");
    } finally {
      setScanning(false);
    }
  };

  const handleAcknowledge = async (eventId: number) => {
    const res = await fetch(`${API_BASE_URL}/api/monitoring/events/${eventId}/acknowledge`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      toast.success("Event acknowledged");
      fetchData();
    } else {
      toast.error("Failed to acknowledge event");
    }
  };

  const handlePreviewRepair = async () => {
    if (!repairEvent || !newColumnName.trim()) return;
    const res = await fetch(`${API_BASE_URL}/api/monitoring/events/${repairEvent.id}/repair/preview`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ new_column_name: newColumnName.trim() }),
    });
    if (res.ok) {
      setPreviewData(await res.json());
    } else {
      toast.error("Failed to preview repair");
    }
  };

  const handleApplyRepair = async () => {
    if (!repairEvent || !newColumnName.trim()) return;
    const res = await fetch(`${API_BASE_URL}/api/monitoring/events/${repairEvent.id}/repair`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ new_column_name: newColumnName.trim() }),
    });
    if (res.ok) {
      toast.success("Mapping repaired; run revalidation to mark dependents healthy");
      setRepairEvent(null);
      setNewColumnName("");
      setPreviewData(null);
      fetchData();
    } else {
      toast.error("Failed to apply repair");
    }
  };

  const handleRevalidate = async (connectionId: number) => {
    const res = await fetch(`${API_BASE_URL}/api/monitoring/databases/${connectionId}/revalidate`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      const data = await res.json();
      toast.success(`Revalidated: ${data.healthy_count} healthy, ${data.invalid_count} invalid`);
      fetchData();
    } else {
      toast.error("Revalidation failed");
    }
  };

  const severityBadge = (sev: string) => {
    if (sev === "breaking") return "bg-red-100 text-red-800 border-red-200";
    if (sev === "warning") return "bg-amber-100 text-amber-800 border-amber-200";
    return "bg-blue-100 text-blue-800 border-blue-200";
  };

  const healthBadge = (h: string) => {
    if (h === "invalid") return "bg-red-100 text-red-800";
    if (h === "stale") return "bg-amber-100 text-amber-800";
    return "bg-emerald-100 text-emerald-800";
  };

  return (
    <PageShell className="max-w-6xl">
      <PageHeader
        title="Schema & Data-Quality Monitoring"
        subtitle="Track schema drift, freshness gaps, null spikes, and repair affected metrics or analyses."
        icon={<Gauge className="w-5 h-5" />}
        subNav={<PageSubNav items={DATA_GOVERNANCE_TABS} label="Data Governance navigation" />}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Select connection"
              value={selectedConnId}
              onChange={(e) => setSelectedConnId(e.target.value ? Number(e.target.value) : "")}
              className="ds-select border rounded-md px-3 py-1.5 text-sm h-9"
            >
              <option value="">Select connection...</option>
              {connections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.db_type})
                </option>
              ))}
            </select>
            <Button
              type="button"
              size="sm"
              onClick={handleScanNow}
              disabled={scanning || selectedConnId === ""}
            >
              {scanning ? "Scanning..." : "Scan Now"}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => selectedConnId !== "" && handleRevalidate(selectedConnId)}
              disabled={selectedConnId === ""}
            >
              Revalidate Connection
            </Button>
            <select
              aria-label="Filter by severity"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              className="ds-select border rounded-md px-3 py-1.5 text-sm h-9"
            >
              <option value="">All severities</option>
              <option value="breaking">Breaking</option>
              <option value="warning">Warning</option>
              <option value="info">Info</option>
            </select>
            <Button type="button" variant="outline" size="sm" onClick={fetchData}>
              Refresh
            </Button>
          </div>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-3">
          <h2 className="text-lg font-medium">Drift &amp; Quality Events</h2>
          {loading ? (
            <p className="text-sm text-muted-foreground">Loading events...</p>
          ) : events.length === 0 ? (
            <div className="border rounded-lg p-6 text-sm text-muted-foreground">
              No drift or quality events recorded yet.
            </div>
          ) : (
            events.map((ev) => (
              <div key={ev.id} className="border rounded-lg p-4 space-y-2 bg-card">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className={`text-xs px-2 py-0.5 rounded border font-medium ${severityBadge(ev.severity)}`}>
                      {ev.severity}
                    </span>
                    <span className="text-xs font-mono text-muted-foreground">{ev.event_type}</span>
                    <span className="text-xs px-2 py-0.5 rounded bg-muted">{ev.status}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {ev.status === "open" && (
                      <button
                        onClick={() => handleAcknowledge(ev.id)}
                        className="text-xs px-2 py-1 border rounded hover:bg-muted"
                      >
                        Acknowledge
                      </button>
                    )}
                    {ev.target_column && ev.status !== "repaired" && (
                      <button
                        onClick={() => {
                          setRepairEvent(ev);
                          setNewColumnName("");
                          setPreviewData(null);
                        }}
                        className="text-xs px-2 py-1 bg-primary text-primary-foreground rounded"
                      >
                        Repair Mapping
                      </button>
                    )}
                  </div>
                </div>
                <p className="text-sm">{ev.summary}</p>
                <p className="text-xs text-muted-foreground">
                  Table: <span className="font-mono">{ev.target_table}</span>
                  {ev.target_column ? (
                    <>
                      {" · "}Column: <span className="font-mono">{ev.target_column}</span>
                    </>
                  ) : null}
                </p>
              </div>
            ))
          )}
        </div>

        <div className="space-y-3">
          <h2 className="text-lg font-medium">Dependent Definitions</h2>
          {deps.length === 0 ? (
            <div className="border rounded-lg p-6 text-sm text-muted-foreground">
              No tracked dependencies yet.
            </div>
          ) : (
            deps.map((d) => (
              <div key={d.id} className="border rounded-lg p-3 space-y-1.5 bg-card">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium">{d.dependent_name}</span>
                  <span className={`text-xs px-2 py-0.5 rounded font-medium ${healthBadge(d.health_status)}`}>
                    {d.health_status}
                  </span>
                </div>
                <p className="text-xs text-muted-foreground">
                  {d.dependent_type} · <span className="font-mono">{d.table_name}{d.column_name ? `.${d.column_name}` : ""}</span>
                </p>
                {d.status_reason && <p className="text-xs text-amber-700">{d.status_reason}</p>}
                {d.health_status !== "healthy" && (
                  <button
                    onClick={() => handleRevalidate(d.connection_id)}
                    className="text-xs px-2 py-1 border rounded hover:bg-muted mt-1"
                  >
                    Revalidate Connection
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-medium text-foreground">Schema Snapshots</h2>
            <span className="text-xs px-2 py-0.5 rounded bg-muted text-muted-foreground">
              {snapshots.length}
            </span>
          </div>
          {snapshots.length === 0 ? (
            <div className="border border-border rounded-lg p-6 text-sm text-muted-foreground bg-card">
              No schema snapshots collected for the selected connection yet.
            </div>
          ) : (
            <div className="space-y-2">
              {snapshots.map((snap) => (
                <div key={snap.id} className="border border-border rounded-lg p-3 bg-card flex items-center justify-between gap-3">
                  <div className="space-y-0.5 min-w-0">
                    <div className="text-sm font-medium text-foreground">
                      Snapshot v{snap.version}
                    </div>
                    <div className="text-xs text-muted-foreground font-mono truncate">
                      {snap.table_count} table(s) · {snap.schema_hash.slice(0, 12)}
                    </div>
                  </div>
                  <div className="text-xs text-muted-foreground shrink-0">
                    {snap.collected_at ? snap.collected_at.split("T")[0] : "—"}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-medium text-foreground">Data Quality Rules</h2>
            <span className="text-xs px-2 py-0.5 rounded bg-muted text-muted-foreground">
              {qualityRules.length}
            </span>
          </div>
          {qualityRules.length === 0 ? (
            <div className="border border-border rounded-lg p-6 text-sm text-muted-foreground bg-card">
              No data quality rules configured yet.
            </div>
          ) : (
            <div className="space-y-2">
              {qualityRules.map((rule) => (
                <div key={rule.id} className="border border-border rounded-lg p-3 bg-card flex items-center justify-between gap-3">
                  <div className="space-y-0.5 min-w-0">
                    <div className="text-sm font-medium text-foreground font-mono truncate">
                      {rule.table_name}{rule.column_name ? `.${rule.column_name}` : ""}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {rule.rule_type}
                      {rule.threshold !== null ? ` · threshold ${rule.threshold}` : ""}
                    </div>
                  </div>
                  <span
                    className={`text-xs px-2 py-0.5 rounded border font-medium shrink-0 ${
                      rule.is_enabled
                        ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                        : "bg-muted text-muted-foreground border-border"
                    }`}
                  >
                    {rule.is_enabled ? "enabled" : "disabled"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {repairEvent && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
          <div className="bg-background border rounded-lg max-w-md w-full p-5 space-y-4">
            <h3 className="text-lg font-semibold">Repair Column Mapping</h3>
            <p className="text-sm text-muted-foreground">
              Replace <span className="font-mono">{repairEvent.target_table}.{repairEvent.target_column}</span> with a verified column name.
            </p>
            <input
              type="text"
              placeholder="New column name"
              value={newColumnName}
              onChange={(e) => setNewColumnName(e.target.value)}
              className="w-full border rounded-md px-3 py-2 text-sm"
            />
            {previewData && (
              <div className="border rounded p-3 text-xs space-y-1 bg-muted/40">
                <p className="font-medium">Affected dependents ({previewData.affected_dependents.length}):</p>
                {previewData.affected_dependents.map((d) => (
                  <div key={d.id}>
                    {d.dependent_name} ({d.dependent_type}) — {d.current_health}
                  </div>
                ))}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setRepairEvent(null)}
                className="px-3 py-1.5 text-sm border rounded-md"
              >
                Cancel
              </button>
              <button
                onClick={handlePreviewRepair}
                className="px-3 py-1.5 text-sm border rounded-md"
              >
                Preview Impact
              </button>
              <button
                onClick={handleApplyRepair}
                className="px-3 py-1.5 text-sm bg-primary text-primary-foreground rounded-md"
              >
                Apply Repair
              </button>
            </div>
          </div>
        </div>
      )}
    </PageShell>
  );
}
