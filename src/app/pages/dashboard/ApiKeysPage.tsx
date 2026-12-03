import { useState, useEffect } from "react";
import { API_BASE_URL } from "../../config/api";
import { toast } from "sonner";
import {
  Plus, Trash2, Copy, Eye, EyeOff, Check, ShieldCheck,
  BarChart3, Activity, Play, RefreshCw, KeyRound, Lock,
  AlertCircle, CheckCircle, Loader2, Sparkles, Star, Pause as PauseIcon,
  Clock, Zap,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import {
  Card, CardContent, CardHeader, CardTitle, CardDescription,
} from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "../../components/ui/table";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter,
  DialogHeader, DialogTitle,
} from "../../components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Switch } from "../../components/ui/switch";
import { Badge } from "../../components/ui/badge";
import {
  Tabs, TabsList, TabsTrigger, TabsContent,
} from "../../components/ui/tabs";
import { AreaChart, Area, XAxis, YAxis, ResponsiveContainer, Tooltip, CartesianGrid, ReferenceLine } from "recharts";
import { ProviderLogo, providerLabel, type ByokProvider } from "../../components/ProviderLogo";

type Credential = {
  id: number;
  provider: string;
  label: string;
  masked_key: string;
  suffix: string;
  fingerprint: string;
  status: string;
  priority: number;
  is_default: boolean;
  last_validated_at: string | null;
  last_used_at: string | null;
  cooldown_until: string | null;
  last_error: string | null;
  created_at: string | null;
  updated_at: string | null;
};

type UsageEvent = {
  id: string;
  request_id: string;
  credential_id: number | null;
  key_source: string;
  provider: string;
  feature: string;
  requested_model: string | null;
  actual_model: string | null;
  status: string;
  http_status: number | null;
  error_code: string | null;
  error_message: string | null;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  latency_ms: number;
  rate_limit: any;
  created_at: string;
};

type UsageReport = {
  period_days: number;
  totals: any;
  daily: any[];
  by_key: any[];
  events: UsageEvent[];
  managed_allowance: any;
};

const PROVIDERS: ByokProvider[] = ["groq", "gemini"];

type ChartMetric = "requests" | "tokens" | "errors";

const CHART_METRICS: {
  key: ChartMetric;
  label: string;
  color: string;
  gradientId: string;
  format: (value: number) => string;
}[] = [
  {
    key: "requests",
    label: "Requests",
    color: "#4f46e5",
    gradientId: "usageGradientRequests",
    format: (value) => value.toLocaleString(),
  },
  {
    key: "tokens",
    label: "Tokens",
    color: "#0284c7",
    gradientId: "usageGradientTokens",
    format: (value) => value >= 1000 ? `${(value / 1000).toFixed(value >= 10000 ? 0 : 1)}k` : value.toLocaleString(),
  },
  {
    key: "errors",
    label: "Errors",
    color: "#e11d48",
    gradientId: "usageGradientErrors",
    format: (value) => value.toLocaleString(),
  },
];

function UsageChartTooltip(props: any) {
  const { active, payload, label, metric } = props;
  if (!active || !payload?.length || !metric) return null;
  const point = payload[0].payload ?? {};
  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 px-3 py-2.5 shadow-lg backdrop-blur">
      <p className="text-[11px] font-medium text-slate-500">{label}</p>
      <div className="mt-1 flex items-center gap-2">
        <span className="h-2 w-2 rounded-full" style={{ backgroundColor: metric.color }} />
        <span className="text-sm font-bold text-slate-900">{metric.format(Number(payload[0].value ?? 0))}</span>
        <span className="text-[11px] text-slate-500">{metric.label.toLowerCase()}</span>
      </div>
      <p className="mt-1.5 border-t border-slate-100 pt-1.5 text-[11px] text-slate-400">
        {Number(point.requests ?? 0).toLocaleString()} requests · {Number(point.tokens ?? 0).toLocaleString()} tokens · {Number(point.errors ?? 0)} errors
      </p>
    </div>
  );
}

export function ApiKeysPage() {
  const [tab, setTab] = useState<"credentials" | "usage">("credentials");
  const [credentials, setCredentials] = useState<Credential[]>([]);
  const [config, setConfig] = useState<any>(null);
  const [usage, setUsage] = useState<UsageReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [showSecret, setShowSecret] = useState(false);
  const [formProvider, setFormProvider] = useState<ByokProvider>("groq");
  const [formLabel, setFormLabel] = useState("");
  const [formApiKey, setFormApiKey] = useState("");
  const [formPriority, setFormPriority] = useState(100);
  const [formMakeDefault, setFormMakeDefault] = useState(true);
  const [usageDays, setUsageDays] = useState(30);
  const [usageProvider, setUsageProvider] = useState<string>("");
  const [usageCredential] = useState<string>("");
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [providerFilter, setProviderFilter] = useState<"all" | ByokProvider>("all");
  const [chartMetric, setChartMetric] = useState<ChartMetric>("requests");

  const activeMetric = CHART_METRICS.find((m) => m.key === chartMetric) ?? CHART_METRICS[0];
  const chartData = (usage?.daily ?? []).map((d: any) => ({
    ...d,
    dateLabel: new Date(`${d.date}T00:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric" }),
  }));
  const chartTotal = chartData.reduce((sum: number, d: any) => sum + (Number(d[chartMetric]) || 0), 0);
  const chartAverage = chartData.length ? Math.round(chartTotal / chartData.length) : 0;
  const chartPeak = chartData.reduce((max: number, d: any) => Math.max(max, Number(d[chartMetric]) || 0), 0);

  const token = () => localStorage.getItem("token");
  const headers = () => ({
    "Authorization": `Bearer ${token()}`,
    "Content-Type": "application/json",
  });

  const fetchConfig = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/config`, { headers: headers() });
      if (res.ok) setConfig(await res.json());
    } catch { /* noop */ }
  };

  const fetchCredentials = async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/byok`, { headers: headers() });
      if (res.ok) {
        const data = await res.json();
        setCredentials(Array.isArray(data) ? data : (data?.credentials ?? []));
      }
    } catch { setCredentials([]); }
    finally { setLoading(false); }
  };

  const fetchUsage = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ days: String(usageDays) });
      if (usageProvider) params.set("provider", usageProvider);
      if (usageCredential) params.set("credential_id", usageCredential);
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/usage?${params}`, { headers: headers() });
      if (res.ok) setUsage(await res.json());
    } catch { setUsage(null); }
    finally { setLoading(false); }
  };

  useEffect(() => { fetchConfig(); fetchCredentials(); }, []);
  useEffect(() => { if (tab === "usage") fetchUsage(); }, [tab, usageDays, usageProvider, usageCredential]);

  const maskKey = (provider: string, suffix: string) =>
    `${provider === "groq" ? "gsk_••••" : "AIza••••"}${suffix}`;

  const handleAdd = async () => {
    if (!formApiKey.trim()) { toast.error("API key is required"); return; }
    setSaving(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/byok`, {
        method: "POST",
        body: JSON.stringify({
          provider: formProvider,
          label: formLabel || `${providerLabel(formProvider)} key`,
          api_key: formApiKey.trim(),
          priority: formPriority,
          make_default: formMakeDefault,
        }),
        headers: headers(),
      });
      if (res.ok) {
        const data = await res.json();
        toast.success(`${providerLabel(formProvider)} credential saved`);
        setCredentials((prev) => [...prev, data.credential]);
        setDialogOpen(false);
        resetForm();
        fetchCredentials();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to save credential");
      }
    } catch { toast.error("Failed to save credential"); }
    finally { setSaving(false); }
  };

  const handleValidateSave = async () => {
    if (!formApiKey.trim()) { toast.error("API key is required"); return; }
    setValidating(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/byok/validate`, {
        method: "POST",
        body: JSON.stringify({ provider: formProvider, api_key: formApiKey.trim() }),
        headers: headers(),
      });
      if (res.ok) {
        const data = await res.json();
        toast.success(`Valid — ${data.available_models?.length ?? 0} model(s) available`);
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Validation failed");
      }
    } catch { toast.error("Could not reach provider"); }
    finally { setValidating(false); }
  };

  const handleSetDefault = async (id: number) => {
    setSaving(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/byok/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_default: true }),
        headers: headers(),
      });
      if (res.ok) { toast.success("Default credential updated"); fetchCredentials(); }
      else { toast.error("Failed to set default"); }
    } catch { toast.error("Failed to set default"); }
    finally { setSaving(false); }
  };

  const handleToggleStatus = async (id: number, status: string) => {
    setSaving(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/byok/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: status === "active" ? "paused" : "active" }),
        headers: headers(),
      });
      if (res.ok) { toast.success(status === "active" ? "Credential paused" : "Credential activated"); fetchCredentials(); }
      else { toast.error("Failed to change status"); }
    } catch { toast.error("Failed to change status"); }
    finally { setSaving(false); }
  };

  const handleRevalidate = async (id: number) => {
    setValidating(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/byok/${id}/validate`, {
        method: "POST", headers: headers(),
      });
      if (res.ok) { toast.success("Credential revalidated"); fetchCredentials(); }
      else { toast.error("Revalidation failed"); }
    } catch { toast.error("Revalidation failed"); }
    finally { setValidating(false); }
  };

  const handleDelete = async (id: number) => {
    if (!window.confirm("Delete this BYOK credential permanently?")) return;
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai-credentials/byok/${id}`, {
        method: "DELETE", headers: headers(),
      });
      if (res.ok) { toast.success("Credential deleted"); fetchCredentials(); }
      else { toast.error("Delete failed"); }
    } catch { toast.error("Delete failed"); }
    finally { setLoading(false); }
  };

  const copyMasked = (id: number, provider: string, suffix: string) => {
    navigator.clipboard.writeText(maskKey(provider, suffix));
    setCopiedId(id);
    toast.success("Masked key copied");
    setTimeout(() => setCopiedId(null), 2000);
  };

  const resetForm = () => {
    setFormProvider("groq");
    setFormLabel("");
    setFormApiKey("");
    setFormPriority(100);
    setFormMakeDefault(true);
    setShowSecret(false);
  };

  const providerRows = (provider: string) =>
    credentials.filter((c) => c.provider === provider);

  const filteredCredentials =
    providerFilter === "all"
      ? credentials
      : credentials.filter((c) => c.provider === providerFilter);

  const statusPill = (status: string) => {
    if (status === "active") {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
          Active
        </span>
      );
    }
    if (status === "paused") {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200">
          <span className="w-1.5 h-1.5 rounded-full bg-slate-400" />
          Paused
        </span>
      );
    }
    if (status === "rate_limited") {
      return (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-50 text-amber-700 border border-amber-200">
          <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
          Rate Limited
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200">
        <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
        Invalid
      </span>
    );
  };

  const eventStatusPill = (status: string) => {
    if (status === "success") {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
          Success
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200">
        {status}
      </span>
    );
  };

  return (
    <div className="premium-page premium-credentials-page space-y-6 max-w-7xl mx-auto">
      {/* Premium Header */}
      <div className="premium-page-hero relative overflow-hidden rounded-2xl border border-slate-200/80 bg-gradient-to-br from-white via-slate-50/60 to-indigo-50/40 p-6 shadow-sm">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div className="flex items-start gap-4">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-blue-600 text-white shadow-md shadow-indigo-500/20">
              <KeyRound className="h-6 w-6" />
            </div>
            <div>
              <div className="flex items-center gap-2.5 flex-wrap">
                <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                  AI Credentials
                </h1>
                <Badge variant="secondary" className="bg-indigo-50 text-indigo-700 border border-indigo-200/80 font-medium">
                  BYOK
                </Badge>
                <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 bg-emerald-50 border border-emerald-200/80 px-2 py-0.5 rounded-full">
                  <Lock className="w-3 h-3" /> AES-256 Encrypted
                </span>
              </div>
              <p className="mt-1 text-sm text-slate-600 max-w-2xl">
                Connect your own Groq and Gemini API keys. DataSpeakAI routes LLM generation through your keys first; platform-managed keys are only used as a fallback.
              </p>
            </div>
          </div>
          <Button
            onClick={() => setDialogOpen(true)}
            disabled={loading || saving}
            className="shrink-0 bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm shadow-indigo-600/20"
          >
            <Plus className="w-4 h-4 mr-1.5" /> Add Credential
          </Button>
        </div>
      </div>

      <Tabs value={tab} onValueChange={(v) => setTab(v as any)} className="w-full">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <TabsList className="bg-slate-100/80 p-1 rounded-xl border border-slate-200/60">
            <TabsTrigger value="credentials" className="rounded-lg px-4 py-1.5 text-sm font-medium data-[state=active]:bg-white data-[state=active]:shadow-sm">
              <KeyRound className="w-3.5 h-3.5 mr-1.5" /> Credentials
            </TabsTrigger>
            <TabsTrigger value="usage" className="rounded-lg px-4 py-1.5 text-sm font-medium data-[state=active]:bg-white data-[state=active]:shadow-sm">
              <BarChart3 className="w-3.5 h-3.5 mr-1.5" /> Usage &amp; Audit
            </TabsTrigger>
          </TabsList>
        </div>

        <TabsContent value="credentials" className="mt-5 space-y-6">
          {/* Provider Summary Cards */}
          <div className="grid gap-5 md:grid-cols-2">
            {PROVIDERS.map((provider) => {
              const rows = providerRows(provider);
              const configured = rows.length > 0;
              const active = rows.filter((r) => r.status === "active").length;
              const defaultKey = rows.find((r) => r.is_default);
              const maxKeys = config?.max_keys_per_provider ?? 10;

              return (
                <Card
                  key={provider}
                  className="overflow-hidden border-slate-200/80 shadow-sm hover:shadow-md transition-shadow bg-white"
                >
                  <CardHeader className="pb-3 border-b border-slate-100 bg-slate-50/40">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white border border-slate-200/80 shadow-xs">
                          <ProviderLogo provider={provider} size={22} />
                        </div>
                        <div>
                          <CardTitle className="text-base font-semibold text-slate-900">
                            {providerLabel(provider)}
                          </CardTitle>
                          <CardDescription className="text-xs text-slate-500">
                            {rows.length} of {maxKeys} keys configured
                          </CardDescription>
                        </div>
                      </div>
                      <span
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${
                          configured
                            ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                            : "bg-slate-100 text-slate-600 border-slate-200"
                        }`}
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${configured ? "bg-emerald-500" : "bg-slate-400"}`} />
                        {configured ? "Configured" : "Not Configured"}
                      </span>
                    </div>
                  </CardHeader>

                  <CardContent className="pt-4 space-y-4">
                    <div className="grid grid-cols-3 gap-3">
                      <div className="rounded-xl bg-slate-50/80 border border-slate-100 p-3">
                        <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Active</p>
                        <p className="mt-0.5 text-lg font-bold text-slate-900">{active}</p>
                      </div>
                      <div className="rounded-xl bg-slate-50/80 border border-slate-100 p-3">
                        <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Total</p>
                        <p className="mt-0.5 text-lg font-bold text-slate-900">{rows.length}</p>
                      </div>
                      <div className="rounded-xl bg-slate-50/80 border border-slate-100 p-3">
                        <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Default</p>
                        <p className="mt-0.5 text-xs font-semibold text-slate-800 truncate pt-1">
                          {defaultKey ? defaultKey.label : "—"}
                        </p>
                      </div>
                    </div>

                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full border-slate-200 hover:bg-slate-50 hover:text-indigo-600 font-medium"
                      onClick={() => {
                        setFormProvider(provider);
                        setDialogOpen(true);
                      }}
                    >
                      <Plus className="w-3.5 h-3.5 mr-1.5" /> Add {providerLabel(provider)} Key
                    </Button>
                  </CardContent>
                </Card>
              );
            })}
          </div>

          {/* Saved Credentials Table */}
          <Card className="border-slate-200/80 shadow-sm bg-white overflow-hidden">
            <CardHeader className="pb-4 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div>
                <CardTitle className="text-base font-semibold text-slate-900">
                  Saved Credentials
                </CardTitle>
                <CardDescription className="text-xs text-slate-500">
                  Manage priority, default routing, validation status, and lifecycle for your API keys.
                </CardDescription>
              </div>
              <div className="flex items-center gap-1.5 bg-slate-100/80 p-1 rounded-lg border border-slate-200/60">
                {(["all", ...PROVIDERS] as const).map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setProviderFilter(p)}
                    className={`px-3 py-1 rounded-md text-xs font-medium transition-colors ${
                      providerFilter === p
                        ? "bg-white text-slate-900 shadow-xs"
                        : "text-slate-600 hover:text-slate-900"
                    }`}
                  >
                    {p === "all" ? "All Providers" : providerLabel(p)}
                  </button>
                ))}
              </div>
            </CardHeader>

            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow className="bg-slate-50/60 hover:bg-slate-50/60">
                    <TableHead className="pl-6">Provider &amp; Label</TableHead>
                    <TableHead>Key</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Priority</TableHead>
                    <TableHead>Last Used</TableHead>
                    <TableHead className="text-right pr-6">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredCredentials.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={6} className="text-center py-12">
                        <div className="flex flex-col items-center justify-center text-slate-500">
                          <div className="h-12 w-12 rounded-full bg-slate-100 flex items-center justify-center mb-3">
                            <KeyRound className="w-5 h-5 text-slate-400" />
                          </div>
                          <p className="text-sm font-medium text-slate-700">No credentials saved yet</p>
                          <p className="text-xs text-slate-500 mt-1 mb-4">
                            Add a Groq or Gemini API key to route AI requests through your own quota.
                          </p>
                          <Button size="sm" onClick={() => setDialogOpen(true)}>
                            <Plus className="w-3.5 h-3.5 mr-1" /> Add Credential
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ) : (
                    filteredCredentials.map((row) => (
                      <TableRow key={row.id} className="hover:bg-slate-50/50 transition-colors">
                        <TableCell className="pl-6">
                          <div className="flex items-center gap-3">
                            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-50 border border-slate-200/70">
                              <ProviderLogo provider={row.provider as ByokProvider} size={16} />
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="font-medium text-sm text-slate-900 truncate max-w-[200px]">
                                  {row.label}
                                </span>
                                {row.is_default && (
                                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                                    <Star className="w-2.5 h-2.5 fill-indigo-600 text-indigo-600" /> Default
                                  </span>
                                )}
                              </div>
                              <p className="text-xs text-slate-500">{providerLabel(row.provider as ByokProvider)}</p>
                            </div>
                          </div>
                        </TableCell>
                        <TableCell>
                          <div className="inline-flex items-center gap-1.5 rounded-md bg-slate-100/80 px-2.5 py-1 border border-slate-200/60">
                            <code className="text-xs font-mono text-slate-700">
                              {maskKey(row.provider, row.suffix)}
                            </code>
                            <button
                              type="button"
                              onClick={() => copyMasked(row.id, row.provider, row.suffix)}
                              className="text-slate-400 hover:text-slate-700 transition-colors"
                              title="Copy masked key"
                            >
                              {copiedId === row.id ? (
                                <Check className="w-3.5 h-3.5 text-emerald-600" />
                              ) : (
                                <Copy className="w-3.5 h-3.5" />
                              )}
                            </button>
                          </div>
                        </TableCell>
                        <TableCell>{statusPill(row.status)}</TableCell>
                        <TableCell>
                          <span className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-slate-100 text-slate-700">
                            #{row.priority}
                          </span>
                        </TableCell>
                        <TableCell className="text-xs text-slate-500">
                          {row.last_used_at ? (
                            <span className="inline-flex items-center gap-1">
                              <Clock className="w-3 h-3 text-slate-400" />
                              {new Date(row.last_used_at).toLocaleDateString()}
                            </span>
                          ) : (
                            <span className="text-slate-400">Never used</span>
                          )}
                        </TableCell>
                        <TableCell className="text-right pr-6">
                          <div className="inline-flex items-center justify-end gap-1">
                            {!row.is_default && (
                              <Button
                                variant="ghost"
                                size="sm"
                                className="h-8 px-2.5 text-xs text-slate-600 hover:text-indigo-600"
                                onClick={() => handleSetDefault(row.id)}
                                title="Set as default"
                              >
                                Set Default
                              </Button>
                            )}
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => handleToggleStatus(row.id, row.status)}
                              className="h-8 w-8 text-slate-500 hover:text-slate-900"
                              title={row.status === "active" ? "Pause credential" : "Activate credential"}
                            >
                              {row.status === "active" ? (
                                <PauseIcon className="w-3.5 h-3.5" />
                              ) : (
                                <Play className="w-3.5 h-3.5" />
                              )}
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => handleRevalidate(row.id)}
                              className="h-8 w-8 text-slate-500 hover:text-indigo-600"
                              title="Revalidate key"
                            >
                              <RefreshCw className={`w-3.5 h-3.5 ${validating ? "animate-spin" : ""}`} />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => handleDelete(row.id)}
                              className="h-8 w-8 text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                              title="Delete credential"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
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
          {/* Filter Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200/80 bg-white p-3.5 shadow-xs">
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex items-center gap-2">
                <Label htmlFor="usage-days" className="text-xs font-medium text-slate-500">Period</Label>
                <Select value={String(usageDays)} onValueChange={(v) => setUsageDays(Number(v))}>
                  <SelectTrigger className="w-28 h-8 text-xs" id="usage-days">
                    <SelectValue placeholder="30 days" />
                  </SelectTrigger>
                  <SelectContent>
                    {[7, 30, 90].map((d) => (
                      <SelectItem key={d} value={String(d)}>{d} days</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="flex items-center gap-2">
                <Label htmlFor="usage-provider" className="text-xs font-medium text-slate-500">Provider</Label>
                <Select value={usageProvider || "all"} onValueChange={(v) => setUsageProvider(v === "all" ? "" : v)} disabled={loading}>
                  <SelectTrigger className="w-36 h-8 text-xs" id="usage-provider">
                    <SelectValue placeholder="All providers" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All Providers</SelectItem>
                    {PROVIDERS.map((p) => (
                      <SelectItem key={p} value={p}>{providerLabel(p)}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <Button variant="outline" size="sm" onClick={fetchUsage} disabled={loading} className="h-8 text-xs">
              {loading ? <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5 mr-1.5" />}
              Refresh
            </Button>
          </div>

          {usage ? (
            <>
              {/* KPI Stat Cards */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <StatCard
                  title="Total Requests"
                  value={usage.totals.requests}
                  sub={`Success rate ${usage.totals.success_rate}%`}
                  icon={<BarChart3 className="w-5 h-5 text-indigo-600" />}
                  accent="bg-indigo-50 border-indigo-100"
                />
                <StatCard
                  title="Total Tokens"
                  value={usage.totals.total_tokens.toLocaleString()}
                  sub={`In ${usage.totals.input_tokens.toLocaleString()} • Out ${usage.totals.output_tokens.toLocaleString()}`}
                  icon={<Zap className="w-5 h-5 text-amber-600" />}
                  accent="bg-amber-50 border-amber-100"
                />
                <StatCard
                  title="Est. Cost"
                  value={`$${(usage.totals.estimated_cost_microusd / 1e6).toFixed(4)}`}
                  sub={usage.totals.average_latency_ms ? `Avg ${usage.totals.average_latency_ms} ms` : "No latency data"}
                  icon={<Activity className="w-5 h-5 text-emerald-600" />}
                  accent="bg-emerald-50 border-emerald-100"
                />
                <StatCard
                  title="Failed Requests"
                  value={usage.totals.failed_requests}
                  sub="Errors in period"
                  icon={<AlertCircle className="w-5 h-5 text-rose-600" />}
                  accent="bg-rose-50 border-rose-100"
                />
              </div>

              {/* Chart & Managed Allowance */}
              <div className="grid gap-5 lg:grid-cols-3">
                <Card className="lg:col-span-2 border-slate-200/80 shadow-sm bg-white overflow-hidden">
                  <CardHeader className="pb-3 border-b border-slate-100">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="flex items-center gap-2.5">
                        <div className="flex h-8 w-8 items-center justify-center rounded-lg" style={{ backgroundColor: `${activeMetric.color}14` }}>
                          <BarChart3 className="w-4 h-4" style={{ color: activeMetric.color }} />
                        </div>
                        <div>
                          <CardTitle className="text-base font-semibold">Usage Trend</CardTitle>
                          <CardDescription className="text-xs">
                            Daily {activeMetric.label.toLowerCase()} over the last {usageDays} days
                          </CardDescription>
                        </div>
                      </div>
                      <div className="flex items-center gap-0.5 rounded-lg bg-slate-100/80 p-1">
                        {CHART_METRICS.map((m) => (
                          <button
                            key={m.key}
                            type="button"
                            onClick={() => setChartMetric(m.key)}
                            className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition-all ${
                              chartMetric === m.key
                                ? "bg-white text-slate-900 shadow-sm"
                                : "text-slate-500 hover:text-slate-700"
                            }`}
                          >
                            {m.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="pt-4">
                    <div className="mb-4 flex flex-wrap items-center gap-x-7 gap-y-3">
                      {[
                        { label: "Total", value: chartTotal },
                        { label: "Daily avg", value: chartAverage },
                        { label: "Peak day", value: chartPeak },
                      ].map((stat) => (
                        <div key={stat.label}>
                          <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">{stat.label}</p>
                          <p className="mt-0.5 text-lg font-bold leading-none text-slate-900">{activeMetric.format(stat.value)}</p>
                        </div>
                      ))}
                    </div>
                    {chartTotal === 0 ? (
                      <div className="flex h-[220px] flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/60 text-center">
                        <BarChart3 className="h-7 w-7 text-slate-300" />
                        <p className="mt-2 text-sm font-medium text-slate-600">No activity in this period</p>
                        <p className="mt-0.5 text-xs text-slate-400">Try a longer date range or a different provider.</p>
                      </div>
                    ) : (
                      <div className="h-[220px] w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <AreaChart data={chartData} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                            <defs>
                              <linearGradient id={activeMetric.gradientId} x1="0" y1="0" x2="0" y2="1">
                                <stop offset="0%" stopColor={activeMetric.color} stopOpacity={0.3} />
                                <stop offset="100%" stopColor={activeMetric.color} stopOpacity={0} />
                              </linearGradient>
                            </defs>
                            <CartesianGrid strokeDasharray="4 4" stroke="#eef2f7" vertical={false} />
                            <XAxis
                              dataKey="dateLabel"
                              tick={{ fontSize: 10, fill: "#94a3b8" }}
                              axisLine={false}
                              tickLine={false}
                              interval="preserveStartEnd"
                              minTickGap={24}
                              dy={8}
                            />
                            <YAxis
                              tick={{ fontSize: 10, fill: "#94a3b8" }}
                              axisLine={false}
                              tickLine={false}
                              allowDecimals={false}
                              tickFormatter={(value: number) => activeMetric.format(value)}
                              width={48}
                            />
                            <Tooltip
                              content={<UsageChartTooltip metric={activeMetric} />}
                              cursor={{ stroke: activeMetric.color, strokeWidth: 1, strokeDasharray: "4 4" }}
                            />
                            <ReferenceLine
                              y={chartAverage}
                              stroke="#cbd5e1"
                              strokeDasharray="5 5"
                              label={{ value: "avg", position: "insideTopRight", fill: "#94a3b8", fontSize: 10 }}
                            />
                            <Area
                              type="monotone"
                              dataKey={chartMetric}
                              name={activeMetric.label}
                              stroke={activeMetric.color}
                              strokeWidth={2.5}
                              fillOpacity={1}
                              fill={`url(#${activeMetric.gradientId})`}
                              dot={false}
                              activeDot={{ r: 5, strokeWidth: 2, stroke: "#ffffff", fill: activeMetric.color }}
                            />
                          </AreaChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </CardContent>
                </Card>

                <Card className="border-slate-200/80 shadow-sm bg-white flex flex-col justify-between">
                  <CardHeader className="pb-3 border-b border-slate-100">
                    <div className="flex items-center gap-2">
                      <Sparkles className="w-4 h-4 text-indigo-600" />
                      <CardTitle className="text-base font-semibold">Managed Allowance</CardTitle>
                    </div>
                    <CardDescription className="text-xs">
                      Platform fallback quota
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="pt-4 space-y-4">
                    <div className="space-y-2.5 text-sm">
                      <div className="flex justify-between items-center py-1 border-b border-slate-100">
                        <span className="text-slate-500">Plan</span>
                        <Badge variant="secondary" className="capitalize">{usage.managed_allowance.plan}</Badge>
                      </div>
                      <div className="flex justify-between items-center py-1 border-b border-slate-100">
                        <span className="text-slate-500">Used today</span>
                        <span className="font-semibold text-slate-900">{usage.managed_allowance.used}</span>
                      </div>
                      <div className="flex justify-between items-center py-1">
                        <span className="text-slate-500">Daily Limit</span>
                        <span className="font-semibold text-slate-900">{usage.managed_allowance.limit ?? "Unlimited"}</span>
                      </div>
                    </div>
                    <div className="rounded-xl bg-indigo-50/70 border border-indigo-100 p-3">
                      <p className="text-xs text-indigo-800 leading-relaxed">
                        BYOK calls use your own provider keys directly and never consume your managed platform allowance.
                      </p>
                    </div>
                  </CardContent>
                </Card>
              </div>

              {/* Key Breakdown */}
              <Card className="border-slate-200/80 shadow-sm bg-white overflow-hidden">
                <CardHeader className="pb-3 border-b border-slate-100">
                  <CardTitle className="text-base font-semibold">Key Breakdown</CardTitle>
                </CardHeader>
                <CardContent className="p-0">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-slate-50/60">
                        <TableHead className="pl-6">Key / Source</TableHead>
                        <TableHead>Provider</TableHead>
                        <TableHead>Requests</TableHead>
                        <TableHead>Tokens</TableHead>
                        <TableHead>Errors</TableHead>
                        <TableHead className="text-right pr-6">Quota</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {usage.by_key.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={6} className="text-center text-slate-500 text-sm py-8">
                            No usage data recorded for this period
                          </TableCell>
                        </TableRow>
                      ) : (
                        usage.by_key.map((b) => (
                          <TableRow key={`${b.key_source}:${b.provider}:${b.requests}`}>
                            <TableCell className="pl-6">
                              <div className="font-medium text-sm text-slate-900">{b.label}</div>
                              <div className="text-xs font-mono text-slate-500">{b.masked_key}</div>
                            </TableCell>
                            <TableCell className="text-sm">{providerLabel(b.provider as ByokProvider)}</TableCell>
                            <TableCell className="text-sm font-medium">{b.requests}</TableCell>
                            <TableCell className="text-sm">{b.tokens.toLocaleString()}</TableCell>
                            <TableCell className="text-sm">{b.errors}</TableCell>
                            <TableCell className="text-right pr-6">
                              <Badge variant={b.provider_quota.reported ? "default" : "secondary"}>
                                {b.provider_quota.reported ? "Reported" : "Not reported"}
                              </Badge>
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>

              {/* Recent Events */}
              <Card className="border-slate-200/80 shadow-sm bg-white overflow-hidden">
                <CardHeader className="pb-3 border-b border-slate-100">
                  <CardTitle className="text-base font-semibold">Recent Events</CardTitle>
                </CardHeader>
                <CardContent className="p-0">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-slate-50/60">
                        <TableHead className="pl-6">Time</TableHead>
                        <TableHead>Source</TableHead>
                        <TableHead>Provider</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Model</TableHead>
                        <TableHead>Tokens</TableHead>
                        <TableHead>Latency</TableHead>
                        <TableHead className="text-right pr-6">Error</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {usage.events.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={8} className="text-center text-slate-500 text-sm py-8">
                            No events recorded
                          </TableCell>
                        </TableRow>
                      ) : (
                        usage.events.map((e) => (
                          <TableRow key={e.id}>
                            <TableCell className="pl-6 text-xs text-slate-500 whitespace-nowrap">
                              {new Date(e.created_at).toLocaleString()}
                            </TableCell>
                            <TableCell className="text-xs font-medium capitalize text-slate-700">{e.key_source}</TableCell>
                            <TableCell className="text-xs text-slate-700">{providerLabel(e.provider as ByokProvider)}</TableCell>
                            <TableCell>{eventStatusPill(e.status)}</TableCell>
                            <TableCell className="text-xs font-mono text-slate-600 truncate max-w-[160px]">
                              {e.actual_model ?? e.requested_model ?? "—"}
                            </TableCell>
                            <TableCell className="text-xs text-slate-700">{e.total_tokens.toLocaleString()}</TableCell>
                            <TableCell className="text-xs text-slate-600">{e.latency_ms} ms</TableCell>
                            <TableCell className="text-right pr-6 text-xs">
                              {e.error_message ? (
                                <span className="text-rose-600 font-medium truncate max-w-[140px] inline-block" title={e.error_message}>
                                  {e.error_code ?? e.http_status}
                                </span>
                              ) : (
                                <span className="text-slate-400">—</span>
                              )}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            </>
          ) : (
            <Card className="border-slate-200/80 shadow-sm bg-white">
              <CardContent className="text-center py-14 text-slate-500">
                <ShieldCheck className="w-10 h-10 mx-auto mb-2.5 text-slate-300" />
                <p className="text-sm font-medium text-slate-700">No usage data yet</p>
                <p className="text-xs text-slate-500 mt-1">Usage metrics will appear once AI requests are processed.</p>
              </CardContent>
            </Card>
          )}
        </TabsContent>
      </Tabs>

      {/* Add Credential Dialog */}
      <Dialog open={dialogOpen} onOpenChange={(open) => { setDialogOpen(open); if (!open) resetForm(); }}>
        <DialogContent className="sm:max-w-[520px]">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-lg">
              <KeyRound className="w-5 h-5 text-indigo-600" />
              Add BYOK Credential
            </DialogTitle>
            <DialogDescription>
              Save an encrypted Groq or Gemini API key. The key is never shown again in plain text after saving.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => { e.preventDefault(); handleAdd(); }} className="space-y-4 pt-2">
            <div className="space-y-1.5">
              <Label>Provider</Label>
              <Select value={formProvider} onValueChange={(v) => setFormProvider(v as ByokProvider)}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={providerLabel(formProvider)} />
                </SelectTrigger>
                <SelectContent>
                  {PROVIDERS.map((p) => (
                    <SelectItem key={p} value={p}>
                      <div className="flex items-center gap-2">
                        <ProviderLogo provider={p} size={16} />
                        {providerLabel(p)}
                      </div>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>Label</Label>
              <Input
                placeholder={`e.g. Production ${providerLabel(formProvider)} key`}
                value={formLabel}
                onChange={(e) => setFormLabel(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <Label>API Key</Label>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-7 px-2 text-xs text-slate-500"
                  onClick={() => setShowSecret(!showSecret)}
                >
                  {showSecret ? <EyeOff className="w-3.5 h-3.5 mr-1" /> : <Eye className="w-3.5 h-3.5 mr-1" />}
                  {showSecret ? "Hide" : "Show"}
                </Button>
              </div>
              <div className="flex gap-2">
                <Input
                  type={showSecret ? "text" : "password"}
                  placeholder={formProvider === "groq" ? "gsk_…" : "AIza…"}
                  value={formApiKey}
                  onChange={(e) => setFormApiKey(e.target.value)}
                  className="font-mono text-sm"
                />
                <Button
                  type="button"
                  variant="outline"
                  onClick={handleValidateSave}
                  disabled={validating || !formApiKey.trim()}
                  className="shrink-0"
                >
                  {validating ? <Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" /> : <CheckCircle className="w-3.5 h-3.5 mr-1.5" />}
                  Validate
                </Button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4 items-center">
              <div className="space-y-1.5">
                <Label>Priority</Label>
                <Input
                  type="number"
                  min="1"
                  max="1000"
                  value={String(formPriority)}
                  onChange={(e) => setFormPriority(Number(e.target.value) || 100)}
                />
              </div>
              <div className="flex items-center gap-2.5 pt-5">
                <Switch checked={formMakeDefault} onCheckedChange={setFormMakeDefault} />
                <Label className="text-sm cursor-pointer">Set as default</Label>
              </div>
            </div>
            <div className="bg-amber-50/80 border border-amber-200/80 rounded-xl p-3 flex items-start gap-2.5">
              <Lock className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              <p className="text-xs text-amber-800 leading-relaxed">
                Keys are encrypted at rest with AES-256. Only the last 4 characters are displayed in the UI after saving.
              </p>
            </div>
            <DialogFooter className="pt-2">
              <Button type="button" variant="outline" onClick={() => { setDialogOpen(false); resetForm(); }}>
                Cancel
              </Button>
              <Button type="submit" disabled={saving || !formApiKey.trim()} className="bg-indigo-600 hover:bg-indigo-700 text-white">
                {saving ? "Saving…" : "Save Credential"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function StatCard({
  title,
  value,
  sub,
  icon,
  accent,
}: {
  title: string;
  value: React.ReactNode;
  sub?: string;
  icon: React.ReactElement;
  accent: string;
}) {
  return (
    <Card className="border-slate-200/80 shadow-sm bg-white">
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-xs font-medium text-slate-500">{title}</p>
            <p className="mt-1 text-2xl font-bold tracking-tight text-slate-900">{value}</p>
            {sub && <p className="text-xs text-slate-500 mt-1">{sub}</p>}
          </div>
          <div className={`p-2.5 rounded-xl border ${accent}`}>{icon}</div>
        </div>
      </CardContent>
    </Card>
  );
}
