import { useCallback, useEffect, useState } from "react";
import { ShieldAlert, Save } from "lucide-react";
import { toast } from "sonner";
import { Button } from "../../components/ui/button";
import { API_BASE_URL } from "../../config/api";

interface ActionSpecItem {
  name: string;
  provider: string;
  description: string;
  requires_approval: boolean;
  max_auto_amount_usd?: number | null;
}

interface ActionPolicyItem {
  id: number;
  action_name: string;
  provider: string;
  mode: "auto_execute" | "require_human_approval" | "deny";
  max_auto_amount?: number | null;
  min_confidence?: number | null;
  allowed_channels_json?: string[] | null;
  webhook_url?: string | null;
  enabled: boolean;
}

export function ActionPoliciesPanel() {
  const [specs, setSpecs] = useState<ActionSpecItem[]>([]);
  const [policies, setPolicies] = useState<Record<string, ActionPolicyItem>>({});
  const [drafts, setDrafts] = useState<
    Record<
      string,
      {
        mode: "auto_execute" | "require_human_approval" | "deny";
        max_auto_amount: string;
        min_confidence: string;
        webhook_url: string;
      }
    >
  >({});
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const token = localStorage.getItem("token");
    if (!token) return;
    try {
      const [specsRes, polRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/actions/specs`, { headers: { Authorization: `Bearer ${token}` } }),
        fetch(`${API_BASE_URL}/api/actions/policies`, { headers: { Authorization: `Bearer ${token}` } }),
      ]);
      const specsData = specsRes.ok ? await specsRes.json() : { specs: [] };
      const specList: ActionSpecItem[] = Array.isArray(specsData?.specs) ? specsData.specs : [];
      setSpecs(specList);

      if (polRes.status === 403) {
        setError("Tenant Admin privileges are required to edit Action Policies.");
        return;
      }
      if (!polRes.ok) {
        setError("Failed to load action policies.");
        return;
      }
      const polList: ActionPolicyItem[] = await polRes.json();
      const byName: Record<string, ActionPolicyItem> = {};
      for (const p of Array.isArray(polList) ? polList : []) {
        byName[p.action_name] = p;
      }
      setPolicies(byName);
      setError(null);

      const nextDrafts: typeof drafts = {};
      for (const sp of specList) {
        const existing = byName[sp.name];
        nextDrafts[sp.name] = {
          mode: existing?.mode ?? (sp.requires_approval ? "require_human_approval" : "auto_execute"),
          max_auto_amount:
            existing?.max_auto_amount != null
              ? String(existing.max_auto_amount)
              : sp.max_auto_amount_usd != null
                ? String(sp.max_auto_amount_usd)
                : "",
          min_confidence: existing?.min_confidence != null ? String(existing.min_confidence) : "",
          webhook_url: existing?.webhook_url ?? "",
        };
      }
      setDrafts(nextDrafts);
    } catch {
      setError("Failed to load action policies.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleSave = async (sp: ActionSpecItem) => {
    const token = localStorage.getItem("token");
    if (!token) return;
    const draft = drafts[sp.name];
    if (!draft) return;
    setSaving(sp.name);
    try {
      const res = await fetch(`${API_BASE_URL}/api/actions/policies/${encodeURIComponent(sp.name)}`, {
        method: "PUT",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: sp.provider,
          mode: draft.mode,
          max_auto_amount: draft.max_auto_amount.trim() ? Number(draft.max_auto_amount) : null,
          min_confidence: draft.min_confidence.trim() ? Number(draft.min_confidence) : null,
          allowed_channels_json: policies[sp.name]?.allowed_channels_json ?? null,
          webhook_url: draft.webhook_url.trim() || null,
          enabled: true,
        }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        toast.error(data?.detail?.message || data?.detail || "Failed to save action policy");
        return;
      }
      toast.success(`Saved policy for ${sp.name}`);
      await load();
    } catch {
      toast.error("Failed to save action policy");
    } finally {
      setSaving(null);
    }
  };

  return (
    <section className="rounded-xl border border-border bg-card text-card-foreground p-5 space-y-4 mt-6">
      <div className="flex items-center gap-2">
        <ShieldAlert className="w-4 h-4 text-primary" />
        <div>
          <h3 className="text-sm font-semibold">Governed Action Policies (HITL)</h3>
          <p className="text-xs text-muted-foreground">
            Control which third-party actions auto-execute, pause for human approval, or are denied.
          </p>
        </div>
      </div>

      {error ? (
        <div className="rounded-lg border border-border bg-muted/40 p-3 text-xs text-muted-foreground">{error}</div>
      ) : specs.length === 0 ? (
        <p className="text-xs text-muted-foreground">No governed actions registered.</p>
      ) : (
        <div className="grid gap-3">
          {specs.map((sp) => {
            const draft = drafts[sp.name] || {
              mode: "require_human_approval" as const,
              max_auto_amount: "",
              min_confidence: "",
              webhook_url: "",
            };
            return (
              <div key={sp.name} className="rounded-lg border border-border bg-background p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono text-xs font-semibold">{sp.name}</span>
                    <span className="ml-2 text-xs px-2 py-0.5 rounded bg-muted text-muted-foreground uppercase">
                      {sp.provider}
                    </span>
                    {policies[sp.name] && (
                      <span className="ml-2 text-xs text-emerald-600 dark:text-emerald-400">Configured</span>
                    )}
                  </div>
                  <Button size="sm" variant="outline" disabled={saving === sp.name} onClick={() => handleSave(sp)}>
                    <Save className="w-3.5 h-3.5 mr-1" />
                    Save Policy
                  </Button>
                </div>
                <p className="text-xs text-muted-foreground">{sp.description}</p>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                  <select
                    aria-label={`Mode for ${sp.name}`}
                    value={draft.mode}
                    onChange={(e) =>
                      setDrafts((prev) => ({
                        ...prev,
                        [sp.name]: { ...draft, mode: e.target.value as typeof draft.mode },
                      }))
                    }
                    className="rounded-md border border-border bg-background px-2 py-1.5 text-xs text-foreground"
                  >
                    <option value="require_human_approval">Require Human Approval (HITL)</option>
                    <option value="auto_execute">Auto Execute (below cap)</option>
                    <option value="deny">Deny</option>
                  </select>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    aria-label={`Max auto amount for ${sp.name}`}
                    placeholder="Max auto USD (e.g. 50)"
                    value={draft.max_auto_amount}
                    onChange={(e) =>
                      setDrafts((prev) => ({ ...prev, [sp.name]: { ...draft, max_auto_amount: e.target.value } }))
                    }
                    className="rounded-md border border-border bg-background px-2 py-1.5 text-xs text-foreground"
                  />
                  <input
                    type="number"
                    step="0.05"
                    min="0"
                    max="1"
                    aria-label={`Min confidence for ${sp.name}`}
                    placeholder="Min confidence (0-1)"
                    value={draft.min_confidence}
                    onChange={(e) =>
                      setDrafts((prev) => ({ ...prev, [sp.name]: { ...draft, min_confidence: e.target.value } }))
                    }
                    className="rounded-md border border-border bg-background px-2 py-1.5 text-xs text-foreground"
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
