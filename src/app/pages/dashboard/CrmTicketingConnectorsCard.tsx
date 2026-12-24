import { useCallback, useEffect, useState } from "react";
import { Plug, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../../components/ui/dialog";
import { API_BASE_URL } from "../../config/api";

interface ConnectorInstall {
  id: number;
  provider: string;
  external_account_id: string;
  status: string;
}

const PROVIDERS = [
  { id: "zendesk", label: "Zendesk", desc: "Tickets & users sync + transcript escalation", accountLabel: "Subdomain" },
  { id: "jira", label: "Jira", desc: "Issues & projects sync + governed issue create", accountLabel: "Site Domain" },
  { id: "hubspot", label: "HubSpot", desc: "Contacts, companies & deals + CRM notes", accountLabel: "Portal ID" },
  { id: "salesforce", label: "Salesforce", desc: "Accounts, contacts & opportunities + lookup", accountLabel: "Org ID" },
] as const;

export function CrmTicketingConnectorsCard({
  canManageSources,
  onSynced,
}: {
  canManageSources: boolean;
  onSynced?: () => void;
}) {
  const [installs, setInstalls] = useState<ConnectorInstall[]>([]);
  const [activeProvider, setActiveProvider] = useState<(typeof PROVIDERS)[number] | null>(null);
  const [accountId, setAccountId] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [email, setEmail] = useState("");
  const [webhookSecret, setWebhookSecret] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    if (!canManageSources) return;
    const token = localStorage.getItem("token");
    if (!token) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/connectors`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setInstalls(Array.isArray(data) ? data : []);
      }
    } catch {
      // ignore initial fetch error
    }
  }, [canManageSources]);

  useEffect(() => {
    load();
  }, [load]);

  if (!canManageSources) return null;

  const handleConnect = async () => {
    if (!activeProvider || !accountId.trim() || !accessToken.trim()) {
      toast.error("Account identifier and access token are required.");
      return;
    }
    const token = localStorage.getItem("token");
    setSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/connectors/${activeProvider.id}/connect`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          account_identifier: accountId.trim(),
          access_token: accessToken.trim(),
          email: email.trim() || undefined,
          webhook_secret: webhookSecret.trim() || undefined,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || `Failed to connect ${activeProvider.label}`);
        return;
      }
      toast.success(`${activeProvider.label} connected`);
      setActiveProvider(null);
      setAccountId("");
      setAccessToken("");
      setEmail("");
      setWebhookSecret("");
      await load();
      onSynced?.();
    } catch {
      toast.error(`Failed to connect ${activeProvider.label}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSync = async (id: number) => {
    const token = localStorage.getItem("token");
    try {
      const res = await fetch(`${API_BASE_URL}/api/connectors/${id}/sync?sync_type=incremental`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        toast.error("Failed to queue connector sync");
        return;
      }
      toast.success("Connector sync queued");
      onSynced?.();
    } catch {
      toast.error("Failed to queue connector sync");
    }
  };

  return (
    <>
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base flex items-center gap-2">
            <Plug className="w-4 h-4 text-primary" />
            CRM &amp; Ticketing Connectors
          </CardTitle>
          <CardDescription>
            Sync support and CRM records into isolated warehouses with PII tagging and governed actions.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {PROVIDERS.map((p) => {
              const active = installs.find((i) => i.provider === p.id && i.status === "active");
              return (
                <div key={p.id} className="rounded-lg border border-border bg-card p-3 flex flex-col justify-between gap-2">
                  <div>
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium">{p.label}</span>
                      {active && (
                        <span className="text-xs px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                          Active
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">{p.desc}</p>
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" variant="outline" className="flex-1" onClick={() => setActiveProvider(p)}>
                      {active ? "Reconnect" : "Connect"}
                    </Button>
                    {active && (
                      <Button size="sm" variant="ghost" onClick={() => handleSync(active.id)} aria-label={`Sync ${p.label}`}>
                        <RefreshCw className="w-3.5 h-3.5" />
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>

      <Dialog open={Boolean(activeProvider)} onOpenChange={(open) => !open && setActiveProvider(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Connect {activeProvider?.label}</DialogTitle>
            <DialogDescription>Credentials are encrypted at rest using Fernet.</DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <input
              type="text"
              placeholder={activeProvider?.accountLabel || "Account Identifier"}
              value={accountId}
              onChange={(e) => setAccountId(e.target.value)}
              className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground"
            />
            <input
              type="password"
              placeholder="Access Token / API Key"
              value={accessToken}
              onChange={(e) => setAccessToken(e.target.value)}
              className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground"
            />
            <input
              type="email"
              placeholder="Admin Email (optional)"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground"
            />
            <input
              type="password"
              placeholder="Webhook Signing Secret (optional)"
              value={webhookSecret}
              onChange={(e) => setWebhookSecret(e.target.value)}
              className="w-full rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground"
            />
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setActiveProvider(null)} disabled={submitting}>
              Cancel
            </Button>
            <Button onClick={handleConnect} disabled={submitting}>
              {submitting ? "Connecting..." : `Save ${activeProvider?.label}`}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
