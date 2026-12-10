import React, { useEffect, useState } from "react";
import { Search, ShieldCheck, RefreshCw, MessageSquare, Database, FileText } from "lucide-react";
import { API_BASE_URL } from "../../config/api";
import {
  EvidenceInspector,
  EvidenceInspectorData,
  getGroundingBadgeStyle,
} from "../../components/EvidenceInspector";
import { toast } from "sonner";
import { SafeMarkdown } from "../../components/SafeMarkdown";

/** Plain-text preview of a Markdown answer for the list (no `**`, `- `, `#` or table pipes). */
export function stripMarkdownPreview(text: string): string {
  if (!text) return "";
  return text
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/gm, " ")
    .replace(/\|/g, " ")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/^\s*(?:[-*+•]|\d+[.)])\s+/gm, "")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/(\*\*|__)(.*?)\1/g, "$2")
    .replace(/(^|[^*\w])\*([^*\n]+)\*(?!\*)/g, "$1$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

interface EvidenceSummaryItem {
  message_id: number;
  conversation_id: number;
  conversation_title?: string | null;
  query: string;
  answer_preview: string;
  query_type: string;
  grounding_status?: string | null;
  grounding_confidence?: number | null;
  claim_coverage_ratio?: number | null;
  source_count: number;
  has_sql: boolean;
  created_at: string;
}

export function EvidenceExplorerPage() {
  const [items, setItems] = useState<EvidenceSummaryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<EvidenceInspectorData | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const fetchList = async () => {
    setLoading(true);
    const token = localStorage.getItem("token");
    try {
      const params = new URLSearchParams({ limit: "50", offset: "0" });
      if (statusFilter) params.set("grounding_status", statusFilter);
      if (typeFilter) params.set("query_type", typeFilter);
      if (search.trim()) params.set("search", search.trim());

      const res = await fetch(`${API_BASE_URL}/api/evidence?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("Failed to load evidence records");
      const data = await res.json();
      setItems(data.items || []);
      setTotal(data.total || 0);
      if (data.items?.length > 0 && !selectedId) {
        setSelectedId(data.items[0].message_id);
      }
    } catch (err: any) {
      toast.error(err.message || "Failed to load evidence records");
    } finally {
      setLoading(false);
    }
  };

  const fetchDetail = async (messageId: number) => {
    setDetailLoading(true);
    const token = localStorage.getItem("token");
    try {
      const res = await fetch(`${API_BASE_URL}/api/evidence/${messageId}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("Failed to load evidence detail");
      const data = await res.json();
      setDetail(data);
    } catch (err: any) {
      toast.error(err.message || "Failed to load evidence detail");
    } finally {
      setDetailLoading(false);
    }
  };

  useEffect(() => {
    fetchList();
  }, [statusFilter, typeFilter]);

  useEffect(() => {
    if (selectedId !== null) {
      fetchDetail(selectedId);
    } else {
      setDetail(null);
    }
  }, [selectedId]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    fetchList();
  };

  return (
    <div className="flex flex-col h-[calc(100vh-5rem)] gap-4 p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-2">
            <ShieldCheck className="w-6 h-6 text-primary" />
            Evidence Explorer
          </h1>
          <p className="text-sm text-muted-foreground">
            Audit claim-level grounding, source passages, and SQL lineage across all conversations.
          </p>
        </div>
        <button
          type="button"
          onClick={fetchList}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg border border-border bg-card hover:bg-muted text-sm font-medium"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Filters */}
      <form onSubmit={handleSearchSubmit} className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search questions, answers, or conversations..."
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-border bg-card text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-2 rounded-lg border border-border bg-card text-sm text-foreground"
        >
          <option value="">All Grounding Statuses</option>
          <option value="supported">Supported</option>
          <option value="partially_supported">Partially Supported</option>
          <option value="unsupported">Unsupported</option>
          <option value="unverified">Unverified</option>
          <option value="no_claims">No Claims</option>
          <option value="not_checked">Not Checked</option>
        </select>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="px-3 py-2 rounded-lg border border-border bg-card text-sm text-foreground"
        >
          <option value="">All Query Types</option>
          <option value="rag">RAG</option>
          <option value="sql">SQL</option>
          <option value="hybrid">Hybrid</option>
        </select>
        <button
          type="submit"
          className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:opacity-90"
        >
          Search
        </button>
      </form>

      {/* Master-Detail Split */}
      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left List */}
        <div className="lg:col-span-5 rounded-xl border border-border bg-card/50 flex flex-col min-h-0">
          <div className="px-4 py-2.5 border-b border-border text-xs text-muted-foreground flex justify-between">
            <span>{total} responses</span>
            <span>Click to inspect</span>
          </div>
          <div className="flex-1 overflow-y-auto divide-y divide-border">
            {loading && items.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">Loading...</div>
            ) : items.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">
                No evidence records match your filters.
              </div>
            ) : (
              items.map((item) => {
                const badge = getGroundingBadgeStyle(item.grounding_status);
                const BIcon = badge.Icon;
                const isSelected = selectedId === item.message_id;
                return (
                  <button
                    key={item.message_id}
                    type="button"
                    onClick={() => setSelectedId(item.message_id)}
                    className={`w-full text-left p-4 transition-colors hover:bg-muted/50 space-y-2 ${
                      isSelected ? "bg-primary/10 border-l-2 border-l-primary" : ""
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-medium text-sm text-foreground line-clamp-1">
                        {item.query || item.conversation_title || `Message #${item.message_id}`}
                      </span>
                      <span
                        className={`shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] border ${badge.className}`}
                      >
                        <BIcon className="w-3 h-3" />
                        {badge.label}
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground line-clamp-2">
                      {stripMarkdownPreview(item.answer_preview)}
                    </p>
                    <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
                      <span className="inline-flex items-center gap-1 uppercase">
                        <MessageSquare className="w-3 h-3" />
                        {item.query_type}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <FileText className="w-3 h-3" />
                        {item.source_count} sources
                      </span>
                      {item.has_sql && (
                        <span className="inline-flex items-center gap-1">
                          <Database className="w-3 h-3" />
                          SQL
                        </span>
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right Detail */}
        <div className="lg:col-span-7 rounded-xl border border-border bg-card/50 p-4 flex flex-col min-h-0 overflow-y-auto">
          {detailLoading ? (
            <div className="flex-1 flex items-center justify-center text-sm text-muted-foreground">
              Loading evidence details...
            </div>
          ) : detail ? (
            <div className="space-y-4 h-full flex flex-col">
              {detail.query && (
                <div className="rounded-lg bg-muted/40 p-3 border border-border/60">
                  <div className="text-[11px] uppercase tracking-wider text-muted-foreground mb-1">
                    Question
                  </div>
                  <div className="text-sm font-medium text-foreground">{detail.query}</div>
                </div>
              )}
              {detail.answer && (
                <div className="rounded-lg bg-muted/20 p-3 border border-border/60">
                  <div className="text-[11px] uppercase tracking-wider text-muted-foreground mb-1">
                    Answer
                  </div>
                  <SafeMarkdown content={detail.answer} className="text-sm text-foreground" />
                </div>
              )}
              {(detail.sql_data?.sql || detail.sql_data?.sql_query || detail.grounding_data && (detail.grounding_data as any).sql_query) && (
                <div className="rounded-lg bg-slate-950 p-3 border border-border/60">
                  <div className="text-[11px] uppercase tracking-wider text-slate-400 mb-1">
                    Executed SQL
                  </div>
                  <pre className="text-xs text-emerald-300 overflow-x-auto font-mono">
                    {detail.sql_data?.sql || detail.sql_data?.sql_query || (detail.grounding_data as any)?.sql_query}
                  </pre>
                </div>
              )}
              <div className="flex-1 min-h-0">
                <EvidenceInspector data={detail} />
              </div>
            </div>
          ) : (
            <div className="flex-1 flex items-center justify-center text-sm text-muted-foreground">
              Select a response on the left to inspect its evidence.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
