import React, { useState } from "react";
import { API_BASE_URL } from "../config/api";
import {
  Sparkles,
  Send,
  Copy,
  Check,
  Code,
  Table,
  Clock,
  AlertCircle,
  Loader2,
  Database,
  RefreshCw,
} from "lucide-react";
import { Button } from "./ui/button";
import { Card, CardContent } from "./ui/card";
import { Input } from "./ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";
import { toast } from "sonner";

interface QueryChatMessage {
  id: string;
  query: string;
  generated_sql?: string;
  explanation?: string;
  columns?: string[];
  rows?: Record<string, any>[];
  row_count?: number;
  execution_time_ms?: number;
  status: "pending" | "success" | "error";
  error_detail?: string;
  timestamp: string;
}

interface QueryChatPanelProps {
  databases: any[];
  defaultDatabaseId?: number;
  onClose?: () => void;
}

const SAMPLE_QUESTIONS = [
  "Show me the top 10 users with their roles",
  "How many total orders are in the database?",
  "List active database connections and hosts",
  "Show the 5 most recently created records",
];

export function QueryChatPanel({
  databases,
  defaultDatabaseId,
  onClose,
}: QueryChatPanelProps) {
  const [selectedDbId, setSelectedDbId] = useState<string>(
    defaultDatabaseId ? String(defaultDatabaseId) : databases[0]?.id ? String(databases[0].id) : ""
  );
  const [inputQuery, setInputQuery] = useState("");
  const [messages, setMessages] = useState<QueryChatMessage[]>([]);
  const [isQuerying, setIsQuerying] = useState(false);
  const [copiedSqlId, setCopiedSqlId] = useState<string | null>(null);

  const handleSendQuery = async (queryToRun?: string) => {
    const activeQuery = queryToRun || inputQuery;
    if (!activeQuery.trim()) return;
    if (!selectedDbId) {
      toast.error("Please select a database first.");
      return;
    }

    const token = localStorage.getItem("token");
    if (!token) {
      toast.error("Authentication token missing. Please log in.");
      return;
    }

    const msgId = Date.now().toString();
    const newMsg: QueryChatMessage = {
      id: msgId,
      query: activeQuery,
      status: "pending",
      timestamp: new Date().toLocaleTimeString(),
    };

    setMessages((prev) => [...prev, newMsg]);
    if (!queryToRun) setInputQuery("");
    setIsQuerying(true);

    try {
      const response = await fetch(`${API_BASE_URL}/api/query`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          database_id: parseInt(selectedDbId, 10),
          query: activeQuery,
        }),
      });

      const data = await response.json();

      if (response.ok && data.status === "success") {
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === msgId
              ? {
                  ...msg,
                  status: "success",
                  generated_sql: data.generated_sql,
                  explanation: data.explanation,
                  columns: data.columns || [],
                  rows: data.rows || [],
                  row_count: data.row_count || 0,
                  execution_time_ms: data.execution_time_ms || 0,
                }
              : msg
          )
        );
      } else {
        const errDetail = data.error_detail || data.detail || "Query processing failed.";
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === msgId
              ? {
                  ...msg,
                  status: "error",
                  generated_sql: data.generated_sql || "",
                  explanation: data.explanation || "",
                  error_detail: errDetail,
                }
              : msg
          )
        );
        toast.error(`Query Error: ${errDetail}`);
      }
    } catch (err: any) {
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === msgId
            ? {
                ...msg,
                status: "error",
                error_detail: err.message || "Failed to communicate with backend.",
              }
            : msg
        )
      );
      toast.error("Network error executing query.");
    } finally {
      setIsQuerying(false);
    }
  };

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedSqlId(id);
    toast.success("SQL copied to clipboard!");
    setTimeout(() => setCopiedSqlId(null), 2000);
  };

  const selectedDb = databases.find((d) => String(d.id) === selectedDbId);

  return (
    <div className="flex flex-col h-full bg-card text-card-foreground rounded-[14px] overflow-hidden border border-border">
      {/* Header */}
      <div className="p-4 pr-12 border-b border-border bg-[radial-gradient(600px_160px_at_0%_0%,color-mix(in_srgb,var(--primary)_10%,transparent),transparent_70%)] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-primary text-primary-foreground rounded-[10px]">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-lg font-semibold text-foreground flex flex-wrap items-center gap-2">
              Conversational NL-to-SQL Engine
              <span className="font-mono text-[10px] uppercase tracking-[0.08em] bg-primary/10 text-primary px-2 py-0.5 rounded-full border border-primary/30">
                Gemini 2.5 Flash
              </span>
            </h2>
            <p className="text-xs text-muted-foreground">
              Query your relational databases using plain English with read-only security guardrails
            </p>
          </div>
        </div>

        {/* Database Selector */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <Database className="w-4 h-4 text-muted-foreground" />
            <Select value={selectedDbId} onValueChange={setSelectedDbId}>
              <SelectTrigger className="w-[220px] h-9">
                <SelectValue placeholder="Select Database" />
              </SelectTrigger>
              <SelectContent>
                {databases.map((db) => (
                  <SelectItem key={db.id} value={String(db.id)}>
                    {db.name} ({db.db_type})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {onClose && (
            <Button variant="ghost" size="sm" onClick={onClose}>
              Close
            </Button>
          )}
        </div>
      </div>

      {/* Main Messages Scroll Area */}
      <div className="flex-1 overflow-y-auto p-4 space-y-6 bg-background/40">
        {messages.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-12 px-4 text-center">
            <div className="p-4 bg-primary/10 text-primary ring-1 ring-primary/25 rounded-full mb-4">
              <Sparkles className="w-8 h-8" />
            </div>
            <h3 className="text-base font-semibold text-foreground mb-1">
              Ask any question about your data
            </h3>
            <p className="text-sm text-muted-foreground max-w-md mb-6">
              Our AI engine automatically introspects schema details, writes safe parameterized SQL,
              and executes it with 100-row capping.
            </p>

            {/* Suggested Prompts */}
            <div className="w-full max-w-lg space-y-2">
              <p className="font-mono text-[11px] text-muted-foreground uppercase tracking-[0.1em] text-left mb-2">
                Suggested Sample Questions
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {SAMPLE_QUESTIONS.map((q, idx) => (
                  <button
                    key={idx}
                    onClick={() => handleSendQuery(q)}
                    className="p-3 text-xs text-left bg-card hover:bg-primary/5 border border-border hover:border-primary/60 rounded-[10px] transition-colors text-foreground font-medium flex items-center justify-between group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span>{q}</span>
                    <Sparkles className="w-3.5 h-3.5 opacity-0 group-hover:opacity-100 text-primary transition-opacity ml-2 shrink-0" />
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div key={msg.id} className="space-y-3">
              {/* User Question Bubble */}
              <div className="flex justify-end">
                <div className="bg-primary text-primary-foreground px-4 py-2.5 rounded-2xl rounded-tr-none text-sm max-w-[80%] font-medium">
                  {msg.query}
                </div>
              </div>

              {/* AI Response Card */}
              <div className="flex justify-start">
                <div className="w-full max-w-[95%] bg-card border border-border rounded-[14px] overflow-hidden">
                  {msg.status === "pending" ? (
                    <div className="p-6 flex items-center gap-3 text-primary">
                      <Loader2 className="w-5 h-5 animate-spin" />
                      <span className="text-sm font-medium">
                        Introspecting schema & generating SQL with Gemini 2.5 Flash...
                      </span>
                    </div>
                  ) : msg.status === "error" ? (
                    <div className="p-4 bg-destructive/10 border-l-4 border-destructive text-foreground space-y-2">
                      <div className="flex items-center gap-2 font-semibold text-sm">
                        <AlertCircle className="w-4 h-4 text-destructive" />
                        Query Failed / Security Exception
                      </div>
                      <p className="text-xs text-muted-foreground">{msg.error_detail}</p>
                      {msg.generated_sql && (
                        <div className="mt-2 bg-background/60 border border-border p-2.5 rounded-lg text-xs font-mono overflow-x-auto">
                          {msg.generated_sql}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="divide-y divide-border">
                      {/* Explanation Header */}
                      {msg.explanation && (
                        <div className="p-4 bg-primary/5 text-sm text-foreground font-medium flex items-start gap-2.5">
                          <Sparkles className="w-4 h-4 text-primary mt-0.5 shrink-0" />
                          <span>{msg.explanation}</span>
                        </div>
                      )}

                      {/* SQL Code Block */}
                      {msg.generated_sql && (
                        <div className="p-4 bg-[#070A1A] text-[#EEF1FF] text-xs font-mono relative group">
                          <div className="flex items-center justify-between mb-2 text-[#A3AAC8] font-sans text-[11px] border-b border-[#1C2245] pb-1.5">
                            <span className="flex items-center gap-1.5 font-medium">
                              <Code className="w-3.5 h-3.5 text-[#3DF5FF]" />
                              Generated SQL ({selectedDb?.db_type || "SQL"})
                            </span>
                            <button
                              onClick={() => copyToClipboard(msg.generated_sql!, msg.id)}
                              className="flex items-center gap-1 px-2 py-0.5 rounded-md bg-[#10142B] hover:bg-[#1C2245] text-[#A3AAC8] transition-colors"
                            >
                              {copiedSqlId === msg.id ? (
                                <>
                                  <Check className="w-3 h-3 text-[#4BE3A0]" />
                                  <span className="text-[10px] text-[#4BE3A0]">Copied</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3 h-3" />
                                  <span className="text-[10px]">Copy SQL</span>
                                </>
                              )}
                            </button>
                          </div>
                          <pre className="overflow-x-auto leading-relaxed text-[#3DF5FF]">
                            {msg.generated_sql}
                          </pre>
                        </div>
                      )}

                      {/* Query Execution Metadata & Results */}
                      <div className="p-4 space-y-3">
                        <div className="flex items-center justify-between text-xs text-muted-foreground">
                          <div className="flex items-center gap-3">
                            <span className="flex items-center gap-1 bg-muted px-2 py-1 rounded-md text-foreground font-medium tabular-nums">
                              <Table className="w-3.5 h-3.5 text-primary" />
                              {msg.row_count} {msg.row_count === 1 ? "Row" : "Rows"}
                            </span>
                            <span className="flex items-center gap-1 bg-muted px-2 py-1 rounded-md text-foreground font-medium tabular-nums">
                              <Clock className="w-3.5 h-3.5 text-success" />
                              {msg.execution_time_ms} ms
                            </span>
                          </div>
                          <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-muted-foreground">Capped at LIMIT 100</span>
                        </div>

                        {/* Tabular Data Grid */}
                        {msg.rows && msg.rows.length > 0 ? (
                          <div className="border border-border rounded-[10px] overflow-auto max-h-[300px]">
                            <table className="w-full text-xs text-left border-collapse">
                              <thead className="bg-muted sticky top-0 z-10 font-mono text-[11px] uppercase tracking-[0.06em] font-normal text-muted-foreground border-b border-border">
                                <tr>
                                  {msg.columns?.map((col) => (
                                    <th key={col} className="px-3 py-2 border-r border-border last:border-r-0 whitespace-nowrap">
                                      {col}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody>
                                {msg.rows.map((row, rIdx) => (
                                  <tr key={rIdx} className="border-b border-border last:border-b-0 hover:bg-muted/50 transition-colors">
                                    {msg.columns?.map((col, cIdx) => (
                                      <td
                                        key={cIdx}
                                        className="px-3 py-2 border-r border-border last:border-r-0 text-foreground/85 max-w-[200px] truncate"
                                      >
                                        {row[col] === null ? (
                                          <span className="text-muted-foreground italic">null</span>
                                        ) : (
                                          String(row[col])
                                        )}
                                      </td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        ) : (
                          <div className="p-4 border border-border rounded-[10px] text-center text-xs text-muted-foreground bg-muted/40">
                            Query executed successfully but returned 0 rows.
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Input Bar */}
      <div className="p-3 border-t border-border bg-card flex items-center gap-2">
        <Input
          placeholder={
            selectedDb
              ? `Ask a question about '${selectedDb.name}' database...`
              : "Select a database to ask questions..."
          }
          value={inputQuery}
          onChange={(e) => setInputQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSendQuery();
            }
          }}
          disabled={isQuerying || !selectedDbId}
          className="flex-1 h-10 text-sm"
        />

        <Button
          onClick={() => handleSendQuery()}
          disabled={isQuerying || !inputQuery.trim() || !selectedDbId}
          className="h-10 px-4 gap-2"
        >
          {isQuerying ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <>
              <Send className="w-4 h-4" />
              <span>Query</span>
            </>
          )}
        </Button>
      </div>
    </div>
  );
}
