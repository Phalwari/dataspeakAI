import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  AlertCircle,
  BarChart3,
  Building2,
  Clock,
  KeyRound,
  Loader2,
  Lock,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Sparkles,
  Star,
  Trash2,
  User,
} from "lucide-react";
import { AreaChart, Area, XAxis, YAxis, ResponsiveContainer, Tooltip, CartesianGrid } from "recharts";
import { McpInteroperabilityTab } from "./McpInteroperabilityTab";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Switch } from "../../components/ui/switch";
import { Badge } from "../../components/ui/badge";
import { StatCard } from "../../components/cosmic";
import { KPI_ART } from "../../utils/sourceLogos";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "../../components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../../components/ui/table";
import { PageHeader, PageShell } from "../../components/shell/PageShell";
import { ConfirmActionDialog } from "../../components/ConfirmActionDialog";
import { ProviderLogo, providerLabel, type ByokProvider } from "../../components/ProviderLogo";
import {
  KEY_SOURCE_LABELS,
  STATUS_META,
  buildAddKeyRequest,
  buildModeRequest,
  createAICredentialsApi,
  describeKeySource,
  type AICredential,
  type AICredentialConfig,
  type KeyScope,
  type UsageReport,
} from "./aiCredentials";

const api = createAICredentialsApi(API_BASE_URL);

function StatusPill({ status }: { status: AICredential["status"] }) {
  const meta = STATUS_META[status] ?? STATUS_META.invalid;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${meta.className}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
      {meta.label}
    </span>
  );
}

function ChoiceButton({
  active, title, description, onClick, disabled, testId,
}: { active: boolean; title: string; description: string; onClick: () => void; disabled?: boolean; testId?: string }) {
  return (
    <button
      type="button"
      data-testid={testId}
      aria-pressed={active}
      disabled={disabled}
      onClick={onClick}
      className={`flex-1 rounded-xl border p-3.5 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
        active
          ? "border-primary/50 bg-primary/5 ring-1 ring-primary/30"
          : "border-border bg-card hover:bg-muted/60"
      }`}
    >
      <span className="text-sm font-semibold text-foreground">{title}</span>
      <span className="mt-0.5 block text-xs text-muted-foreground">{description}</span>
    </button>
  );
}


export function AICredentialsPage() {
  const [config, setConfig] = useState<AICredentialConfig | null>(null);
  const [scope, setScope] = useState<KeyScope>("me");
  const [keys, setKeys] = useState<AICredential[]>([]);
  const [usage, setUsage] = useState<UsageReport | null>(null);
  const [usageDays, setUsageDays] = useState(30);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [savingMode, setSavingMode] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<AICredential | null>(null);
  const [form, setForm] = useState({ provider: "groq" as ByokProvider, apiKey: "", label: "", baseUrl: "", model: "", makeDefault: false });
  const [adding, setAdding] = useState(false);
  const [activeTab, setActiveTab] = useState<"credentials" | "mcp">("credentials");

  const canManageOrg = Boolean(config?.can_manage_org);

  const loadConfig = useCallback(async () => {
    try {
      setConfig(await api.config());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load AI credentials");
    }
  }, []);

  const loadKeys = useCallback(async (which: KeyScope) => {
    try {
      setKeys((await api.keys(which)).credentials);
    } catch (err) {
      setKeys([]);
      toast.error(err instanceof Error ? err.message : "Failed to load keys");
    }
  }, []);

  const loadUsage = useCallback(async () => {
    try {
      setUsage(await api.usage(scope, usageDays));
    } catch (err) {
      setUsage(null);
      toast.error(err instanceof Error ? err.message : "Failed to load usage");
    }
  }, [scope, usageDays]);

  useEffect(() => {
    (async () => {
      setLoading(true);
      await loadConfig();
      setLoading(false);
    })();
  }, [loadConfig]);

  const ready = config !== null;
  useEffect(() => {
    if (ready) loadKeys(scope);
  }, [ready, scope, loadKeys]);
  useEffect(() => {
    if (ready) loadUsage();
  }, [ready, loadUsage]);

  const saveMode = async (which: KeyScope, mode: string, extra: Record<string, boolean> = {}) => {
    const body = buildModeRequest(which, mode as never, extra);
    if (!body) return;
    setSavingMode(true);
    try {
      setConfig(await api.setMode(body));
      toast.success("AI key choice saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save");
    } finally {
      setSavingMode(false);
    }
  };

  const addRequest = buildAddKeyRequest({ scope, ...form });

  const handleAdd = async () => {
    if (!addRequest) return;
    setAdding(true);
    try {
      await api.addKey(addRequest);
      toast.success("Key validated and saved");
      setDialogOpen(false);
      setForm({ provider: form.provider, apiKey: "", label: "", baseUrl: "", model: "", makeDefault: false });
      await Promise.all([loadKeys(scope), loadConfig()]);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not save this key");
    } finally {
      setAdding(false);
    }
  };

  const runRowAction = async (row: AICredential, action: () => Promise<unknown>, success: string) => {
    setBusyId(row.id);
    try {
      await action();
      toast.success(success);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusyId(null);
      await Promise.all([loadKeys(scope), loadConfig()]);
    }
  };

  const chartData = useMemo(
    () => (usage?.daily ?? []).map((d) => ({ ...d, label: d.date.slice(5) })),
    [usage],
  );

  const ownMode = scope === "org" ? config?.org_mode === "own" : config?.my_mode === "own";
  const scopeKeysUnused = !ownMode && keys.length > 0;

  return (
    <PageShell className="premium-page max-w-7xl">
      <PageHeader
        title="AI Credentials"
        subtitle="DataSpeakAI's system keys power your AI by default. Add your own provider keys if you want your organization, or just your own requests, to run on your keys and quota instead."
        icon={<KeyRound className="h-5 w-5" />}
        badge={
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="secondary" className="border border-border font-medium">BYOK</Badge>
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
              <Lock className="h-3 w-3" /> Encrypted at rest
            </span>
          </div>
        }
        actions={
          <Button onClick={() => setDialogOpen(true)} disabled={loading || (scope === "org" && !canManageOrg)} className="shrink-0">
            <Plus className="mr-1.5 h-4 w-4" /> Add key
          </Button>
        }
      />

      <div className="flex gap-2 border-b border-border pb-2" role="tablist" aria-label="AI Credentials sections">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "credentials"}
          onClick={() => setActiveTab("credentials")}
          className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
            activeTab === "credentials"
              ? "bg-primary/10 text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          AI Credentials
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "mcp"}
          onClick={() => setActiveTab("mcp")}
          className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
            activeTab === "mcp"
              ? "bg-primary/10 text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          MCP Interoperability
        </button>
      </div>

      {activeTab === "mcp" && <McpInteroperabilityTab />}

      {activeTab === "credentials" && config && (
        <Card className="border-border bg-card shadow-xs" data-testid="key-source-card">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base font-semibold text-foreground">
              <Sparkles className="h-4 w-4 text-primary" /> Which keys power your AI?
            </CardTitle>
            <CardDescription className="text-xs text-muted-foreground">{describeKeySource(config)}</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-5 lg:grid-cols-2">
            <div className="space-y-2.5">
              <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <Building2 className="h-3.5 w-3.5" /> Organization
                {!canManageOrg && <span className="normal-case tracking-normal">(set by your admin)</span>}
              </p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <ChoiceButton
                  testId="org-mode-system"
                  active={config.org_mode === "system"}
                  disabled={!canManageOrg || savingMode}
                  title="System keys (default)"
                  description="Managed by DataSpeakAI. Nothing to set up."
                  onClick={() => saveMode("org", "system")}
                />
                <ChoiceButton
                  testId="org-mode-own"
                  active={config.org_mode === "own"}
                  disabled={!canManageOrg || savingMode}
                  title="Our own keys"
                  description={`${config.org_active_key_count} active organization key${config.org_active_key_count === 1 ? "" : "s"}`}
                  onClick={() => saveMode("org", "own")}
                />
              </div>
              {canManageOrg && (
                <div className="space-y-2 rounded-xl border border-border bg-muted/40 p-3">
                  <label className="flex items-center justify-between gap-3 text-sm text-foreground">
                    <span>
                      Fall back to system keys if all our keys fail
                      <span className="block text-xs text-muted-foreground">Only applies when using your own keys.</span>
                    </span>
                    <Switch
                      checked={config.byok_fallback_to_system}
                      disabled={savingMode}
                      onCheckedChange={(v) => saveMode("org", config.org_mode, { byok_fallback_to_system: v })}
                      aria-label="Fall back to system keys"
                    />
                  </label>
                  <label className="flex items-center justify-between gap-3 text-sm text-foreground">
                    <span>
                      Strict privacy mode
                      <span className="block text-xs text-muted-foreground">Skip providers that may train on prompts.</span>
                    </span>
                    <Switch
                      checked={config.strict_privacy_mode}
                      disabled={savingMode}
                      onCheckedChange={(v) => saveMode("org", config.org_mode, { strict_privacy_mode: v })}
                      aria-label="Strict privacy mode"
                    />
                  </label>
                </div>
              )}
            </div>
            <div className="space-y-2.5">
              <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <User className="h-3.5 w-3.5" /> My requests
              </p>
              <div className="flex flex-col gap-2 sm:flex-row">
                <ChoiceButton
                  testId="my-mode-inherit"
                  active={config.my_mode === "inherit"}
                  disabled={savingMode}
                  title="Follow organization"
                  description="Use whatever your organization uses."
                  onClick={() => saveMode("me", "inherit")}
                />
                <ChoiceButton
                  testId="my-mode-own"
                  active={config.my_mode === "own"}
                  disabled={savingMode}
                  title="My own keys"
                  description={`${config.my_active_key_count} active personal key${config.my_active_key_count === 1 ? "" : "s"}`}
                  onClick={() => saveMode("me", "own")}
                />
              </div>
              <p className="text-xs text-muted-foreground">
                Personal keys are only used for your own dashboard requests. Website chatbot visitors always follow the
                organization choice.
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      {activeTab === "credentials" && (
      <Tabs defaultValue="keys" className="w-full">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <TabsList className="rounded-xl border border-border bg-muted/60 p-1">
            <TabsTrigger value="keys" className="rounded-lg px-4 py-1.5 text-sm font-medium">
              <KeyRound className="mr-1.5 h-3.5 w-3.5" /> Keys
            </TabsTrigger>
            <TabsTrigger value="usage" className="rounded-lg px-4 py-1.5 text-sm font-medium">
              <BarChart3 className="mr-1.5 h-3.5 w-3.5" /> Usage
            </TabsTrigger>
          </TabsList>
          {canManageOrg && (
            <div className="flex items-center gap-1 rounded-lg border border-border bg-muted/60 p-1" role="group" aria-label="Key owner">
              {(["me", "org"] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  aria-pressed={scope === s}
                  onClick={() => setScope(s)}
                  className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                    scope === s ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {s === "me" ? "My keys" : "Organization keys"}
                </button>
              ))}
            </div>
          )}
        </div>

        <TabsContent value="keys" className="mt-5 space-y-4">
          {scopeKeysUnused && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-200">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              These keys are saved but not in use: {scope === "org" ? "the organization" : "you"} currently
              {scope === "org" ? " uses" : " follow"} {scope === "org" ? "system keys" : "the organization"}. Switch to
              "{scope === "org" ? "Our own keys" : "My own keys"}" above to use them.
            </div>
          )}
          <Card className="overflow-hidden border-border bg-card shadow-sm">
            <CardHeader className="border-b border-border pb-4">
              <CardTitle className="text-base font-semibold text-foreground">
                {scope === "org" ? "Organization keys" : "My keys"}
              </CardTitle>
              <CardDescription className="text-xs text-muted-foreground">
                Keys are tried default first, then by priority. Paused, invalid and cooling-down keys are skipped.
              </CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow className="bg-muted/40 hover:bg-muted/40">
                    <TableHead className="pl-6">Provider &amp; label</TableHead>
                    <TableHead>Key</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Priority</TableHead>
                    <TableHead>Last used</TableHead>
                    <TableHead className="pr-6 text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {loading ? (
                    <TableRow>
                      <TableCell colSpan={6} className="py-10 text-center text-muted-foreground">
                        <Loader2 className="mx-auto h-5 w-5 animate-spin" />
                      </TableCell>
                    </TableRow>
                  ) : keys.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={6} className="py-12 text-center">
                        <div className="flex flex-col items-center text-muted-foreground">
                          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-muted">
                            <KeyRound className="h-5 w-5" />
                          </div>
                          <p className="text-sm font-medium text-foreground">No keys saved</p>
                          <p className="mt-1 text-xs">Everything keeps running on DataSpeakAI system keys.</p>
                        </div>
                      </TableCell>
                    </TableRow>
                  ) : (
                    keys.map((row) => (
                      <TableRow key={row.id} data-testid={`key-row-${row.id}`}>
                        <TableCell className="pl-6">
                          <div className="flex items-center gap-3">
                            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-muted/50">
                              <ProviderLogo provider={row.provider} size={16} />
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="max-w-[200px] truncate text-sm font-medium text-foreground">{row.label}</span>
                                {row.is_default && (
                                  <span className="inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                                    <Star className="h-2.5 w-2.5" /> Default
                                  </span>
                                )}
                              </div>
                              <p className="text-xs text-muted-foreground">{providerLabel(row.provider)}</p>
                            </div>
                          </div>
                        </TableCell>
                        <TableCell>
                          <code className="rounded-md border border-border bg-muted/60 px-2.5 py-1 font-mono text-xs text-foreground">
                            {row.masked_key}
                          </code>
                        </TableCell>
                        <TableCell>
                          <StatusPill status={row.status} />
                          {row.last_error && <p className="mt-1 max-w-[220px] text-xs text-muted-foreground break-words">{row.last_error}</p>}
                        </TableCell>
                        <TableCell>
                          <span className="rounded-md bg-muted px-2 py-0.5 text-xs font-medium text-foreground">#{row.priority}</span>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {row.last_used_at ? (
                            <span className="inline-flex items-center gap-1">
                              <Clock className="h-3 w-3" /> {new Date(row.last_used_at).toLocaleDateString()}
                            </span>
                          ) : (
                            "Never used"
                          )}
                        </TableCell>
                        <TableCell className="pr-6 text-right">
                          <div className="inline-flex items-center justify-end gap-1">
                            {!row.is_default && (
                              <Button
                                variant="ghost"
                                size="sm"
                                className="h-8 px-2.5 text-xs"
                                disabled={busyId === row.id}
                                onClick={() => runRowAction(row, () => api.updateKey(row.id, { is_default: true }), "Default key updated")}
                              >
                                Set default
                              </Button>
                            )}
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-8 w-8"
                              disabled={busyId === row.id}
                              aria-label={row.status === "paused" ? "Resume key" : "Pause key"}
                              title={row.status === "paused" ? "Resume key" : "Pause key"}
                              onClick={() =>
                                runRowAction(
                                  row,
                                  () => api.updateKey(row.id, { status: row.status === "paused" ? "active" : "paused" }),
                                  row.status === "paused" ? "Key resumed" : "Key paused",
                                )
                              }
                            >
                              {row.status === "paused" ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-8 w-8"
                              disabled={busyId === row.id}
                              aria-label="Validate key"
                              title="Validate key"
                              onClick={() => runRowAction(row, () => api.validateKey(row.id), "Key is valid")}
                            >
                              <RefreshCw className={`h-3.5 w-3.5 ${busyId === row.id ? "animate-spin" : ""}`} />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-8 w-8 text-muted-foreground hover:text-destructive"
                              disabled={busyId === row.id}
                              aria-label="Delete key"
                              title="Delete key"
                              onClick={() => setDeleteTarget(row)}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="usage" className="mt-5 space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-3.5 shadow-xs">
            <div className="flex items-center gap-2">
              <Label htmlFor="usage-days" className="text-xs font-medium text-muted-foreground">Period</Label>
              <Select value={String(usageDays)} onValueChange={(v) => setUsageDays(Number(v))}>
                <SelectTrigger className="h-8 w-28 text-xs" id="usage-days">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[7, 30, 90].map((d) => (
                    <SelectItem key={d} value={String(d)}>{d} days</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <span className="text-xs text-muted-foreground">
                {scope === "org" ? "Whole organization" : "Your own requests"}
              </span>
            </div>
            <Button variant="outline" size="sm" className="h-8 text-xs" onClick={loadUsage}>
              <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Refresh
            </Button>
          </div>

          {usage && (
            <>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <StatCard label="AI requests" value={usage.totals.requests.toLocaleString()} note={`Success rate ${usage.totals.success_rate}%`} logos={[KPI_ART.requests]} />
                <StatCard label="Tokens (est.)" value={usage.totals.total_tokens.toLocaleString()} note="Estimated from text length" logos={[KPI_ART.tokens]} />
                <StatCard label="On your keys" value={(usage.by_source.organization + usage.by_source.personal).toLocaleString()} note={`${usage.by_source.system.toLocaleString()} on system keys`} logos={[KPI_ART.key]} />
                <StatCard label="Avg latency" value={`${usage.totals.average_latency_ms} ms`} note={`${usage.totals.failed_requests} failed attempts`} logos={[KPI_ART.latency]} />
              </div>

              <Card className="border-border bg-card shadow-sm">
                <CardHeader className="pb-2">
                  <CardTitle className="text-base font-semibold text-foreground">Requests per day</CardTitle>
                  <CardDescription className="text-xs text-muted-foreground">All requests, and the share answered by your own keys.</CardDescription>
                </CardHeader>
                <CardContent className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                      <defs>
                        <linearGradient id="aiCredAll" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#6366f1" stopOpacity={0.35} />
                          <stop offset="100%" stopColor="#6366f1" stopOpacity={0} />
                        </linearGradient>
                        <linearGradient id="aiCredOwn" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#10b981" stopOpacity={0.35} />
                          <stop offset="100%" stopColor="#10b981" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="currentColor" className="text-border" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 11 }} stroke="currentColor" className="text-muted-foreground" tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} stroke="currentColor" className="text-muted-foreground" tickLine={false} />
                      <Tooltip contentStyle={{ borderRadius: 12, fontSize: 12 }} />
                      <Area type="monotone" dataKey="requests" name="All requests" stroke="#6366f1" fill="url(#aiCredAll)" strokeWidth={2} />
                      <Area type="monotone" dataKey="own_key_requests" name="On your keys" stroke="#10b981" fill="url(#aiCredOwn)" strokeWidth={2} />
                    </AreaChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              <Card className="overflow-hidden border-border bg-card shadow-sm">
                <CardHeader className="border-b border-border pb-4">
                  <CardTitle className="text-base font-semibold text-foreground">By key</CardTitle>
                </CardHeader>
                <CardContent className="p-0">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-muted/40 hover:bg-muted/40">
                        <TableHead className="pl-6">Key</TableHead>
                        <TableHead>Source</TableHead>
                        <TableHead className="text-right">Requests</TableHead>
                        <TableHead className="text-right">Tokens</TableHead>
                        <TableHead className="pr-6 text-right">Errors</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {usage.by_key.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={5} className="py-8 text-center text-sm text-muted-foreground">No AI requests in this period.</TableCell>
                        </TableRow>
                      ) : (
                        usage.by_key.map((b, i) => (
                          <TableRow key={`${b.key_source}-${b.credential_id ?? i}`}>
                            <TableCell className="pl-6">
                              <div className="flex items-center gap-2">
                                <ProviderLogo provider={b.provider} size={14} />
                                <span className="text-sm text-foreground">{b.label}</span>
                                <code className="text-xs text-muted-foreground">{b.masked_key}</code>
                              </div>
                            </TableCell>
                            <TableCell className="text-xs text-muted-foreground">{KEY_SOURCE_LABELS[b.key_source] ?? b.key_source}</TableCell>
                            <TableCell className="text-right text-sm text-foreground tabular-nums">{b.requests.toLocaleString()}</TableCell>
                            <TableCell className="text-right text-sm text-foreground tabular-nums">{b.tokens.toLocaleString()}</TableCell>
                            <TableCell className="pr-6 text-right text-sm text-foreground tabular-nums">{b.errors}</TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            </>
          )}
        </TabsContent>
      </Tabs>
      )}

      {activeTab === "credentials" && (
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Add {scope === "org" ? "an organization" : "a personal"} key</DialogTitle>
            <DialogDescription>
              The key is checked with the provider before it is saved, then stored encrypted. Only its last four
              characters are ever shown again.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="ai-provider">Provider</Label>
              <Select value={form.provider} onValueChange={(v) => setForm({ ...form, provider: v as ByokProvider })}>
                <SelectTrigger id="ai-provider"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {(config?.providers ?? ["azure", "gemini", "groq", "openrouter", "aws_bedrock", "vllm"]).map((p) => (
                    <SelectItem key={p} value={p}>
                      {providerLabel(p)}
                      {(p === "aws_bedrock" || p === "vllm") ? " · Zero-Retention" : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ai-label">Label</Label>
              <Input id="ai-label" placeholder="e.g. Production key" value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ai-key">
                {form.provider === "aws_bedrock" ? "AWS Credentials (access_key_id:secret_access_key)" : "API key"}
              </Label>
              <Input
                id="ai-key"
                type="password"
                autoComplete="off"
                placeholder={form.provider === "aws_bedrock" ? "AKIA...:secret..." : "Paste your API key"}
                value={form.apiKey}
                onChange={(e) => setForm({ ...form, apiKey: e.target.value })}
              />
            </div>
            {(form.provider === "custom" || form.provider === "cloudflare" || form.provider === "azure" || form.provider === "aws_bedrock" || form.provider === "vllm") && (
              <div className="space-y-1.5">
                <Label htmlFor="ai-base-url">
                  {form.provider === "azure"
                    ? "Azure Endpoint (required)"
                    : form.provider === "aws_bedrock"
                      ? "AWS Region or VPC Endpoint URL"
                      : form.provider === "vllm"
                        ? "vLLM OpenAI-Compatible Base URL (required)"
                        : `Base URL ${form.provider === "custom" ? "(required)" : "(optional)"}`}
                </Label>
                <Input
                  id="ai-base-url"
                  placeholder={
                    form.provider === "azure"
                      ? "https://<resource>.services.ai.azure.com/models"
                      : form.provider === "aws_bedrock"
                        ? "us-east-1 or https://bedrock-runtime.us-east-1.amazonaws.com"
                        : form.provider === "vllm"
                          ? "https://vllm.internal/v1"
                          : "https://..."
                  }
                  value={form.baseUrl}
                  onChange={(e) => setForm({ ...form, baseUrl: e.target.value })}
                />
              </div>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="ai-model">
                {form.provider === "azure" ? "Deployment Name (required)" : "Model (optional)"}
              </Label>
              <Input
                id="ai-model"
                placeholder={form.provider === "azure" ? "e.g. gpt-4o-mini" : "Provider default"}
                value={form.model}
                onChange={(e) => setForm({ ...form, model: e.target.value })}
              />
            </div>
            <label className="flex items-center justify-between gap-3 text-sm text-foreground">
              Make this the default key for {providerLabel(form.provider)}
              <Switch checked={form.makeDefault} onCheckedChange={(v) => setForm({ ...form, makeDefault: v })} aria-label="Make default" />
            </label>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)} disabled={adding}>Cancel</Button>
            <Button onClick={handleAdd} disabled={!addRequest || adding}>
              {adding && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />} Validate &amp; save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      )}

      <ConfirmActionDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title="Delete this key?"
        description={`"${deleteTarget?.label ?? "Key"}" (${deleteTarget?.masked_key ?? ""}) will be removed. Requests then use the next key or system keys, following your settings.`}
        confirmLabel="Delete key"
        variant="destructive"
        onConfirm={async () => {
          const row = deleteTarget;
          setDeleteTarget(null);
          if (row) await runRowAction(row, () => api.deleteKey(row.id), "Key deleted");
        }}
      />
    </PageShell>
  );
}
