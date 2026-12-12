import { useEffect, useState } from "react";
import { RefreshCw, ShoppingBag, Unlink, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "../../components/ui/dialog";

export interface ConnectorSyncRun {
  id: number;
  installation_id: number;
  sync_type: string;
  status: string;
  records_synced: number;
  error_detail?: string | null;
  started_at: string;
  finished_at?: string | null;
}

export interface ConnectorInstallation {
  id: number;
  tenant_id: number;
  provider: string;
  external_account_id: string;
  status: string;
  database_connection_id?: number | null;
  token_suffix?: string | null;
  last_sync_at?: string | null;
  created_at: string;
  last_run?: ConnectorSyncRun | null;
}

const SHOP_DOMAIN_REGEX = /^[a-z0-9-]+\.myshopify\.com$/;

export function normalizeShopDomain(input: string): string {
  return input
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, "")
    .replace(/\/+$/, "");
}

export function isValidShopDomain(input: string): boolean {
  return SHOP_DOMAIN_REGEX.test(normalizeShopDomain(input));
}

export function buildShopifyConnectPayload(params: {
  shopDomain: string;
  accessToken: string;
  webhookSecret?: string;
}) {
  const payload: {
    shop_domain: string;
    access_token: string;
    webhook_secret?: string;
  } = {
    shop_domain: normalizeShopDomain(params.shopDomain),
    access_token: params.accessToken.trim(),
  };
  const wh = (params.webhookSecret || "").trim();
  if (wh) {
    payload.webhook_secret = wh;
  }
  return payload;
}

export function formatSyncStatus(inst: ConnectorInstallation): string {
  if (inst.last_run) {
    return `${inst.last_run.status} (${inst.last_run.records_synced} records)`;
  }
  if (inst.last_sync_at) {
    return `Last synced ${new Date(inst.last_sync_at).toLocaleString()}`;
  }
  return inst.status === "active" ? "Connected — awaiting first sync" : inst.status;
}

export function ShopifyConnectorCard({
  canManageSources,
  onSynced,
  refreshKey = 0,
  onInstallationsChange,
}: {
  canManageSources: boolean;
  onSynced: () => void;
  /** Change it to reload the installations, e.g. after a database delete disconnected one. */
  refreshKey?: number;
  onInstallationsChange?: (installations: ConnectorInstallation[]) => void;
}) {
  const [installations, setInstallations] = useState<ConnectorInstallation[]>([]);
  const [modalOpen, setModalOpen] = useState(false);
  const [shopDomain, setShopDomain] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [syncingId, setSyncingId] = useState<number | null>(null);

  const loadInstallations = async () => {
    const token = localStorage.getItem("token");
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/connectors`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        const list = Array.isArray(data) ? data : [];
        setInstallations(list);
        onInstallationsChange?.(list);
      }
    } catch {
      // ignore initial load error
    }
  };

  useEffect(() => {
    if (canManageSources) {
      loadInstallations();
    }
  }, [canManageSources, refreshKey]);

  if (!canManageSources) {
    return null;
  }

  const activeInstalls = installations.filter((i) => i.provider === "shopify" && i.status === "active");

  const handleOAuthStart = async () => {
    if (!isValidShopDomain(shopDomain)) {
      toast.error("Enter a valid <store>.myshopify.com domain first.");
      return;
    }
    const token = localStorage.getItem("token");
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/connectors/shopify/oauth/start?shop=${encodeURIComponent(
          normalizeShopDomain(shopDomain)
        )}`,
        { headers: { Authorization: `Bearer ${token}` } }
      );
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.authorize_url) {
        toast.error(data.detail || "Unable to start Shopify OAuth");
        return;
      }
      window.location.href = data.authorize_url;
    } catch {
      toast.error("Failed to start Shopify OAuth");
    }
  };

  const handleCustomConnect = async () => {
    if (!isValidShopDomain(shopDomain)) {
      toast.error("Enter a valid <store>.myshopify.com domain.");
      return;
    }
    if (!accessToken.trim()) {
      toast.error("Admin Access Token (shpat_...) is required.");
      return;
    }
    setSubmitting(true);
    const token = localStorage.getItem("token");
    try {
      const res = await fetch(`${API_BASE_URL}/api/connectors/shopify/connect`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(
          buildShopifyConnectPayload({ shopDomain, accessToken, webhookSecret })
        ),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to connect Shopify store");
        return;
      }
      toast.success(`Connected ${data.external_account_id}`);
      setModalOpen(false);
      setAccessToken("");
      setWebhookSecret("");
      await loadInstallations();
      onSynced();
    } catch {
      toast.error("Failed to connect Shopify store");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSyncNow = async (installationId: number) => {
    setSyncingId(installationId);
    const token = localStorage.getItem("token");
    try {
      const res = await fetch(`${API_BASE_URL}/api/connectors/${installationId}/sync`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to trigger sync");
        return;
      }
      toast.success("Shopify sync queued");
      await loadInstallations();
      onSynced();
    } catch {
      toast.error("Failed to trigger sync");
    } finally {
      setSyncingId(null);
    }
  };

  const handleDisconnect = async (installationId: number) => {
    const token = localStorage.getItem("token");
    try {
      const res = await fetch(`${API_BASE_URL}/api/connectors/${installationId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        toast.success("Shopify store disconnected", {
          description: "Syncing has stopped. The synced data stays as a database; delete that database to remove it.",
        });
        await loadInstallations();
        onSynced();
      } else {
        toast.error("Failed to disconnect store");
      }
    } catch {
      toast.error("Failed to disconnect store");
    }
  };

  return (
    <Card className="bg-card text-card-foreground border-border">
      <CardHeader className="flex flex-row items-center justify-between gap-4 pb-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
            <ShoppingBag className="h-5 w-5" />
          </div>
          <div>
            <CardTitle className="text-base font-semibold text-foreground">
              Shopify E-Commerce Connector
            </CardTitle>
            <p className="text-xs text-muted-foreground">
              Sync orders, customers, products &amp; inventory into an isolated BI warehouse and enable live order lookup.
            </p>
          </div>
        </div>
        <Button onClick={() => setModalOpen(true)} variant="outline">
          <ShoppingBag className="mr-2 h-4 w-4" />
          Connect Shopify
        </Button>
      </CardHeader>

      {activeInstalls.length > 0 && (
        <CardContent className="space-y-3 pt-0">
          {activeInstalls.map((inst) => (
            <div
              key={inst.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-background/60 p-3"
            >
              <div>
                <div className="text-sm font-medium text-foreground">
                  {inst.external_account_id}
                  {inst.token_suffix ? (
                    <span className="ml-2 text-xs text-muted-foreground">
                      (••••{inst.token_suffix})
                    </span>
                  ) : null}
                </div>
                <div className="text-xs text-muted-foreground">{formatSyncStatus(inst)}</div>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={syncingId === inst.id}
                  onClick={() => handleSyncNow(inst.id)}
                >
                  <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${syncingId === inst.id ? "animate-spin" : ""}`} />
                  Sync Now
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="text-destructive hover:text-destructive"
                  onClick={() => handleDisconnect(inst.id)}
                >
                  <Unlink className="mr-1.5 h-3.5 w-3.5" />
                  Disconnect
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      )}

      <Dialog open={modalOpen} onOpenChange={setModalOpen}>
        <DialogContent className="bg-card text-card-foreground border-border">
          <DialogHeader>
            <DialogTitle>Connect Shopify Store</DialogTitle>
            <DialogDescription>
              Connect via Shopify OAuth 2.0 or a Custom App Admin API token (shpat_...).
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4 py-2">
            <div className="space-y-1.5">
              <Label htmlFor="shopify-domain">Shop Domain</Label>
              <Input
                id="shopify-domain"
                placeholder="northstar.myshopify.com"
                value={shopDomain}
                onChange={(e) => setShopDomain(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="shopify-token">Admin Access Token</Label>
              <Input
                id="shopify-token"
                type="password"
                placeholder="shpat_..."
                value={accessToken}
                onChange={(e) => setAccessToken(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="shopify-webhook-secret">Webhook Secret (optional)</Label>
              <Input
                id="shopify-webhook-secret"
                type="password"
                placeholder="Optional signing secret for webhooks"
                value={webhookSecret}
                onChange={(e) => setWebhookSecret(e.target.value)}
              />
            </div>
          </div>
          <DialogFooter className="flex flex-wrap justify-between gap-2">
            <Button type="button" variant="outline" onClick={handleOAuthStart}>
              <ExternalLink className="mr-1.5 h-4 w-4" />
              Connect with OAuth
            </Button>
            <Button type="button" disabled={submitting} onClick={handleCustomConnect}>
              {submitting ? "Connecting..." : "Save & Connect"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
