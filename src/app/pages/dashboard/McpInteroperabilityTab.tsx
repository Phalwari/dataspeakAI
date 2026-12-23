import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Copy, KeyRound, Plus, RefreshCw, Server, Trash2 } from "lucide-react";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Badge } from "../../components/ui/badge";

const MCP_SCOPES = [
  { id: "mcp:sql:read", label: "SQL Read" },
  { id: "mcp:rag:read", label: "RAG Search" },
  { id: "mcp:glossary:read", label: "Glossary" },
  { id: "mcp:insights:read", label: "KPI Insights" },
] as const;

interface McpTokenRow {
  id: number;
  name: string;
  token_prefix: string;
  scopes_json: string[];
  last_used_at?: string | null;
  expires_at?: string | null;
  revoked_at?: string | null;
}

interface McpServerRow {
  id: number;
  name: string;
  endpoint_url: string;
  has_auth_header: boolean;
  enabled: boolean;
  allowed_tools_json?: string[];
  timeout_seconds: number;
}

function authHeaders() {
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${localStorage.getItem("token") || ""}`,
  };
}

export function McpInteroperabilityTab() {
  const [tokens, setTokens] = useState<McpTokenRow[]>([]);
  const [servers, setServers] = useState<McpServerRow[]>([]);
  const [tokenName, setTokenName] = useState("");
  const [selectedScopes, setSelectedScopes] = useState<string[]>(["mcp:sql:read", "mcp:rag:read"]);
  const [issuedToken, setIssuedToken] = useState<string | null>(null);
  const [serverName, setServerName] = useState("");
  const [serverUrl, setServerUrl] = useState("");
  const [serverAuth, setServerAuth] = useState("");
  const [busy, setBusy] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      const [tokRes, srvRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/mcp/tokens`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/api/mcp/servers`, { headers: authHeaders() }),
      ]);
      if (tokRes.ok) setTokens(await tokRes.json());
      if (srvRes.ok) setServers(await srvRes.json());
    } catch {
      toast.error("Failed to load MCP interoperability settings");
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const toggleScope = (scopeId: string) => {
    setSelectedScopes((prev) =>
      prev.includes(scopeId) ? prev.filter((s) => s !== scopeId) : [...prev, scopeId]
    );
  };

  const handleCreateToken = async () => {
    if (!tokenName.trim() || selectedScopes.length === 0) return;
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/mcp/tokens`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ name: tokenName.trim(), scopes: selectedScopes, expires_in_days: 30 }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to generate MCP token");
        return;
      }
      setIssuedToken(data.token || null);
      setTokenName("");
      setTokens((prev) => [data, ...prev]);
      toast.success("MCP token generated");
    } finally {
      setBusy(false);
    }
  };

  const handleRotate = async (id: number) => {
    const res = await fetch(`${API_BASE_URL}/api/mcp/tokens/${id}/rotate`, {
      method: "POST",
      headers: authHeaders(),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      toast.error(data.detail || "Failed to rotate token");
      return;
    }
    setIssuedToken(data.token || null);
    toast.success("MCP token rotated");
    void loadAll();
  };

  const handleRevoke = async (id: number) => {
    const res = await fetch(`${API_BASE_URL}/api/mcp/tokens/${id}`, {
      method: "DELETE",
      headers: authHeaders(),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      toast.error(data.detail || "Failed to revoke token");
      return;
    }
    setTokens((prev) => prev.map((t) => (t.id === id ? { ...t, revoked_at: data.revoked_at } : t)));
    toast.success("MCP token revoked");
  };

  const handleAddServer = async () => {
    if (!serverName.trim() || !serverUrl.trim()) return;
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/mcp/servers`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
          name: serverName.trim(),
          endpoint_url: serverUrl.trim(),
          auth_header: serverAuth.trim() || null,
          timeout_seconds: 10,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to register external MCP server");
        return;
      }
      setServers((prev) => [data, ...prev]);
      setServerName("");
      setServerUrl("");
      setServerAuth("");
      toast.success("External MCP server registered");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteServer = async (id: number) => {
    const res = await fetch(`${API_BASE_URL}/api/mcp/servers/${id}`, {
      method: "DELETE",
      headers: authHeaders(),
    });
    if (res.ok) {
      setServers((prev) => prev.filter((s) => s.id !== id));
      toast.success("External MCP server removed");
    }
  };

  const snippet = JSON.stringify(
    {
      mcpServers: {
        dataspeak: {
          url: `${API_BASE_URL}/api/mcp`,
          headers: {
            Authorization: `Bearer ${issuedToken || "<your_mcp_live_token>"}`,
          },
        },
      },
    },
    null,
    2
  );

  return (
    <div className="space-y-5" data-testid="mcp-interoperability-panel">
      <Card className="border-border bg-card shadow-xs">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-base font-semibold">
            <KeyRound className="h-4 w-4 text-primary" /> Scoped MCP Access Tokens
          </CardTitle>
          <CardDescription className="text-xs">
            Connect Claude Desktop, ChatGPT, or Cursor to DataSpeakAI&apos;s governed read-only tools.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="mcp-token-name">Token label</Label>
              <Input
                id="mcp-token-name"
                placeholder="Cursor Desktop"
                value={tokenName}
                onChange={(e) => setTokenName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label>Scopes</Label>
              <div className="flex flex-wrap gap-2">
                {MCP_SCOPES.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => toggleScope(s.id)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                      selectedScopes.includes(s.id)
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border text-muted-foreground"
                    }`}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <Button
            onClick={handleCreateToken}
            disabled={busy || !tokenName.trim() || selectedScopes.length === 0}
          >
            <Plus className="mr-1.5 h-4 w-4" /> Generate token
          </Button>

          {issuedToken && (
            <div className="rounded-xl border border-primary/40 bg-primary/5 p-3 text-xs space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-foreground">Copy your token now (shown once):</span>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    void navigator.clipboard?.writeText(issuedToken);
                    toast.success("Token copied");
                  }}
                >
                  <Copy className="mr-1 h-3.5 w-3.5" /> Copy
                </Button>
              </div>
              <code className="block break-all rounded bg-background p-2 font-mono text-[11px]">
                {issuedToken}
              </code>
            </div>
          )}

          <div className="space-y-2">
            {tokens.map((tok) => (
              <div
                key={tok.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border px-3 py-2 text-xs"
              >
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-foreground">{tok.name}</span>
                    <code className="text-muted-foreground">{tok.token_prefix}…</code>
                    {tok.revoked_at ? (
                      <Badge variant="secondary">Revoked</Badge>
                    ) : (
                      <Badge>Active</Badge>
                    )}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    {(tok.scopes_json || []).join(", ")}
                  </div>
                </div>
                {!tok.revoked_at && (
                  <div className="flex gap-1.5">
                    <Button size="sm" variant="outline" onClick={() => handleRotate(tok.id)}>
                      <RefreshCw className="mr-1 h-3 w-3" /> Rotate
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => handleRevoke(tok.id)}>
                      Revoke
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <Label>Claude Desktop / Cursor config snippet</Label>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  void navigator.clipboard?.writeText(snippet);
                  toast.success("Snippet copied");
                }}
              >
                <Copy className="mr-1 h-3.5 w-3.5" /> Copy JSON
              </Button>
            </div>
            <pre className="overflow-x-auto rounded-xl border border-border bg-muted/40 p-3 font-mono text-[11px]">
              {snippet}
            </pre>
          </div>
        </CardContent>
      </Card>

      <Card className="border-border bg-card shadow-xs">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-base font-semibold">
            <Server className="h-4 w-4 text-primary" /> External MCP Servers (SSRF-Guarded)
          </CardTitle>
          <CardDescription className="text-xs">
            Register approved external read-only MCP endpoints for chat and voice agents.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 md:grid-cols-3">
            <Input
              placeholder="Zendesk MCP"
              value={serverName}
              onChange={(e) => setServerName(e.target.value)}
            />
            <Input
              placeholder="https://mcp.example.com/mcp"
              value={serverUrl}
              onChange={(e) => setServerUrl(e.target.value)}
            />
            <Input
              placeholder="Optional Authorization header"
              value={serverAuth}
              onChange={(e) => setServerAuth(e.target.value)}
            />
          </div>
          <Button onClick={handleAddServer} disabled={busy || !serverName.trim() || !serverUrl.trim()}>
            <Plus className="mr-1.5 h-4 w-4" /> Add server
          </Button>
          <div className="space-y-2">
            {servers.map((srv) => (
              <div
                key={srv.id}
                className="flex items-center justify-between gap-2 rounded-xl border border-border px-3 py-2 text-xs"
              >
                <div>
                  <div className="font-semibold text-foreground">{srv.name}</div>
                  <div className="text-[11px] text-muted-foreground">{srv.endpoint_url}</div>
                </div>
                <Button size="sm" variant="ghost" onClick={() => handleDeleteServer(srv.id)}>
                  <Trash2 className="h-4 w-4" />
                </Button>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
