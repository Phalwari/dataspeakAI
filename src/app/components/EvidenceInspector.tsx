import React, { useState } from "react";
import {
  CheckCircle2,
  AlertTriangle,
  XCircle,
  HelpCircle,
  FileText,
  Database,
  ShieldCheck,
  Code2,
  GitBranch,
  Clock,
  Layers,
} from "lucide-react";

export interface EngineTraceStep {
  step: number;
  tool: string;
  status: string;
  summary?: string;
  duration_ms?: number;
  args?: Record<string, any>;
  sql_query?: string | null;
  doc_hits?: number;
  row_count?: number | null;
}

export interface EngineTraceData {
  request_id?: string;
  route_type?: string;
  fast_path?: boolean;
  react_steps?: number;
  partial_synthesis?: boolean;
  router_ms?: number;
  retrieval_ms?: number;
  rerank_ms?: number;
  sql_ms?: number;
  mongo_ms?: number;
  grounding_ms?: number;
  total_ms?: number;
  cache_hit?: boolean;
  abstained?: boolean;
  guardrails_triggered?: string[];
  token_usage?: {
    input_tokens?: number;
    output_tokens?: number;
    total_tokens?: number;
  };
  step_trace?: EngineTraceStep[];
}

export interface EvidenceSource {
  document_id?: number;
  document_name?: string;
  page_number?: number;
  chunk_id?: string | number;
  score?: number;
  content?: string;
  snippet?: string;
  grounding_status?: string;
}

export interface EvidenceClaim {
  claim?: string;
  text?: string;
  status?: string;
  grounding_status?: string;
  confidence?: number;
  score?: number;
  source?: string;
  document_name?: string;
  passage?: string;
  reason?: string;
}

export interface EvidenceGroundingData {
  status?: string;
  grounding_status?: string;
  confidence?: number;
  grounding_confidence?: number;
  coverage_ratio?: number;
  claim_coverage_ratio?: number;
  total_claims_count?: number;
  verified_claims_count?: number;
  skipped_claims_count?: number;
  unverified_reason?: string | null;
  claims?: EvidenceClaim[];
}

export interface EvidenceInspectorData {
  message_id?: number;
  query?: string;
  answer?: string;
  query_type?: string;
  grounding_status?: string | null;
  grounding_confidence?: number | null;
  claim_coverage_ratio?: number | null;
  sources?: EvidenceSource[];
  grounding_data?: EvidenceGroundingData | null;
  sql_data?: Record<string, any> | null;
  sql_agent?: Record<string, any> | null;
  engine_trace?: EngineTraceData | null;
  created_at?: string;
}

export function getGroundingBadgeStyle(status?: string | null) {
  switch (status) {
    case "supported":
      return {
        label: "Supported",
        className: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
        Icon: CheckCircle2,
      };
    case "partially_supported":
      return {
        label: "Partially Supported",
        className: "bg-amber-500/15 text-amber-400 border-amber-500/30",
        Icon: AlertTriangle,
      };
    case "unsupported":
      return {
        label: "Unsupported",
        className: "bg-rose-500/15 text-rose-400 border-rose-500/30",
        Icon: XCircle,
      };
    case "unverified":
      return {
        label: "Unverified",
        className: "bg-orange-500/15 text-orange-400 border-orange-500/30",
        Icon: AlertTriangle,
      };
    case "no_claims":
      return {
        label: "No Claims",
        className: "bg-slate-500/15 text-slate-400 border-slate-500/30",
        Icon: HelpCircle,
      };
    case "not_checked":
      return {
        label: "Not Checked",
        className: "bg-slate-500/15 text-slate-400 border-slate-500/30",
        Icon: HelpCircle,
      };
    default:
      return {
        label: status || "Unknown",
        className: "bg-slate-500/15 text-slate-400 border-slate-500/30",
        Icon: HelpCircle,
      };
  }
}

export const EvidenceInspector: React.FC<{ data: EvidenceInspectorData }> = ({ data }) => {
  const grounding = data.grounding_data || {};
  const status = data.grounding_status || grounding.status || grounding.grounding_status || null;
  const confidence =
    data.grounding_confidence ?? grounding.confidence ?? grounding.grounding_confidence ?? null;
  const coverage =
    data.claim_coverage_ratio ?? grounding.coverage_ratio ?? grounding.claim_coverage_ratio ?? null;
  const claims = grounding.claims || [];
  const sources = data.sources || [];
  const hasSql = Boolean(data.sql_data || data.sql_agent);
  const traceSteps = data.engine_trace?.step_trace || [];
  const hasTrace = Boolean(data.engine_trace);

  const [activeTab, setActiveTab] = useState<"claims" | "sources" | "sql" | "trace">(
    claims.length > 0
      ? "claims"
      : sources.length > 0
      ? "sources"
      : hasSql
      ? "sql"
      : hasTrace
      ? "trace"
      : "claims"
  );

  const badge = getGroundingBadgeStyle(status || "not_checked");
  const BadgeIcon = badge.Icon;

  const executedSql =
    data.sql_data?.sql ||
    data.sql_data?.generated_sql ||
    data.sql_agent?.sql ||
    data.sql_agent?.generated_sql;

  return (
    <div className="flex flex-col h-full space-y-4 text-sm">
      {/* Grounding Summary Header */}
      <div className="rounded-xl border border-border bg-card/60 p-4 space-y-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-primary" />
            <span className="font-semibold text-foreground">Grounding & Verification</span>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${badge.className}`}
          >
            <BadgeIcon className="w-3.5 h-3.5" />
            {badge.label}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
          <div className="rounded-lg bg-muted/50 p-2.5">
            <div className="text-xs text-muted-foreground">Confidence</div>
            <div className="text-base font-semibold tabular-nums text-foreground">
              {confidence !== null && confidence !== undefined
                ? `${Math.round(confidence * 100)}%`
                : "—"}
            </div>
          </div>
          <div className="rounded-lg bg-muted/50 p-2.5">
            <div className="text-xs text-muted-foreground">Claim Coverage</div>
            <div className="text-base font-semibold tabular-nums text-foreground">
              {coverage !== null && coverage !== undefined
                ? `${Math.round(coverage * 100)}%`
                : "—"}
            </div>
          </div>
          <div className="rounded-lg bg-muted/50 p-2.5">
            <div className="text-xs text-muted-foreground">Sources</div>
            <div className="text-base font-semibold tabular-nums text-foreground">{sources.length}</div>
          </div>
        </div>

        {grounding.unverified_reason && (
          <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 px-3 py-2 text-xs text-amber-300">
            <strong>Note:</strong> {grounding.unverified_reason}
          </div>
        )}
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b border-border pb-2">
        <button
          type="button"
          onClick={() => setActiveTab("claims")}
          className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeTab === "claims"
              ? "bg-primary text-primary-foreground"
              : "text-muted-foreground hover:bg-muted"
          }`}
        >
          Claims ({claims.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("sources")}
          className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeTab === "sources"
              ? "bg-primary text-primary-foreground"
              : "text-muted-foreground hover:bg-muted"
          }`}
        >
          Sources ({sources.length})
        </button>
        {hasSql && (
          <button
            type="button"
            onClick={() => setActiveTab("sql")}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              activeTab === "sql"
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-muted"
            }`}
          >
            SQL Lineage
          </button>
        )}
        {hasTrace && (
          <button
            type="button"
            onClick={() => setActiveTab("trace")}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              activeTab === "trace"
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-muted"
            }`}
          >
            Reasoning Trace ({traceSteps.length})
          </button>
        )}
      </div>

      {/* Tab Content */}
      <div className="flex-1 overflow-y-auto space-y-3 pr-1">
        {activeTab === "claims" && (
          <>
            {claims.length === 0 ? (
              <div className="text-center py-8 text-muted-foreground text-xs">
                No claim-level breakdown recorded for this response.
              </div>
            ) : (
              claims.map((c, idx) => {
                const cStatus = c.grounding_status || c.status;
                const cBadge = getGroundingBadgeStyle(cStatus);
                const CIcon = cBadge.Icon;
                const score = c.confidence ?? c.score;
                return (
                  <div
                    key={idx}
                    className="rounded-xl border border-border bg-card/40 p-3 space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-foreground font-medium leading-snug">
                        {c.claim || c.text || "Claim"}
                      </p>
                      <span
                        className={`shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs border ${cBadge.className}`}
                      >
                        <CIcon className="w-3 h-3" />
                        {cBadge.label}
                      </span>
                    </div>
                    {(c.passage || c.document_name || score !== undefined) && (
                      <div className="text-xs text-muted-foreground space-y-1 pt-1 border-t border-border/50">
                        <div className="flex items-center justify-between">
                          <span>{c.document_name || c.source || "Matched passage"}</span>
                          {score !== undefined && (
                            <span className="font-mono text-xs tabular-nums">
                              sim: {(score * 100).toFixed(0)}%
                            </span>
                          )}
                        </div>
                        {c.passage && (
                          <p className="italic text-muted-foreground/90 bg-muted/40 rounded p-2">
                            "{c.passage}"
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </>
        )}

        {activeTab === "sources" && (
          <>
            {sources.length === 0 ? (
              <div className="text-center py-8 text-muted-foreground text-xs">
                No document sources attached to this response.
              </div>
            ) : (
              sources.map((src, idx) => (
                <div
                  key={idx}
                  className="rounded-xl border border-border bg-card/40 p-3 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 font-medium text-foreground">
                      <FileText className="w-4 h-4 text-primary shrink-0" />
                      <span className="truncate">
                        {src.document_name || `Document #${src.document_id ?? idx + 1}`}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 text-xs text-muted-foreground shrink-0">
                      {src.page_number !== undefined && src.page_number !== null && (
                        <span>p. {src.page_number}</span>
                      )}
                      {src.score !== undefined && (
                        <span className="font-mono bg-muted px-1.5 py-0.5 rounded">
                          {(src.score * 100).toFixed(0)}%
                        </span>
                      )}
                    </div>
                  </div>
                  {(src.snippet || src.content) && (
                    <p className="text-xs text-muted-foreground bg-muted/40 rounded-lg p-2.5 whitespace-pre-wrap leading-relaxed">
                      {src.snippet || src.content}
                    </p>
                  )}
                </div>
              ))
            )}
          </>
        )}

        {activeTab === "sql" && hasSql && (
          <div className="space-y-3">
            {executedSql && (
              <div className="rounded-xl border border-border bg-card/40 p-3 space-y-2">
                <div className="flex items-center gap-2 text-xs font-medium text-foreground">
                  <Code2 className="w-4 h-4 text-primary" />
                  <span>Executed SQL</span>
                </div>
                <pre className="text-xs font-mono bg-muted/60 rounded-lg p-3 overflow-x-auto text-foreground">
                  {executedSql}
                </pre>
              </div>
            )}
            {data.sql_data && (
              <div className="rounded-xl border border-border bg-card/40 p-3 space-y-1 text-xs">
                <div className="flex items-center gap-2 font-medium text-foreground mb-1">
                  <Database className="w-4 h-4 text-primary" />
                  <span>Execution Summary</span>
                </div>
                <div className="text-muted-foreground">
                  Status: <span className="text-foreground">{data.sql_data.status || "ok"}</span>
                </div>
                {data.sql_data.row_count !== undefined && (
                  <div className="text-muted-foreground">
                    Rows returned:{" "}
                    <span className="text-foreground">{data.sql_data.row_count}</span>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {activeTab === "trace" && hasTrace && (
          <div className="space-y-3">
            {/* Trace Summary Header */}
            <div className="rounded-xl border border-border bg-card/40 p-3 flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <GitBranch className="w-4 h-4 text-primary" />
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border ${
                    data.engine_trace?.fast_path === false
                      ? "bg-primary/15 text-primary border-primary/30"
                      : "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30"
                  }`}
                >
                  <Layers className="w-3 h-3" />
                  {data.engine_trace?.fast_path === false ? "Agentic ReAct" : "Fast-Path"}
                </span>
                <span className="text-xs text-muted-foreground">
                  {data.engine_trace?.react_steps ?? traceSteps.length} step
                  {(data.engine_trace?.react_steps ?? traceSteps.length) === 1 ? "" : "s"}
                </span>
              </div>
              {data.engine_trace?.total_ms !== undefined && data.engine_trace.total_ms > 0 && (
                <span className="inline-flex items-center gap-1 text-xs font-mono text-muted-foreground">
                  <Clock className="w-3 h-3" />
                  {Math.round(data.engine_trace.total_ms)} ms
                </span>
              )}
            </div>

            {/* Partial Synthesis Warning Banner */}
            {data.engine_trace?.partial_synthesis && (
              <div className="rounded-lg bg-amber-500/15 border border-amber-500/30 px-3 py-2 text-xs text-amber-700 dark:text-amber-300 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>
                  <strong>Partial Synthesis:</strong> Reasoning reached its step or time budget and synthesized this response from the evidence gathered so far.
                </span>
              </div>
            )}

            {/* Telemetry Breakdown */}
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {data.engine_trace?.route_type && (
                <div className="rounded-lg bg-muted/50 p-2">
                  <div className="text-xs text-muted-foreground">Route</div>
                  <div className="text-xs font-semibold text-foreground uppercase">
                    {data.engine_trace.route_type}
                  </div>
                </div>
              )}
              {data.engine_trace?.router_ms !== undefined && data.engine_trace.router_ms > 0 && (
                <div className="rounded-lg bg-muted/50 p-2">
                  <div className="text-xs text-muted-foreground">Router</div>
                  <div className="text-xs font-mono font-semibold tabular-nums text-foreground">
                    {Math.round(data.engine_trace.router_ms)} ms
                  </div>
                </div>
              )}
              {data.engine_trace?.retrieval_ms !== undefined && data.engine_trace.retrieval_ms > 0 && (
                <div className="rounded-lg bg-muted/50 p-2">
                  <div className="text-xs text-muted-foreground">Retrieval</div>
                  <div className="text-xs font-mono font-semibold tabular-nums text-foreground">
                    {Math.round(data.engine_trace.retrieval_ms)} ms
                  </div>
                </div>
              )}
              {data.engine_trace?.sql_ms !== undefined && data.engine_trace.sql_ms > 0 && (
                <div className="rounded-lg bg-muted/50 p-2">
                  <div className="text-xs text-muted-foreground">SQL</div>
                  <div className="text-xs font-mono font-semibold tabular-nums text-foreground">
                    {Math.round(data.engine_trace.sql_ms)} ms
                  </div>
                </div>
              )}
              {data.engine_trace?.mongo_ms !== undefined && data.engine_trace.mongo_ms > 0 && (
                <div className="rounded-lg bg-muted/50 p-2">
                  <div className="text-xs text-muted-foreground">MongoDB</div>
                  <div className="text-xs font-mono font-semibold tabular-nums text-foreground">
                    {Math.round(data.engine_trace.mongo_ms)} ms
                  </div>
                </div>
              )}
              {data.engine_trace?.grounding_ms !== undefined && data.engine_trace.grounding_ms > 0 && (
                <div className="rounded-lg bg-muted/50 p-2">
                  <div className="text-xs text-muted-foreground">Grounding</div>
                  <div className="text-xs font-mono font-semibold tabular-nums text-foreground">
                    {Math.round(data.engine_trace.grounding_ms)} ms
                  </div>
                </div>
              )}
              {data.engine_trace?.token_usage?.total_tokens !== undefined &&
                data.engine_trace.token_usage.total_tokens > 0 && (
                  <div className="rounded-lg bg-muted/50 p-2">
                    <div className="text-xs text-muted-foreground">Tokens</div>
                    <div className="text-xs font-mono font-semibold tabular-nums text-foreground">
                      {data.engine_trace.token_usage.total_tokens}
                    </div>
                  </div>
                )}
            </div>

            {Array.isArray(data.engine_trace?.guardrails_triggered) &&
              data.engine_trace!.guardrails_triggered!.length > 0 && (
                <div className="rounded-lg bg-rose-500/10 border border-rose-500/30 px-3 py-2 text-xs text-rose-600 dark:text-rose-300">
                  <strong>Guardrails triggered:</strong>{" "}
                  {data.engine_trace!.guardrails_triggered!.join(", ")}
                </div>
              )}

            {/* Ordered Step Timeline */}
            {traceSteps.length === 0 ? (
              <div className="rounded-xl border border-dashed border-border bg-card/30 p-4 text-center text-xs text-muted-foreground">
                {data.engine_trace?.fast_path === false
                  ? "No tool steps completed before reasoning ended."
                  : "Fast-path single-hop execution (no multi-step tool loop)."}
              </div>
            ) : (
              <div className="space-y-2.5">
              {traceSteps.map((s, idx) => {
                const statusLower = (s.status || "completed").toLowerCase();
                const statusClass =
                  statusLower === "completed"
                    ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30"
                    : statusLower === "error" || statusLower === "failed"
                    ? "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30"
                    : statusLower === "duplicate_blocked" || statusLower === "blocked"
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30"
                    : "bg-primary/15 text-primary border-primary/30";

                const hasArgs = s.args && typeof s.args === "object" && Object.keys(s.args).length > 0;

                return (
                  <div
                    key={`${s.step}-${idx}`}
                    className="rounded-xl border border-border bg-card/40 p-3 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="inline-flex items-center justify-center px-1.5 py-0.5 rounded bg-accent text-foreground font-mono text-xs font-semibold tabular-nums">
                          #{s.step}
                        </span>
                        <span className="font-medium text-foreground text-xs truncate">
                          {s.tool}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {s.duration_ms !== undefined && s.duration_ms !== null && (
                          <span className="text-xs font-mono tabular-nums text-muted-foreground">
                            {Math.round(s.duration_ms)} ms
                          </span>
                        )}
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium border ${statusClass}`}
                        >
                          {s.status}
                        </span>
                      </div>
                    </div>

                    {s.summary && (
                      <p className="text-xs text-muted-foreground leading-relaxed">{s.summary}</p>
                    )}

                    {hasArgs && (
                      <div className="rounded-lg bg-muted/40 border border-border/60 p-2 text-xs font-mono text-muted-foreground overflow-x-auto">
                        {JSON.stringify(s.args)}
                      </div>
                    )}

                    {s.sql_query && (
                      <pre className="text-xs font-mono bg-muted/60 rounded-lg p-2.5 overflow-x-auto text-foreground border border-border/60">
                        {s.sql_query}
                      </pre>
                    )}

                    {(s.doc_hits !== undefined || (s.row_count !== undefined && s.row_count !== null)) && (
                      <div className="flex items-center gap-3 pt-1 text-xs text-muted-foreground tabular-nums">
                        {s.doc_hits !== undefined && (
                          <span>
                            Doc hits: <strong className="text-foreground">{s.doc_hits}</strong>
                          </span>
                        )}
                        {s.row_count !== undefined && s.row_count !== null && (
                          <span>
                            Rows: <strong className="text-foreground">{s.row_count}</strong>
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
