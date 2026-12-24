import { useCallback, useEffect, useState } from "react";
import { Cloud, Plus, RefreshCw, Trash2, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../../config/api";
import { Badge } from "../../../components/ui/badge";
import { Button } from "../../../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../../components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "../../../components/ui/dialog";
import { Input } from "../../../components/ui/input";
import { Label } from "../../../components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../../components/ui/select";

export interface KnowledgeSource {
  id: number;
  tenant_id: number;
  provider: string;
  display_name: string;
  external_workspace_id?: string | null;
  has_credentials: boolean;
  config_json?: Record<string, any> | null;
  delta_cursor?: Record<string, any> | null;
  sync_status: string;
  last_synced_at?: string | null;
  last_error?: string | null;
  documents_synced_count: number;
  enabled: boolean;
}

const PROVIDER_LABELS: Record<string, string> = {
  google_drive: "Google Drive",
  sharepoint: "SharePoint / OneDrive",
  notion: "Notion",
  confluence: "Confluence",
  s3: "Amazon S3",
};

export function LiveSourcesPanel() {
  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [loading, setLoading] = useState(false);
  const [syncingId, setSyncingId] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [provider, setProvider] = useState("google_drive");
  const [displayName, setDisplayName] = useState("");
  const [workspaceId, setWorkspaceId] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");
  const [creating, setCreating] = useState(false);

  const fetchSources = useCallback(async () => {
    const token = localStorage.getItem("token");
    if (!token) return;
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/knowledge-sync/sources`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setSources(Array.isArray(data) ? data : []);
      }
    } catch {
      // Non-blocking
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSources();
  }, [fetchSources]);

  const handleConnect = async () => {
    if (!displayName.trim()) {
      toast.error("Please enter a display name");
      return;
    }
    const token = localStorage.getItem("token");
    setCreating(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/knowledge-sync/sources`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          provider,
          display_name: displayName.trim(),
          external_workspace_id: workspaceId.trim() || null,
          credentials: webhookSecret.trim() ? { webhook_secret: webhookSecret.trim() } : null,
        }),
      });
      if (res.ok) {
        toast.success("Live source connected");
        setOpen(false);
        setDisplayName("");
        setWorkspaceId("");
        setWebhookSecret("");
        await fetchSources();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to connect source");
      }
    } finally {
      setCreating(false);
    }
  };

  const handleSyncNow = async (sourceId: number) => {
    const token = localStorage.getItem("token");
    setSyncingId(sourceId);
    try {
      const res = await fetch(`${API_BASE_URL}/api/knowledge-sync/sources/${sourceId}/sync`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        toast.success(
          `Sync ${data.status}: ${data.documents_upserted || 0} upserted, ${data.documents_deleted || 0} purged`
        );
        await fetchSources();
      } else {
        toast.error("Sync failed");
      }
    } finally {
      setSyncingId(null);
    }
  };

  const handleDisconnect = async (sourceId: number) => {
    const token = localStorage.getItem("token");
    const res = await fetch(`${API_BASE_URL}/api/knowledge-sync/sources/${sourceId}`, {
      method: "DELETE",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      toast.success("Source disconnected and synced documents purged");
      await fetchSources();
    } else {
      toast.error("Failed to disconnect source");
    }
  };

  return (
    <Card className="mt-6" data-testid="live-sources-panel">
      <CardHeader className="flex flex-row items-center justify-between gap-4">
        <div>
          <CardTitle className="flex items-center gap-2 text-base">
            <Cloud className="w-4 h-4 text-blue-600" />
            Live Sources (Zero-Upload Sync)
          </CardTitle>
          <CardDescription>
            Incrementally sync Google Drive, SharePoint, Notion, Confluence, and S3 with mirrored source ACLs.
          </CardDescription>
        </div>
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogTrigger asChild>
            <Button size="sm" className="gap-1.5">
              <Plus className="w-3.5 h-3.5" />
              Connect Source
            </Button>
          </DialogTrigger>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Connect Live Knowledge Source</DialogTitle>
              <DialogDescription>
                Credentials are encrypted at rest. Empty ACLs on synced documents fail closed automatically.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-4 py-2">
              <div className="space-y-1.5">
                <Label>Provider</Label>
                <Select value={provider} onValueChange={setProvider}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {Object.entries(PROVIDER_LABELS).map(([key, label]) => (
                      <SelectItem key={key} value={key}>
                        {label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label>Display Name</Label>
                <Input
                  placeholder="e.g., Engineering Drive"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Workspace / Drive / Bucket ID (optional)</Label>
                <Input
                  placeholder="e.g., drive-abc-123"
                  value={workspaceId}
                  onChange={(e) => setWorkspaceId(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Webhook Secret (optional)</Label>
                <Input
                  type="password"
                  placeholder="HMAC-SHA256 signing secret"
                  value={webhookSecret}
                  onChange={(e) => setWebhookSecret(e.target.value)}
                />
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button onClick={handleConnect} disabled={creating}>
                {creating ? "Connecting..." : "Connect"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </CardHeader>
      <CardContent>
        {loading && sources.length === 0 ? (
          <p className="text-sm text-muted-foreground">Loading live sources...</p>
        ) : sources.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No live sources connected yet. Connect a cloud repository to keep RAG continuously fresh.
          </p>
        ) : (
          <div className="space-y-3">
            {sources.map((src) => (
              <div
                key={src.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-sm">{src.display_name}</span>
                    <Badge variant="outline" className="text-xs">
                      {PROVIDER_LABELS[src.provider] || src.provider}
                    </Badge>
                    <Badge
                      variant={src.sync_status === "error" ? "destructive" : "secondary"}
                      className="text-xs capitalize"
                    >
                      {src.sync_status}
                    </Badge>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {src.documents_synced_count} synced docs · Last sync:{" "}
                    {src.last_synced_at ? new Date(src.last_synced_at).toLocaleString() : "Never"}
                  </p>
                  {src.last_error && (
                    <p className="flex items-center gap-1 text-xs text-red-600">
                      <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                      {src.last_error}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleSyncNow(src.id)}
                    disabled={syncingId === src.id}
                    className="gap-1.5 text-xs"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${syncingId === src.id ? "animate-spin" : ""}`} />
                    Sync Now
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="text-red-500 hover:text-red-600"
                    onClick={() => handleDisconnect(src.id)}
                    aria-label={`Disconnect ${src.display_name}`}
                  >
                    <Trash2 className="w-4 h-4" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
