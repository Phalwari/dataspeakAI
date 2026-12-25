import React, { useCallback, useEffect, useState } from "react";
import { BookMarked, CheckCircle2, Plus, Search, Trash2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { DATA_GOVERNANCE_TABS, PageHeader, PageShell, PageSubNav } from "../../components/shell/PageShell";
import { SemanticYamlBar } from "./glossary/SemanticYamlBar";

interface GlossaryTerm {
  id: number;
  tenant_id: number;
  connection_id: number | null;
  term: string;
  definition: string;
  synonyms: string[];
  sql_expression: string | null;
  status: "draft" | "approved" | "deprecated";
  created_by: number | null;
  approved_by: number | null;
  approved_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

const STATUS_BADGE: Record<string, string> = {
  approved: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
  draft: "bg-amber-500/15 text-amber-400 border-amber-500/30",
  deprecated: "bg-zinc-500/15 text-zinc-400 border-zinc-500/30",
};

export function GlossaryPage() {
  const [terms, setTerms] = useState<GlossaryTerm[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [showModal, setShowModal] = useState(false);

  const [newTerm, setNewTerm] = useState("");
  const [newDefinition, setNewDefinition] = useState("");
  const [newSynonyms, setNewSynonyms] = useState("");
  const [newSqlExpr, setNewSqlExpr] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const token = localStorage.getItem("token") || localStorage.getItem("access_token") || "";
  const [isTenantAdmin, setIsTenantAdmin] = useState(false);

  const fetchTerms = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (search.trim()) params.set("search", search.trim());
      const res = await fetch(`${API_BASE_URL}/api/glossary${params.toString() ? `?${params}` : ""}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("Failed to load glossary terms");
      setTerms(await res.json());
    } catch (err: any) {
      toast.error(err?.message || "Could not load glossary");
    } finally {
      setLoading(false);
    }
  }, [token, statusFilter, search]);

  useEffect(() => {
    fetchTerms();
  }, [fetchTerms]);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!res.ok) return;
        const me = await res.json();
        if (cancelled) return;
        const role = String(me?.role || "").toLowerCase();
        setIsTenantAdmin(
          Boolean(me?.is_platform_admin) ||
            ["admin", "owner", "tenant_admin", "tenantadmin"].includes(role)
        );
      } catch {
        setIsTenantAdmin(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [token]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTerm.trim() || !newDefinition.trim()) return;
    setSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/glossary`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          term: newTerm.trim(),
          definition: newDefinition.trim(),
          synonyms: newSynonyms.split(",").map((s) => s.trim()).filter(Boolean),
          sql_expression: newSqlExpr.trim() || null,
        }),
      });
      if (!res.ok) throw new Error("Failed to create glossary term");
      toast.success("Glossary term submitted as draft");
      setShowModal(false);
      setNewTerm("");
      setNewDefinition("");
      setNewSynonyms("");
      setNewSqlExpr("");
      fetchTerms();
    } catch (err: any) {
      toast.error(err?.message || "Failed to create term");
    } finally {
      setSubmitting(false);
    }
  };

  const handleAction = async (id: number, action: "approve" | "deprecate" | "delete") => {
    try {
      const url =
        action === "delete"
          ? `${API_BASE_URL}/api/glossary/${id}`
          : `${API_BASE_URL}/api/glossary/${id}/${action}`;
      const res = await fetch(url, {
        method: action === "delete" ? "DELETE" : "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body?.detail || `Failed to ${action} term`);
      }
      toast.success(`Term ${action === "delete" ? "deleted" : `${action}d`}`);
      fetchTerms();
    } catch (err: any) {
      toast.error(err?.message || `Action failed`);
    }
  };

  return (
    <PageShell className="max-w-6xl">
      <PageHeader
        title="Business Glossary & Approved Metrics"
        subtitle="Define official business terms and metric formulas. Approved terms are automatically used by AI SQL & RAG."
        icon={<BookMarked className="w-5 h-5" />}
        subNav={<PageSubNav items={DATA_GOVERNANCE_TABS} label="Data Governance navigation" />}
        actions={
          <div className="flex items-center gap-2">
            <SemanticYamlBar onImported={() => fetchTerms()} />
            <Button onClick={() => setShowModal(true)} className="gap-2">
              <Plus className="w-4 h-4" />
              Add Term
            </Button>
          </div>
        }
      />

      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search terms or definitions..."
            className="pl-9"
          />
        </div>
        <div className="flex gap-2">
          {["all", "approved", "draft", "deprecated"].map((st) => (
            <Button
              key={st}
              variant={statusFilter === st ? "default" : "outline"}
              size="sm"
              onClick={() => setStatusFilter(st)}
              className="capitalize"
            >
              {st}
            </Button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="text-sm text-muted-foreground py-12 text-center">Loading glossary terms...</div>
      ) : terms.length === 0 ? (
        <div className="border rounded-lg p-10 text-center text-muted-foreground">
          No glossary terms found. Click <strong>Add Term</strong> to define your first business metric or term.
        </div>
      ) : (
        <div className="grid gap-4">
          {terms.map((t) => (
            <div key={t.id} className="border rounded-lg p-4 bg-card flex flex-col sm:flex-row justify-between gap-4">
              <div className="space-y-1.5">
                <div className="flex items-center gap-2.5 flex-wrap">
                  <span className="font-semibold text-base">{t.term}</span>
                  <span
                    className={`text-xs px-2 py-0.5 rounded-full border capitalize ${
                      STATUS_BADGE[t.status] || STATUS_BADGE.draft
                    }`}
                  >
                    {t.status}
                  </span>
                </div>
                <p className="text-sm text-muted-foreground">{t.definition}</p>
                {t.synonyms && t.synonyms.length > 0 && (
                  <p className="text-xs text-muted-foreground">
                    <strong>Aliases:</strong> {t.synonyms.join(", ")}
                  </p>
                )}
                {t.sql_expression && (
                  <pre className="text-xs bg-muted/50 px-2.5 py-1.5 rounded font-mono mt-1 overflow-x-auto">
                    {t.sql_expression}
                  </pre>
                )}
              </div>

              {isTenantAdmin && (
                <div className="flex items-start gap-2 shrink-0">
                  {t.status !== "approved" && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleAction(t.id, "approve")}
                      className="gap-1 text-emerald-500 border-emerald-500/30 hover:bg-emerald-500/10"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Approve
                    </Button>
                  )}
                  {t.status !== "deprecated" && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleAction(t.id, "deprecate")}
                      className="gap-1 text-amber-500 border-amber-500/30 hover:bg-amber-500/10"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      Deprecate
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => handleAction(t.id, "delete")}
                    className="text-destructive hover:bg-destructive/10"
                  >
                    <Trash2 className="w-4 h-4" />
                  </Button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <form onSubmit={handleCreate} className="bg-card border rounded-xl max-w-lg w-full p-6 space-y-4">
            <h2 className="text-lg font-semibold">Propose Glossary Term</h2>
            <div className="space-y-2">
              <label className="text-sm font-medium">Term / Metric Name *</label>
              <Input
                required
                value={newTerm}
                onChange={(e) => setNewTerm(e.target.value)}
                placeholder="e.g. Net Revenue"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm font-medium">Business Definition *</label>
              <textarea
                required
                rows={3}
                value={newDefinition}
                onChange={(e) => setNewDefinition(e.target.value)}
                placeholder="e.g. Total revenue from delivered orders excluding cancelled or refunded orders."
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm font-medium">Aliases / Synonyms (comma-separated)</label>
              <Input
                value={newSynonyms}
                onChange={(e) => setNewSynonyms(e.target.value)}
                placeholder="e.g. Realized Revenue, Settled Sales"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm font-medium">SQL / Metric Expression (optional)</label>
              <Input
                value={newSqlExpr}
                onChange={(e) => setNewSqlExpr(e.target.value)}
                placeholder="e.g. SUM(amount) WHERE status = 'delivered'"
                className="font-mono text-xs"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setShowModal(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={submitting}>
                {submitting ? "Saving..." : "Submit Draft"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </PageShell>
  );
}
