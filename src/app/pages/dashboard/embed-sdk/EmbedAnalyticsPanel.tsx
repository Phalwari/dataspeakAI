import { useEffect, useState } from "react";
import { toast } from "sonner";
import { BarChart3, Check, Copy, Plus, Trash2, KeyRound, Code2 } from "lucide-react";
import { API_BASE_URL } from "../../../config/api";
import { Button } from "../../../components/ui/button";
import { Badge } from "../../../components/ui/badge";
import { Input } from "../../../components/ui/input";
import { Label } from "../../../components/ui/label";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "../../../components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../../components/ui/select";
import { ConfirmActionDialog } from "../../../components/ConfirmActionDialog";

export interface EmbedAnalyticsKeyItem {
  id: number;
  name: string;
  key_prefix: string;
  embed_key?: string | null;
  allowed_origins: string[];
  database_id: number | null;
  required_rls_claims: string[];
  enabled: boolean;
  rate_limit_per_min: number;
  last_used_at: string | null;
  created_at: string | null;
}

interface DatabaseOption {
  id: number;
  name: string;
}

interface EmbedAnalyticsPanelProps {
  databases: DatabaseOption[];
}

export function EmbedAnalyticsPanel({ databases }: EmbedAnalyticsPanelProps) {
  const [keys, setKeys] = useState<EmbedAnalyticsKeyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newSecret, setNewSecret] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [snippetKey, setSnippetKey] = useState<EmbedAnalyticsKeyItem | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<EmbedAnalyticsKeyItem | null>(null);

  const [name, setName] = useState("");
  const [originsText, setOriginsText] = useState("");
  const [claimsText, setClaimsText] = useState("customer_org_id");
  const [databaseId, setDatabaseId] = useState<string>(databases[0] ? String(databases[0].id) : "");
  const [rateLimit, setRateLimit] = useState("60");

  const token = localStorage.getItem("token") || "";
  const authHeaders = {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
  };

  const loadKeys = async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/embed/keys`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        setKeys(await res.json());
      } else {
        toast.error("Failed to load embed analytics keys");
      }
    } catch {
      toast.error("Unable to reach embed analytics API");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadKeys();
  }, []);

  const copyText = async (text: string, id: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      toast.success("Copied to clipboard");
      setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1800);
    } catch {
      toast.error("Clipboard copy failed");
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const origins = originsText
      .split(/[\n,]/)
      .map((s) => s.trim())
      .filter(Boolean);
    const requiredClaims = claimsText
      .split(/[\n,]/)
      .map((s) => s.trim())
      .filter(Boolean);

    if (!name.trim() || origins.length === 0) {
      toast.error("Provide a key name and at least one allowed origin.");
      return;
    }

    setCreating(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/embed/keys`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          name: name.trim(),
          allowed_origins: origins,
          database_id: databaseId ? Number(databaseId) : null,
          required_rls_claims: requiredClaims,
          rate_limit_per_min: Math.max(1, Number(rateLimit) || 60),
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Failed to create key" }));
        toast.error(err?.detail || "Failed to create embed key");
        return;
      }
      const created: EmbedAnalyticsKeyItem = await res.json();
      setNewSecret(created.embed_key || null);
      setKeys((prev) => [created, ...prev]);
      setName("");
      setOriginsText("");
      toast.success("Embed analytics key created");
    } catch {
      toast.error("Network error creating embed key");
    } finally {
      setCreating(false);
    }
  };

  const handleToggleEnabled = async (item: EmbedAnalyticsKeyItem) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/embed/keys/${item.id}`, {
        method: "PATCH",
        headers: authHeaders,
        body: JSON.stringify({ enabled: !item.enabled }),
      });
      if (!res.ok) {
        toast.error("Failed to update key status");
        return;
      }
      const updated: EmbedAnalyticsKeyItem = await res.json();
      setKeys((prev) => prev.map((k) => (k.id === updated.id ? updated : k)));
      toast.success(updated.enabled ? "Embed key enabled" : "Embed key paused");
    } catch {
      toast.error("Network error updating embed key");
    }
  };

  const handleRevoke = async () => {
    if (!revokeTarget) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/embed/keys/${revokeTarget.id}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        toast.error("Failed to revoke embed key");
        return;
      }
      setKeys((prev) => prev.filter((k) => k.id !== revokeTarget.id));
      toast.success(`Revoked "${revokeTarget.name}"`);
    } catch {
      toast.error("Network error revoking embed key");
    } finally {
      setRevokeTarget(null);
    }
  };

  const buildCurlSnippet = (k: EmbedAnalyticsKeyItem) =>
    `curl -X POST "${API_BASE_URL}/api/embed/sessions" \\\n  -H "X-Embed-Key: ${k.key_prefix}..." \\\n  -H "Content-Type: application/json" \\\n  -d '{"origin":"${k.allowed_origins[0] ?? "https://app.customer.com"}","rls_context":{${k.required_rls_claims.map((c) => `"${c}":"<value>"`).join(",")}}}'`;

  const buildHtmlSnippet = () =>
    `<script src="${API_BASE_URL.replace(/\/api$/, "")}/embed.js" defer></script>\n<dataspeak-kpi-dashboard api-base="${API_BASE_URL}" session-token="<SESSION_TOKEN>"></dataspeak-kpi-dashboard>\n<dataspeak-ask-bar api-base="${API_BASE_URL}" session-token="<SESSION_TOKEN>"></dataspeak-ask-bar>`;

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border border-border rounded-lg bg-card p-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-primary" />
            <h3 className="text-sm font-semibold text-foreground">Embed BI SDK Keys</h3>
            <Badge variant="outline" className="text-xs font-mono tabular-nums">
              {keys.length}
            </Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            Server-to-server <code className="font-mono">ek_live_...</code> keys that mint short-lived HMAC sessions bound to required RLS claims for white-label dashboards.
          </p>
        </div>
        <Button
          size="sm"
          className="gap-1.5 shrink-0"
          onClick={() => {
            setNewSecret(null);
            setCreateOpen(true);
          }}
        >
          <Plus className="w-3.5 h-3.5" />
          New Embed Key
        </Button>
      </div>

      {loading ? (
        <div className="border border-border rounded-lg bg-card p-6 text-xs text-muted-foreground">
          Loading embed keys…
        </div>
      ) : keys.length === 0 ? (
        <div className="border border-dashed border-border rounded-lg bg-card p-8 text-center space-y-2">
          <KeyRound className="w-5 h-5 mx-auto text-muted-foreground" />
          <p className="text-sm font-medium text-foreground">No embed analytics keys yet</p>
          <p className="text-xs text-muted-foreground max-w-md mx-auto">
            Create a key to embed Shadow-DOM KPI dashboards and Ask Your Data bars inside your customer-facing SaaS app.
          </p>
        </div>
      ) : (
        <div className="border border-border rounded-lg bg-card overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/40 text-left text-muted-foreground">
                <th className="py-2.5 px-3 font-medium">Name / Prefix</th>
                <th className="py-2.5 px-3 font-medium">Allowed Origins</th>
                <th className="py-2.5 px-3 font-medium">Required RLS Claims</th>
                <th className="py-2.5 px-3 font-medium text-right">Limit / min</th>
                <th className="py-2.5 px-3 font-medium">Status</th>
                <th className="py-2.5 px-3 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {keys.map((item) => (
                <tr key={item.id} className="border-b border-border last:border-0 hover:bg-muted/20">
                  <td className="py-3 px-3">
                    <div className="font-medium text-foreground">{item.name}</div>
                    <div className="font-mono text-muted-foreground">{item.key_prefix}…</div>
                  </td>
                  <td className="py-3 px-3">
                    <div className="flex flex-wrap gap-1">
                      {item.allowed_origins.map((origin) => (
                        <Badge key={origin} variant="outline" className="font-mono text-[11px]">
                          {origin}
                        </Badge>
                      ))}
                    </div>
                  </td>
                  <td className="py-3 px-3">
                    <div className="flex flex-wrap gap-1">
                      {item.required_rls_claims.length === 0 ? (
                        <span className="text-muted-foreground">None</span>
                      ) : (
                        item.required_rls_claims.map((claim) => (
                          <Badge key={claim} variant="secondary" className="font-mono text-[11px]">
                            {claim}
                          </Badge>
                        ))
                      )}
                    </div>
                  </td>
                  <td className="py-3 px-3 text-right font-mono tabular-nums text-foreground">
                    {item.rate_limit_per_min}
                  </td>
                  <td className="py-3 px-3">
                    <Badge
                      variant="outline"
                      className={
                        item.enabled
                          ? "border-primary/40 text-primary bg-primary/5"
                          : "border-border text-muted-foreground"
                      }
                    >
                      {item.enabled ? "Active" : "Paused"}
                    </Badge>
                  </td>
                  <td className="py-3 px-3">
                    <div className="flex items-center justify-end gap-1.5">
                      <Button
                        variant="outline"
                        size="sm"
                        className="h-7 px-2 text-xs gap-1"
                        onClick={() => setSnippetKey(item)}
                      >
                        <Code2 className="w-3 h-3" />
                        Snippet
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        className="h-7 px-2 text-xs"
                        onClick={() => handleToggleEnabled(item)}
                      >
                        {item.enabled ? "Pause" : "Enable"}
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 px-2 text-destructive hover:text-destructive"
                        aria-label={`Revoke ${item.name}`}
                        onClick={() => setRevokeTarget(item)}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Create Embed Analytics Key</DialogTitle>
            <DialogDescription>
              The plaintext key is shown once on creation. Store it only in your backend service—never ship it to browser code.
            </DialogDescription>
          </DialogHeader>

          {newSecret ? (
            <div className="space-y-3">
              <div className="rounded-lg border border-primary/40 bg-primary/5 p-3 space-y-2">
                <p className="text-xs font-semibold text-foreground">Copy your new embed key now</p>
                <div className="flex items-center gap-2">
                  <code className="flex-1 text-xs font-mono bg-background border border-border rounded px-2.5 py-2 break-all text-foreground">
                    {newSecret}
                  </code>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => copyText(newSecret, "new-secret")}
                    className="shrink-0 gap-1"
                  >
                    {copiedId === "new-secret" ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                    Copy
                  </Button>
                </div>
              </div>
              <DialogFooter>
                <Button onClick={() => setCreateOpen(false)}>Done</Button>
              </DialogFooter>
            </div>
          ) : (
            <form onSubmit={handleCreate} className="space-y-3">
              <div className="space-y-1.5">
                <Label htmlFor="embed-key-name">Key Name</Label>
                <Input
                  id="embed-key-name"
                  placeholder="e.g. Customer Portal Production"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="embed-origins">Allowed Origins (comma or newline separated)</Label>
                <Input
                  id="embed-origins"
                  placeholder="https://app.customer.com"
                  value={originsText}
                  onChange={(e) => setOriginsText(e.target.value)}
                  required
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="embed-db">Database Connection</Label>
                  <Select value={databaseId} onValueChange={setDatabaseId}>
                    <SelectTrigger id="embed-db">
                      <SelectValue placeholder="Select database" />
                    </SelectTrigger>
                    <SelectContent>
                      {databases.map((db) => (
                        <SelectItem key={db.id} value={String(db.id)}>
                          {db.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="embed-rate">Rate Limit (req / min)</Label>
                  <Input
                    id="embed-rate"
                    type="number"
                    min={1}
                    max={6000}
                    className="tabular-nums font-mono"
                    value={rateLimit}
                    onChange={(e) => setRateLimit(e.target.value)}
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="embed-claims">Required RLS Claims (comma separated)</Label>
                <Input
                  id="embed-claims"
                  placeholder="customer_org_id"
                  className="font-mono text-xs"
                  value={claimsText}
                  onChange={(e) => setClaimsText(e.target.value)}
                />
              </div>
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={creating}>
                  {creating ? "Creating…" : "Create Key"}
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(snippetKey)} onOpenChange={(open) => !open && setSnippetKey(null)}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Integration Snippet — {snippetKey?.name}</DialogTitle>
            <DialogDescription>
              Mint a short-lived session token from your backend, then mount the Shadow-DOM custom elements in your frontend.
            </DialogDescription>
          </DialogHeader>
          {snippetKey && (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <Label className="text-xs">1. Server-to-Server Session Exchange</Label>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-6 px-2 text-xs gap-1"
                    onClick={() => copyText(buildCurlSnippet(snippetKey), "curl")}
                  >
                    <Copy className="w-3 h-3" /> Copy
                  </Button>
                </div>
                <pre className="text-xs font-mono bg-muted border border-border rounded-lg p-3 overflow-x-auto text-foreground">
                  {buildCurlSnippet(snippetKey)}
                </pre>
              </div>
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <Label className="text-xs">2. Shadow-DOM Web Components (HTML)</Label>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="h-6 px-2 text-xs gap-1"
                    onClick={() => copyText(buildHtmlSnippet(), "html")}
                  >
                    <Copy className="w-3 h-3" /> Copy
                  </Button>
                </div>
                <pre className="text-xs font-mono bg-muted border border-border rounded-lg p-3 overflow-x-auto text-foreground">
                  {buildHtmlSnippet()}
                </pre>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={Boolean(revokeTarget)}
        onOpenChange={(open) => !open && setRevokeTarget(null)}
        title={`Revoke "${revokeTarget?.name ?? ""}"?`}
        description="Any backend service using this embed key will immediately lose the ability to mint new analytics sessions, and active embed tokens signed for this key will fail on their next request."
        confirmLabel="Revoke Key"
        variant="destructive"
        onConfirm={handleRevoke}
      />
    </div>
  );
}
