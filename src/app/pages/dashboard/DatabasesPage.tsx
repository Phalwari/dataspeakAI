import { useState, useEffect } from "react";
import { useNavigate, useOutletContext } from "react-router";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import { API_BASE_URL } from "../../config/api";
import { canExecuteQueries, canManageSources, getStoredUser } from "../../utils/permissions";
import { toast } from "sonner";
import { ConfirmActionDialog } from "../../components/ConfirmActionDialog";
import { Plus, CheckCircle, XCircle, Trash2, Database, Table, Search, Loader2, Sparkles, Network } from "lucide-react";
import { Button } from "../../components/ui/button";
import { QueryChatPanel } from "../../components/QueryChatPanel";
import { ShopifyConnectorCard } from "./shopifyConnector";
import { CrmTicketingConnectorsCard } from "./CrmTicketingConnectorsCard";
import { PlanLimitBanner } from "../../components/PlanLimitBanner";
import { DATA_GOVERNANCE_TABS, PageHeader, PageShell, PageSubNav } from "../../components/shell/PageShell";

import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "../../components/ui/dialog";

const databases = [
  {
    id: 1,
    name: "Production DB",
    type: "PostgreSQL",
    host: "prod-db.example.com",
    database: "main_db",
    status: "connected",
    lastSync: "2 minutes ago",
    queries: 12534,
  },
  {
    id: 2,
    name: "Analytics DB",
    type: "MongoDB",
    host: "analytics.example.com",
    database: "analytics",
    status: "connected",
    lastSync: "5 minutes ago",
    queries: 8421,
  },
  {
    id: 3,
    name: "User Data",
    type: "Firebase",
    host: "project-id.firebaseio.com",
    database: "users",
    status: "error",
    lastSync: "1 hour ago",
    queries: 3245,
  },
];

export function DatabasesPage() {
  const navigate = useNavigate();
  const outletCtx = useOutletContext<DashboardOutletContext | undefined>();
  const currentUser = outletCtx?.currentUser ?? getStoredUser();
  const userCanManageSources = canManageSources(currentUser);
  const userCanExecuteQueries = canExecuteQueries(currentUser);
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [databases, setDatabases] = useState<any[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  
  // Form state
  const [name, setName] = useState("");
  const [dbType, setDbType] = useState("postgresql");
  const [host, setHost] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [database, setDatabase] = useState("");
  const [connectionString, setConnectionString] = useState("");
  const [useConnectionString, setUseConnectionString] = useState(false);
  const [maxBytesScannedGb, setMaxBytesScannedGb] = useState("1");
  const [warehouseAuthJson, setWarehouseAuthJson] = useState("");
  const [warehouseAccount, setWarehouseAccount] = useState("");
  const [warehouseName, setWarehouseName] = useState("");
  const [warehouseHttpPath, setWarehouseHttpPath] = useState("");

  const WAREHOUSE_TYPES = [
    { id: "snowflake", label: "Snowflake", desc: "Key-pair / OAuth read-only" },
    { id: "bigquery", label: "BigQuery", desc: "Service account JSON + dry-run cap" },
    { id: "databricks", label: "Databricks SQL", desc: "PAT / OAuth warehouse" },
    { id: "redshift", label: "Amazon Redshift", desc: "IAM / read-only Postgres wire" },
    { id: "clickhouse", label: "ClickHouse", desc: "HTTPS read-only token" },
  ] as const;
  const isWarehouseType = WAREHOUSE_TYPES.some((w) => w.id === dbType);
  
  const [testStatus, setTestStatus] = useState<"idle" | "testing" | "success" | "error">("idle");
  const [testMessage, setTestMessage] = useState("");
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Explorer state
  const [isExplorerOpen, setIsExplorerOpen] = useState(false);
  const [selectedDb, setSelectedDb] = useState<any>(null);
  const [tables, setTables] = useState<string[]>([]);
  const [selectedTable, setSelectedTable] = useState<string | null>(null);
  const [tableData, setTableData] = useState<any[]>([]);
  const [isFetchingTables, setIsFetchingTables] = useState(false);
  const [isFetchingData, setIsFetchingData] = useState(false);
  const [tableStats, setTableStats] = useState<{rows: number, columns: number} | null>(null);
  const [explorerError, setExplorerError] = useState("");
  const [tableSearch, setTableSearch] = useState("");
  const [dbToDelete, setDbToDelete] = useState<any>(null);
  // Databases fed by an active connector (e.g. Shopify): deleting one disconnects the connector too.
  const [connectorDbIds, setConnectorDbIds] = useState<Set<number>>(new Set());
  const [connectorRefreshKey, setConnectorRefreshKey] = useState(0);
  const deletingConnectorDb = Boolean(dbToDelete && connectorDbIds.has(dbToDelete.id));
  const [isDeletingDb, setIsDeletingDb] = useState(false);

  // AI Query Chat Modal State
  const [isQueryModalOpen, setIsQueryModalOpen] = useState(false);
  const [queryDbId, setQueryDbId] = useState<number | undefined>(undefined);

  const openAiQuery = (db?: any) => {
    if (db) {
      setQueryDbId(db.id);
    } else if (databases.length > 0) {
      setQueryDbId(databases[0].id);
    }
    setIsQueryModalOpen(true);
  };


  const fetchDatabases = async () => {
    const token = localStorage.getItem("token");
    if (!token) {
      setIsLoading(false);
      return;
    }

    setFetchError(null);
    try {
      const response = await fetch(`${API_BASE_URL}/api/databases`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        const data = await response.json();
        setDatabases(data);

        // Fetch stats for each database individually without blocking the main list
        data.forEach(async (db: any) => {
          try {
            const statsRes = await fetch(`${API_BASE_URL}/api/databases/${db.id}/stats`, {
              headers: { "Authorization": `Bearer ${token}` }
            });
            if (statsRes.ok) {
              const stats = await statsRes.json();
              setDatabases(currentDbs => 
                currentDbs.map(d => d.id === db.id ? { ...d, stats, status: "connected" } : d)
              );
            }
          } catch (e) {
            console.error(`Failed to fetch stats for DB ${db.id}`, e);
          }
        });
      } else {
        setFetchError("Unable to load database connections. Please try again.");
      }
    } catch (error) {
      console.error("Failed to fetch databases:", error);
      setFetchError("Unable to load database connections. Please try again.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchDatabases();
  }, []);

  const handleTestConnection = async () => {
    setTestStatus("testing");
    setTestMessage("");
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const payload: any = { name, db_type: dbType, host, username, password, database };
      if (useConnectionString || connectionString) {
        payload.connection_string = connectionString;
      }

      const response = await fetch(`${API_BASE_URL}/api/databases/test`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify(payload)
      });

      const data = await response.json();
      if (response.ok) {
        setTestStatus("success");
        setTestMessage("Connection successful!");
      } else {
        setTestStatus("error");
        setTestMessage(data.detail || "Connection failed.");
      }
    } catch (error) {
      setTestStatus("error");
      setTestMessage("An error occurred while testing.");
    }
  };

  const handleAddDatabase = async () => {
    if (isSubmitting) return;
    if (!name.trim()) {
      toast.error("Please enter a connection name");
      return;
    }
    const token = localStorage.getItem("token");
    if (!token) return;

    setIsSubmitting(true);
    try {
      const payload: any = { name: name.trim(), db_type: dbType, host, username, password, database };
      if (useConnectionString || connectionString) {
        payload.connection_string = connectionString;
      }
      if (isWarehouseType) {
        const gbNum = Number(maxBytesScannedGb);
        if (Number.isFinite(gbNum) && gbNum > 0) {
          payload.max_bytes_scanned = Math.round(gbNum * 1024 * 1024 * 1024);
        }
        const auth: Record<string, any> = {};
        if (dbType === "bigquery" && warehouseAuthJson.trim()) {
          try {
            Object.assign(auth, JSON.parse(warehouseAuthJson));
          } catch {
            toast.error("Service Account JSON must be valid JSON");
            setIsSubmitting(false);
            return;
          }
        } else if (dbType === "snowflake") {
          if (warehouseAccount.trim()) auth.account = warehouseAccount.trim();
          if (warehouseName.trim()) auth.warehouse = warehouseName.trim();
          if (warehouseAuthJson.trim()) auth.private_key = warehouseAuthJson.trim();
        } else if (dbType === "databricks") {
          if (warehouseHttpPath.trim()) auth.http_path = warehouseHttpPath.trim();
          if (password) auth.token = password;
        } else if (warehouseAuthJson.trim()) {
          auth.token = warehouseAuthJson.trim();
        }
        if (Object.keys(auth).length > 0) {
          payload.warehouse_auth = auth;
        }
      }

      const response = await fetch(`${API_BASE_URL}/api/databases`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify(payload)
      });

      if (response.ok) {
        toast.success(`Database "${name}" added`);
        setIsDialogOpen(false);
        // Reset form
        setName("");
        setHost("");
        setUsername("");
        setPassword("");
        setDatabase("");
        setConnectionString("");
        setUseConnectionString(false);
        setTestStatus("idle");
        fetchDatabases(); // Refresh list
      } else {
        const errData = await response.json().catch(() => ({}));
        toast.error(errData.detail || "Failed to add database connection");
      }
    } catch (error) {
      console.error("Failed to add database:", error);
      toast.error("Failed to add database connection");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDeleteDatabase = async () => {
    if (!dbToDelete) return;
    const token = localStorage.getItem("token");
    if (!token) return;

    setIsDeletingDb(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/databases/${dbToDelete.id}`, {
        method: "DELETE",
        headers: { "Authorization": `Bearer ${token}` }
      });

      if (response.ok) {
        const result = await response.json().catch(() => ({}));
        if (result.connector_disconnected) {
          toast.success(`Database "${dbToDelete.name}" deleted`, {
            description: "Shopify was disconnected too, so no sync brings this database back. Connect the store again to start a new sync.",
            duration: 9000,
          });
          setConnectorRefreshKey((k) => k + 1);
        } else {
          toast.success(`Database "${dbToDelete.name}" deleted`);
        }
        setDbToDelete(null);
        fetchDatabases();
      } else {
        const errData = await response.json().catch(() => ({}));
        toast.error(errData.detail || "Failed to delete database");
      }
    } catch (error) {
      console.error("Failed to delete database:", error);
      toast.error("Failed to delete database");
    } finally {
      setIsDeletingDb(false);
    }
  };

  const openExplorer = async (db: any) => {
    setSelectedDb(db);
    setIsExplorerOpen(true);
    setTables([]);
    setSelectedTable(null);
    setTableData([]);
    setExplorerError("");
    setIsFetchingTables(true);

    const token = localStorage.getItem("token");
    try {
      const response = await fetch(`${API_BASE_URL}/api/databases/${db.id}/tables`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        const data = await response.json();
        setTables(data);
      } else {
        const err = await response.json();
        setExplorerError(err.detail || "Failed to fetch tables");
      }
    } catch (error) {
      setExplorerError("An error occurred while fetching tables");
    } finally {
      setIsFetchingTables(false);
    }
  };

  const fetchTableData = async (tableName: string) => {
    setSelectedTable(tableName);
    setTableData([]);
    setTableStats(null);
    setExplorerError("");
    setIsFetchingData(true);

    const token = localStorage.getItem("token");
    try {
      const response = await fetch(`${API_BASE_URL}/api/databases/${selectedDb.id}/tables/${tableName}/data`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        const data = await response.json();
        setTableData(data);
      } else {
        const err = await response.json();
        setExplorerError(err.detail || "Failed to fetch data");
      }

      // Fetch table stats
      const statsRes = await fetch(`${API_BASE_URL}/api/databases/${selectedDb.id}/tables/${tableName}/stats`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (statsRes.ok) {
        const stats = await statsRes.json();
        setTableStats(stats);
      }
    } catch (error) {
      setExplorerError("An error occurred while fetching data");
    } finally {
      setIsFetchingData(false);
    }
  };

  return (
    <PageShell>
      <PlanLimitBanner resource="databases" currentCount={databases.length} />
      <PageHeader
        title="Databases"
        subtitle="Manage your database connections and configurations"
        icon={<Database className="w-5 h-5" />}
        subNav={<PageSubNav items={DATA_GOVERNANCE_TABS} label="Data Governance navigation" />}
        tourTarget="databases-header"
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            {userCanExecuteQueries && (
              <Button
                variant="outline"
                className="gap-2 border-primary/30 text-primary bg-primary/10 hover:bg-primary/20"
                onClick={() => openAiQuery()}
              >
                <Sparkles className="w-4 h-4 text-primary" />
                AI Query Assistant
              </Button>
            )}
            {userCanManageSources && (
              <Button className="gap-2" onClick={() => setIsDialogOpen(true)}>
                <Plus className="w-4 h-4" />
                Add Database
              </Button>
            )}
          </div>
        }
      />

      {userCanManageSources && (
        <Dialog open={isDialogOpen} onOpenChange={setIsDialogOpen}>
          <DialogContent className="sm:max-w-[550px]">
            <DialogHeader>
              <DialogTitle>Add New Database</DialogTitle>
              <DialogDescription>
                Connect a new database to your AI chatbot platform
              </DialogDescription>
            </DialogHeader>

            <div className="space-y-4 py-4">
              <div className="space-y-2">
                <Label htmlFor="db-name">Display Name</Label>
                <Input id="db-name" placeholder="e.g. Production Server" value={name} onChange={(e) => setName(e.target.value)} />
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <Label htmlFor="db-type">Database Type</Label>
                  {dbType !== "sqlite" && (
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => setUseConnectionString(false)}
                        className={`text-xs px-2 py-0.5 rounded transition-colors ${!useConnectionString ? "bg-primary/15 text-primary font-semibold" : "bg-muted text-muted-foreground hover:bg-muted/80"}`}
                      >
                        Host & Port
                      </button>
                      <button
                        type="button"
                        onClick={() => setUseConnectionString(true)}
                        className={`text-xs px-2 py-0.5 rounded transition-colors ${useConnectionString ? "bg-primary/15 text-primary font-semibold" : "bg-muted text-muted-foreground hover:bg-muted/80"}`}
                      >
                        Connection URI
                      </button>
                    </div>
                  )}
                </div>
                <Select value={dbType} onValueChange={(val) => {
                  setDbType(val);
                  if (val === "mongodb") {
                    setUseConnectionString(true);
                  }
                }}>
                  <SelectTrigger id="db-type">
                    <SelectValue placeholder="Select database type" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="postgresql">PostgreSQL</SelectItem>
                    <SelectItem value="mysql">MySQL</SelectItem>
                    <SelectItem value="mongodb">MongoDB</SelectItem>
                    <SelectItem value="mariadb">MariaDB</SelectItem>
                    <SelectItem value="sqlite">SQLite</SelectItem>
                    <SelectItem value="snowflake">Snowflake</SelectItem>
                    <SelectItem value="bigquery">BigQuery</SelectItem>
                    <SelectItem value="databricks">Databricks SQL</SelectItem>
                    <SelectItem value="redshift">Amazon Redshift</SelectItem>
                    <SelectItem value="clickhouse">ClickHouse</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {useConnectionString && dbType !== "sqlite" ? (
                <div className="space-y-2">
                  <Label htmlFor="db-conn-str">Connection URI / String</Label>
                  <Input
                    id="db-conn-str"
                    placeholder={
                      dbType === "mongodb"
                        ? "mongodb+srv://user:pass@cluster.mongodb.net/dbname"
                        : dbType === "postgresql"
                        ? "postgresql://user:pass@host:5432/dbname"
                        : "mysql://user:pass@host:3306/dbname"
                    }
                    value={connectionString}
                    onChange={(e) => setConnectionString(e.target.value)}
                  />
                  <p className="text-xs text-muted-foreground">
                    Paste your full connection URI. Credentials will be securely encrypted at rest.
                  </p>
                </div>
              ) : (
                <>
                  {dbType !== "sqlite" && (
                    <>
                      <div className="space-y-2">
                        <Label htmlFor="db-host">Host</Label>
                        <Input
                          id="db-host"
                          placeholder={dbType === "mongodb" ? "cluster0.mongodb.net" : "db.example.com"}
                          value={host}
                          onChange={(e) => setHost(e.target.value)}
                        />
                      </div>

                      <div className="grid grid-cols-2 gap-4">
                        <div className="space-y-2">
                          <Label htmlFor="db-username">Username</Label>
                          <Input id="db-username" placeholder="admin" value={username} onChange={(e) => setUsername(e.target.value)} />
                        </div>
                        <div className="space-y-2">
                          <Label htmlFor="db-password">Password</Label>
                          <Input id="db-password" type="password" placeholder="••••••••" value={password} onChange={(e) => setPassword(e.target.value)} />
                        </div>
                      </div>
                    </>
                  )}

                  <div className="space-y-2">
                    <Label htmlFor="db-database">
                      {dbType === "sqlite" ? "Full SQLite File Path" : "Technical Database Name"}
                    </Label>
                    <Input 
                      id="db-database" 
                      placeholder={dbType === "sqlite" ? "e.g. C:\\Users\\...\\chinook.db" : "e.g. my_database"} 
                      value={database} 
                      onChange={(e) => setDatabase(e.target.value)} 
                    />
                  </div>
                </>
              )}


              {isWarehouseType && (
                <div className="space-y-3 rounded-lg border border-border bg-muted/40 p-3">
                  <div className="space-y-1">
                    <Label htmlFor="db-max-bytes-gb">Max Bytes Scanned Budget (GB)</Label>
                    <Input
                      id="db-max-bytes-gb"
                      type="number"
                      min="0.1"
                      step="0.1"
                      value={maxBytesScannedGb}
                      onChange={(e) => setMaxBytesScannedGb(e.target.value)}
                      placeholder="1"
                    />
                    <p className="text-[11px] text-muted-foreground">
                      Pre-flight cost guard blocks queries estimated above this cap before execution.
                    </p>
                  </div>
                  {dbType === "snowflake" && (
                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1">
                        <Label htmlFor="wh-sf-account">Snowflake Account</Label>
                        <Input id="wh-sf-account" placeholder="xy12345.us-east-1" value={warehouseAccount} onChange={(e) => setWarehouseAccount(e.target.value)} />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="wh-sf-name">Warehouse Name</Label>
                        <Input id="wh-sf-name" placeholder="COMPUTE_WH" value={warehouseName} onChange={(e) => setWarehouseName(e.target.value)} />
                      </div>
                    </div>
                  )}
                  {dbType === "databricks" && (
                    <div className="space-y-1">
                      <Label htmlFor="wh-dbx-http-path">SQL Warehouse HTTP Path</Label>
                      <Input id="wh-dbx-http-path" placeholder="/sql/1.0/warehouses/..." value={warehouseHttpPath} onChange={(e) => setWarehouseHttpPath(e.target.value)} />
                    </div>
                  )}
                  {(dbType === "bigquery" || dbType === "snowflake" || dbType === "redshift" || dbType === "clickhouse") && (
                    <div className="space-y-1">
                      <Label htmlFor="wh-auth-json">
                        {dbType === "bigquery"
                          ? "Service Account JSON"
                          : dbType === "snowflake"
                          ? "Private Key (PEM) or OAuth Token"
                          : "IAM / Auth Token (optional)"}
                      </Label>
                      {dbType === "bigquery" || dbType === "snowflake" ? (
                        <textarea
                          id="wh-auth-json"
                          rows={3}
                          className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono"
                          placeholder={dbType === "bigquery" ? '{"type":"service_account",...}' : "-----BEGIN PRIVATE KEY-----"}
                          value={warehouseAuthJson}
                          onChange={(e) => setWarehouseAuthJson(e.target.value)}
                        />
                      ) : (
                        <Input
                          id="wh-auth-json"
                          type="password"
                          placeholder="Encrypted at rest via Fernet"
                          value={warehouseAuthJson}
                          onChange={(e) => setWarehouseAuthJson(e.target.value)}
                        />
                      )}
                    </div>
                  )}
                </div>
              )}

              {testMessage && (
                <div className={`p-3 rounded text-sm ${testStatus === 'success' ? 'bg-green-100 text-green-700 dark:bg-emerald-500/15 dark:text-emerald-300' : 'bg-red-100 text-red-700 dark:bg-destructive/15 dark:text-red-300'}`}>
                  {testMessage}
                </div>
              )}
            </div>

            <DialogFooter className="gap-2">
              <Button variant="outline" onClick={() => setIsDialogOpen(false)}>
                Cancel
              </Button>
              <Button variant="secondary" onClick={handleTestConnection} disabled={testStatus === "testing" || isSubmitting}>
                {testStatus === "testing" ? "Testing..." : "Test Connection"}
              </Button>
              <Button onClick={handleAddDatabase} disabled={isSubmitting}>
                {isSubmitting ? "Adding..." : "Add Database"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}


      {/* Cloud Data Warehouses Quick Onboarding (SI-2.1-A-T04) */}
      {userCanManageSources && (
        <Card className="border-border/80">
          <CardContent className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-foreground">Cloud Data Warehouses</h3>
                <p className="text-xs text-muted-foreground">
                  Connect read-only warehouses with pre-flight byte-scan cost guardrails and metadata-only profiling.
                </p>
              </div>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2">
              {WAREHOUSE_TYPES.map((wh) => (
                <button
                  key={wh.id}
                  type="button"
                  onClick={() => {
                    setDbType(wh.id);
                    setUseConnectionString(false);
                    setIsDialogOpen(true);
                  }}
                  className="text-left rounded-lg border border-border bg-card hover:bg-muted/60 px-3 py-2 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <div className="text-xs font-medium text-foreground">{wh.label}</div>
                  <div className="text-[11px] text-muted-foreground truncate">{wh.desc}</div>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      <ShopifyConnectorCard
        canManageSources={userCanManageSources}
        onSynced={fetchDatabases}
        refreshKey={connectorRefreshKey}
        onInstallationsChange={(list) =>
          setConnectorDbIds(
            new Set(
              list
                .filter((i) => i.status === "active" && i.database_connection_id)
                .map((i) => Number(i.database_connection_id)),
            ),
          )
        }
      />

      <CrmTicketingConnectorsCard
        canManageSources={userCanManageSources}
        onSynced={fetchDatabases}
      />

      {/* Database List */}
      <div className="grid gap-6">
        {isLoading && databases.length === 0 && (
          <div className="grid gap-4 animate-pulse" aria-label="Loading databases">
            {[1, 2].map((i) => (
              <Card key={i}>
                <CardContent className="p-6 space-y-4">
                  <div className="h-5 w-48 rounded bg-muted" />
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    <div className="h-10 rounded bg-muted" />
                    <div className="h-10 rounded bg-muted" />
                    <div className="h-10 rounded bg-muted" />
                    <div className="h-10 rounded bg-muted" />
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
        {fetchError && !isLoading && databases.length === 0 && (
          <div className="text-center p-8 border border-destructive/30 rounded-lg bg-destructive/10 space-y-3">
            <p className="text-sm font-medium text-destructive">{fetchError}</p>
            <Button variant="outline" size="sm" onClick={fetchDatabases}>
              Retry
            </Button>
          </div>
        )}
        {databases.length === 0 && !isLoading && !fetchError && (
          <div className="text-center p-8 border border-dashed rounded-lg bg-muted/40">
            <p className="text-muted-foreground">
              {userCanManageSources
                ? 'No databases connected yet. Click "Add Database" to get started.'
                : "No databases are assigned to your account."}
            </p>
          </div>
        )}
        {databases.map((db) => (
          <Card key={db.id}>
            <CardContent className="p-6">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-3 mb-3">
                    <h3 className="text-lg font-semibold">{db.name}</h3>
                    {db.status === "connected" || db.status === "success" ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-green-100 text-green-700 dark:bg-emerald-500/15 dark:text-emerald-300">
                        <CheckCircle className="w-3.5 h-3.5" />
                        Connected
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-red-100 text-red-700 dark:bg-destructive/15 dark:text-red-300">
                        <XCircle className="w-3.5 h-3.5" />
                        Connection Error
                      </span>
                    )}
                  </div>

                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm min-w-0">
                    <div className="min-w-0">
                      <p className="text-muted-foreground mb-1">Type</p>
                      <p className="font-medium truncate">{db.db_type}</p>
                    </div>
                    <div className="min-w-0">
                      <p className="text-muted-foreground mb-1">Host</p>
                      <p className="font-medium truncate" title={db.host || "Managed Cloud"}>{db.host || "Managed Cloud"}</p>
                    </div>
                    <div className="min-w-0">
                      <p className="text-muted-foreground mb-1">DB Name</p>
                      <p className="font-medium truncate" title={db.database}>{db.database}</p>
                    </div>
                    {db.stats && (
                      <div className="bg-muted/60 px-3 py-2 rounded-md border border-border flex items-center gap-3 shrink-0 col-span-2 md:col-span-1">
                        <div className="shrink-0">
                          <p className="text-xs uppercase tracking-wider text-primary font-bold">Tables</p>
                          <p className="text-sm font-semibold tabular-nums text-foreground">{db.stats.table_count}</p>
                        </div>
                        <div className="h-8 w-[1px] bg-border shrink-0"></div>
                        <div className="shrink-0">
                          <p className="text-xs uppercase tracking-wider text-primary font-bold">Rows</p>
                          <p className="text-sm font-semibold tabular-nums text-foreground">
                            {db.stats.tables?.reduce((acc: number, t: any) => acc + (t.rows || 0), 0).toLocaleString()}
                          </p>
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0 sm:ml-4">
                  {userCanExecuteQueries && (
                    <>
                      <Button
                        variant="default"
                        size="sm"
                        onClick={() => openAiQuery(db)}
                        className="gap-1.5 bg-primary hover:bg-primary/90 text-primary-foreground shadow-sm"
                      >
                        <Sparkles className="w-3.5 h-3.5" />
                        Query AI
                      </Button>
                      <Button variant="outline" size="sm" onClick={() => openExplorer(db)}>
                        View Data
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={db.db_type?.toLowerCase() === "mongodb"}
                        title={
                          db.db_type?.toLowerCase() === "mongodb"
                            ? "ERD is available for relational SQL databases"
                            : "View Entity-Relationship Diagram"
                        }
                        onClick={() => navigate(`/dashboard/databases/${db.id}/erd`)}
                        className="gap-1.5"
                      >
                        <Network className="w-3.5 h-3.5" />
                        View ERD
                      </Button>
                    </>
                  )}
                  {userCanManageSources && (
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${db.name}`}
                      onClick={() => setDbToDelete(db)}
                    >
                      <Trash2 className="w-4 h-4 text-red-500" />
                    </Button>
                  )}
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Database Explorer Modal */}
      <Dialog open={isExplorerOpen} onOpenChange={setIsExplorerOpen}>
        {(() => {
          const liveDb = databases.find(d => d.id === selectedDb?.id) || selectedDb;
          return (
            <DialogContent className="sm:max-w-[90vw] h-[80vh] flex flex-col p-0">
              <DialogHeader className="p-6 pb-0">
                <DialogTitle className="flex items-center gap-2">
                  <Database className="w-5 h-5 text-blue-600" />
                  Explorer: {liveDb?.name}
                </DialogTitle>
                <DialogDescription className="flex items-center gap-4">
                  <span>Browse tables and preview data in your {liveDb?.db_type} database.</span>
                  {liveDb?.stats && (
                    <div className="flex items-center gap-3 bg-primary/10 px-2 py-0.5 rounded border border-primary/30 text-xs font-bold tabular-nums text-primary uppercase">
                      <span>{liveDb.stats.table_count} Total Tables</span>
                    </div>
                  )}
                </DialogDescription>
              </DialogHeader>

          <div className="flex-1 flex overflow-hidden p-6 gap-6">
            {/* Sidebar - Tables List */}
            <div className="w-64 flex flex-col gap-4 border-r pr-6">
              <div className="relative">
                <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  placeholder="Search tables..."
                  aria-label="Search tables"
                  value={tableSearch}
                  onChange={(e) => setTableSearch(e.target.value)}
                  className="pl-9 h-9"
                />
              </div>
              
              <div className="flex-1 overflow-y-auto space-y-1">
                {isFetchingTables ? (
                  <div className="flex items-center justify-center py-8">
                    <Loader2 className="w-6 h-6 animate-spin text-blue-600" />
                  </div>
                ) : tables.filter((t) => t.toLowerCase().includes(tableSearch.trim().toLowerCase())).length > 0 ? (
                  tables
                    .filter((t) => t.toLowerCase().includes(tableSearch.trim().toLowerCase()))
                    .map((table) => (
                    <button
                      key={table}
                      onClick={() => fetchTableData(table)}
                      className={`w-full text-left px-3 py-2 rounded-md text-sm font-medium transition-colors flex items-center gap-2 ${
                        selectedTable === table 
                          ? "bg-accent text-accent-foreground" 
                          : "text-foreground hover:bg-muted/60"
                      }`}
                    >
                      <Table className="w-4 h-4 opacity-70" />
                      {table}
                    </button>
                  ))
                ) : (
                  <p className="text-sm text-muted-foreground italic px-3 py-2">No tables found.</p>
                )}
              </div>
            </div>

            {/* Content - Data Table */}
            <div className="flex-1 flex flex-col overflow-hidden">
              {explorerError && (
                <div className="mb-4 p-4 bg-red-50 text-red-700 dark:bg-destructive/10 dark:text-red-300 rounded-lg text-sm flex items-center gap-2">
                  <XCircle className="w-4 h-4" />
                  {explorerError}
                </div>
              )}

              {selectedTable ? (
                <div className="flex-1 flex flex-col overflow-hidden bg-card border rounded-lg shadow-sm">
                  <div className="p-3 border-b bg-muted/40 flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <span className="text-sm font-semibold text-foreground flex items-center gap-2">
                        <Table className="w-4 h-4" />
                        Preview: {selectedTable}
                      </span>
                      {tableStats && (
                        <div className="flex items-center gap-2 text-xs font-bold tabular-nums text-muted-foreground uppercase bg-muted px-2 py-0.5 rounded">
                          <span>{tableStats.rows.toLocaleString()} Rows</span>
                          <span>{tableStats.columns} Columns</span>
                        </div>
                      )}
                    </div>
                    <span className="text-xs text-muted-foreground">Showing first 100 rows</span>
                  </div>
                  
                  <div className="flex-1 overflow-auto">
                    {isFetchingData ? (
                      <div className="flex flex-col items-center justify-center h-full gap-2">
                        <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
                        <p className="text-sm text-muted-foreground font-medium">Loading data...</p>
                      </div>
                    ) : tableData.length > 0 ? (
                      <div className="w-full overflow-x-auto">
                      <table className="w-full text-sm text-left border-collapse">
                        <thead className="bg-muted/60 sticky top-0 z-10 shadow-sm">
                          <tr>
                            {Object.keys(tableData[0]).map((header) => (
                              <th key={header} className="px-4 py-2 border-b font-semibold text-foreground whitespace-nowrap">
                                {header}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {tableData.map((row, i) => (
                            <tr key={i} className="hover:bg-muted/40 border-b">
                              {Object.values(row).map((val: any, j) => (
                                <td key={j} className="px-4 py-2 text-muted-foreground truncate max-w-[250px]">
                                  {val === null || val === undefined ? (
                                    <span className="text-muted-foreground italic">null</span>
                                  ) : typeof val === "object" ? (
                                    <span className="font-mono text-xs text-primary bg-primary/10 px-1 py-0.5 rounded">
                                      {JSON.stringify(val)}
                                    </span>
                                  ) : (
                                    String(val)
                                  )}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      </div>
                    ) : (
                      <div className="flex items-center justify-center h-full text-muted-foreground italic">
                        No data available in this table.
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="flex-1 flex flex-col items-center justify-center border-2 border-dashed rounded-lg bg-muted/30">
                  <Database className="w-12 h-12 text-muted-foreground mb-3" />
                  <p className="text-muted-foreground font-medium">Select a table from the sidebar to preview data</p>
                </div>
              )}
            </div>
          </div>

          <DialogFooter className="p-4 border-t bg-muted/40">
            <Button onClick={() => setIsExplorerOpen(false)}>Close Explorer</Button>
          </DialogFooter>
        </DialogContent>
          );
        })()}
      </Dialog>

      {/* Conversational NL-to-SQL Query Modal */}
      <Dialog open={isQueryModalOpen} onOpenChange={setIsQueryModalOpen}>
        <DialogContent className="sm:max-w-[85vw] h-[85vh] p-0 overflow-hidden flex flex-col">
          <QueryChatPanel
            databases={databases}
            defaultDatabaseId={queryDbId}
            onClose={() => setIsQueryModalOpen(false)}
          />
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={Boolean(dbToDelete)}
        onOpenChange={(open) => !open && setDbToDelete(null)}
        title={`Delete database "${dbToDelete?.name || ""}"?`}
        description={
          deletingConnectorDb
            ? "This database is synced from Shopify. Deleting it also disconnects the Shopify store, so no sync brings it back. Its cached ERD metadata is removed and SQL routing for linked chats and widgets stops. To keep the data and only stop syncing, use Disconnect on the Shopify card instead. This action cannot be undone."
            : "This permanently removes saved credentials, cached ERD metadata, and disables SQL routing for linked chats and widgets. This action cannot be undone."
        }
        confirmLabel={deletingConnectorDb ? "Delete and disconnect" : "Delete Database"}
        loading={isDeletingDb}
        onConfirm={handleDeleteDatabase}
      />
    </PageShell>
  );
}
