import { useState, useEffect, useRef } from "react";
import { useOutletContext, useSearchParams } from "react-router";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import { API_BASE_URL } from "../../config/api";
import { PageShell } from "../../components/shell/PageShell";
import {
  EvidenceInspector,
  EvidenceInspectorData,
  EngineTraceData,
  EngineTraceStep,
} from "../../components/EvidenceInspector";
import {
  MessageSquare,
  Plus,
  Trash2,
  Edit2,
  Check,
  X,
  Send,
  Sparkles,
  Database,
  FileText,
  Layers,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  Bot,
  User,
  Search,
  Clock,
  ArrowRight,
  RefreshCw,
  Table as TableIcon,
  Users,
  Lock,
  Menu,
  Flag,
  ShieldCheck,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Badge } from "../../components/ui/badge";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "../../components/ui/dialog";
import {
  canExecuteQueries,
  canModifyConversation,
  getConversationAccessBadge,
  getStoredUser,
} from "../../utils/permissions";
import { SafeMarkdown } from "../../components/SafeMarkdown";
import { ConfirmActionDialog } from "../../components/ConfirmActionDialog";

const cellNumberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

/** Display value for a SQL result cell: non-integer numbers get at most 2 decimals. */
export function formatCell(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "number") {
    if (!Number.isFinite(value) || Number.isInteger(value)) return String(value);
    return cellNumberFormat.format(value);
  }
  return String(value);
}

const FOLLOWUP_HEADING_RE =
  /^[ \t]*(?:#{1,6}[ \t]*)?\*{0,2}(?:suggested\s+follow[- ]?ups?|suggested\s+questions?|follow[- ]?up\s+questions?):?\*{0,2}[ \t]*$/i;
const FOLLOWUP_ITEM_RE = /^(?:\d+[.)]|-|\*|•)\s+/;

/** Remove the "Suggested Follow-ups" block (heading + items); the chips already show them. */
export function stripSuggestedFollowups(text: string): string {
  if (!text) return text;
  const lines = text.split(/\r?\n/);
  let heading = -1;
  lines.forEach((line, idx) => {
    if (FOLLOWUP_HEADING_RE.test(line)) heading = idx;
  });
  if (heading < 0) return text;
  let idx = heading + 1;
  let sawItem = false;
  while (idx < lines.length) {
    const line = lines[idx].trim();
    if (!line) {
      idx += 1;
      continue;
    }
    if (FOLLOWUP_ITEM_RE.test(line) || line.endsWith("?")) {
      sawItem = true;
      idx += 1;
      continue;
    }
    break;
  }
  if (!sawItem) return text;
  const before = lines.slice(0, heading).join("\n").trimEnd();
  const tail = lines.slice(idx).join("\n").trim();
  return before && tail ? `${before}\n\n${tail}` : before || tail;
}

/** Launch parameters from a deep link such as /dashboard/chat?database_id=18&source=database&prompt=... */
export function parseChatLaunchParams(params: URLSearchParams): {
  databaseId: number | null;
  source: "auto" | "documents" | "database" | null;
  prompt?: string;
} {
  const rawId = params.get("database_id");
  const parsedId = rawId && /^\d+$/.test(rawId) ? Number(rawId) : null;
  const databaseId = parsedId && parsedId > 0 ? parsedId : null;
  const rawSource = (params.get("source") || "").toLowerCase();
  const source =
    rawSource === "database" || rawSource === "documents" || rawSource === "auto"
      ? rawSource
      : databaseId
      ? "database"
      : null;
  const rawPrompt = params.get("prompt");
  const prompt = rawPrompt && rawPrompt.trim().length > 0 ? rawPrompt.trim() : undefined;
  return prompt ? { databaseId, source, prompt } : { databaseId, source };
}

interface SourceCitation {
  document_name: string;
  page_number?: number;
  content_type: string;
  reference_id?: string;
  snippet: string;
  score?: number;
  retrieval_similarity?: number;
  claim_support_score?: number;
  grounding_score?: number;
  grounding_status?: string;
  document_id?: number;
  chunk_id?: number;
  document_version?: number;
  is_grounded?: boolean;
}

interface SqlData {
  query: string;
  generated_sql: string;
  explanation: string;
  columns: string[];
  rows: Record<string, any>[];
  row_count: number;
  execution_time_ms: number;
  status: string;
  error_detail?: string;
}

export interface StructuredContextState {
  source_mode?: string;
  database_id?: number;
  database_name?: string;
  metric?: { id?: number; name: string; version?: number; status?: string };
  entities?: string[];
  dimensions?: string[];
  filters?: Array<{ field: string; op?: string; value: any }>;
  date_range?: { start?: string; end?: string; label?: string };
  timezone?: string;
  comparison?: { type: string; label: string };
}

export function ActiveContextBar({
  activeContext,
  isSharedReadOnly,
  onRemoveChip,
  onReset,
}: {
  activeContext: StructuredContextState | null;
  isSharedReadOnly?: boolean;
  onRemoveChip: (removeField: string, removeKey?: string) => void;
  onReset: () => void;
}) {
  if (
    !activeContext ||
    !(
      activeContext.database_name ||
      activeContext.metric?.name ||
      activeContext.date_range?.label ||
      activeContext.comparison?.label ||
      (activeContext.filters && activeContext.filters.length > 0) ||
      (activeContext.entities && activeContext.entities.length > 0)
    )
  ) {
    return null;
  }
  return (
    <div
      className="max-w-4xl mx-auto mb-2 flex flex-wrap items-center gap-1.5 text-xs"
      data-testid="active-context-bar"
    >
      <span className="text-muted-foreground font-medium mr-1">Active context:</span>
      {activeContext.database_name && (
        <span className="inline-flex items-center gap-1 bg-blue-500/10 text-blue-700 dark:text-blue-300 border border-blue-500/25 rounded-full px-2.5 py-0.5">
          <span>DB: {activeContext.database_name}</span>
          {!isSharedReadOnly && (
            <button
              type="button"
              aria-label="Remove database context"
              onClick={() => onRemoveChip("database")}
              className="hover:text-foreground cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </span>
      )}
      {activeContext.metric?.name && (
        <span className="inline-flex items-center gap-1 bg-accent text-accent-foreground border border-primary/25 rounded-full px-2.5 py-0.5">
          <span>Metric: {activeContext.metric.name}</span>
          {!isSharedReadOnly && (
            <button
              type="button"
              aria-label="Remove metric context"
              onClick={() => onRemoveChip("metric")}
              className="hover:text-foreground cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </span>
      )}
      {activeContext.filters?.map((f, fIdx) => (
        <span
          key={`${f.field}-${f.value}-${fIdx}`}
          className="inline-flex items-center gap-1 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/25 rounded-full px-2.5 py-0.5"
        >
          <span>
            {f.field} {f.op || "="} {String(f.value)}
          </span>
          {!isSharedReadOnly && (
            <button
              type="button"
              aria-label={`Remove filter ${f.field}`}
              onClick={() => onRemoveChip("filter", `${f.field}${f.op || "="}${f.value}`)}
              className="hover:text-emerald-950 cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </span>
      ))}
      {activeContext.date_range?.label && (
        <span className="inline-flex items-center gap-1 bg-purple-500/10 text-purple-700 dark:text-purple-300 border border-purple-500/25 rounded-full px-2.5 py-0.5">
          <span>Period: {activeContext.date_range.label}</span>
          {!isSharedReadOnly && (
            <button
              type="button"
              aria-label="Remove period context"
              onClick={() => onRemoveChip("date_range")}
              className="hover:text-foreground cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </span>
      )}
      {activeContext.comparison?.label && (
        <span className="inline-flex items-center gap-1 bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/25 rounded-full px-2.5 py-0.5">
          <span>vs {activeContext.comparison.label}</span>
          {!isSharedReadOnly && (
            <button
              type="button"
              aria-label="Remove comparison context"
              onClick={() => onRemoveChip("comparison")}
              className="hover:text-foreground cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          )}
        </span>
      )}
      {!isSharedReadOnly && (
        <button
          type="button"
          onClick={onReset}
          className="ml-auto text-xs text-muted-foreground hover:text-foreground underline cursor-pointer"
        >
          Reset context
        </button>
      )}
    </div>
  );
}

interface ChatMessage {
  id: number;
  sender_role: "user" | "assistant" | "system";
  content: string;
  query_type?: "rag" | "sql" | "hybrid" | "conversational" | "clarification" | "user";
  metadata_json?: {
    sources?: SourceCitation[];
    sql_data?: SqlData;
    suggestions?: string[];
    suggested_questions?: string[];
    clarification_needed?: boolean;
    clarification_options?: string[];
    interpreted_context?: StructuredContextState;
    revalidation_notices?: string[];
    sql_agent?: {
      attempts?: number;
      corrections_made?: boolean;
    };
    grounding?: {
      status?: "supported" | "partially_supported" | "unsupported" | "unverified" | "no_claims";
      confidence?: number;
      has_low_confidence?: boolean;
      disclaimer?: string;
      unverified_reason?: string;
      claim_coverage_ratio?: number;
      total_claims_count?: number;
      verified_claims_count?: number;
      skipped_claims_count?: number;
      verified_claims?: Array<{
        claim: string;
        is_grounded: boolean;
        score: number;
        raw_similarity?: number;
        source?: string;
        page_number?: number;
        reason?: string;
      }>;
    };
    route_decision?: {
      route_type: string;
      confidence: number;
      reasoning: string;
    };
    live_steps?: EngineTraceStep[];
    engine_trace?: EngineTraceData | null;
  };
  created_at: string;
}

interface ConversationItem {
  id: number;
  title: string;
  platform: string;
  created_at: string;
  updated_at: string;
  last_message?: string;
  message_count: number;
  user_id?: number | null;
  is_owner?: boolean;
  is_shared?: boolean;
}

export function stripSuggestionMarkdown(text: string): string {
  return text
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/__(.+?)__/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/(^|[^*\w])\*([^*\s](?:[^*]*[^*\s])?)\*(?!\*)/g, "$1$2")
    .replace(/(^|[^\w])_([^_\s](?:[^_]*[^_\s])?)_(?=$|[^\w])/g, "$1$2")
    .replace(/\s+/g, " ")
    .trim();
}

export function ChatPage() {
  const outletCtx = useOutletContext<DashboardOutletContext | undefined>();
  const currentUser = outletCtx?.currentUser ?? getStoredUser();
  const userCanExecuteQueries = canExecuteQueries(currentUser);
  // H5: deep links (DB Insights "Ask AI Analyst" / Decision Hub) preselect source, connection, and prompt.
  const [searchParams] = useSearchParams();
  const [launchParams] = useState(() => parseChatLaunchParams(searchParams));
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [activeConvId, setActiveConvId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [inputText, setInputText] = useState(() => launchParams.prompt ?? "");
  const [isLoading, setIsLoading] = useState(false);
  const [pinnedDatabaseId] = useState<number | null>(() =>
    userCanExecuteQueries ? launchParams.databaseId : null
  );
  const [sourcePreference, setSourcePreference] = useState<"auto" | "documents" | "database">(() =>
    launchParams.source === "database" && !userCanExecuteQueries ? "auto" : launchParams.source ?? "auto"
  );
  const [deepAnalysis, setDeepAnalysis] = useState(false);
  const [searchFilter, setSearchFilter] = useState("");
  const [isChatHistoryOpen, setIsChatHistoryOpen] = useState(false);
  const [isDesktopRailOpen, setIsDesktopRailOpen] = useState<boolean>(() => {
    try {
      return localStorage.getItem("dataspeak_chat_history_open") !== "false";
    } catch {
      return true;
    }
  });
  const toggleDesktopRail = (next?: boolean) => {
    setIsDesktopRailOpen((prev) => {
      const value = typeof next === "boolean" ? next : !prev;
      try {
        localStorage.setItem("dataspeak_chat_history_open", String(value));
      } catch {
        /* ignore */
      }
      return value;
    });
  };
  const [activeContext, setActiveContext] = useState<StructuredContextState | null>(null);
  const [contextVersion, setContextVersion] = useState<number>(0);

  const activeConv = conversations.find((c) => c.id === activeConvId);
  const isSharedReadOnly = Boolean(activeConv && activeConv.is_shared && !activeConv.is_owner);

  // Editing Title
  const [editingConvId, setEditingConvId] = useState<number | null>(null);
  const [editTitleText, setEditTitleText] = useState("");

  // Citation Inspection Modal
  const [selectedCitation, setSelectedCitation] = useState<SourceCitation | null>(null);
  const [expandedSources, setExpandedSources] = useState<Record<number, boolean>>({});
  const [evidenceDrawerData, setEvidenceDrawerData] = useState<EvidenceInspectorData | null>(null);
  const [reportMessageId, setReportMessageId] = useState<number | null>(null);
  const [reportCategory, setReportCategory] = useState("wrong_calculation");
  const [reportComment, setReportComment] = useState("");
  const [reportCorrection, setReportCorrection] = useState("");
  const [submittingReport, setSubmittingReport] = useState(false);

  const handleReportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reportMessageId) return;
    setSubmittingReport(true);
    try {
      const token = localStorage.getItem("token");
      const res = await fetch(`${API_BASE_URL}/api/feedback`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          message_id: reportMessageId,
          category: reportCategory,
          comment: reportComment.trim() || undefined,
          user_correction: reportCorrection.trim() || undefined,
        }),
      });
      if (!res.ok) throw new Error("Failed to submit feedback");
      toast.success("Issue reported to Feedback & Eval queue");
      setReportMessageId(null);
      setReportComment("");
      setReportCorrection("");
    } catch {
      toast.error("Failed to submit feedback");
    } finally {
      setSubmittingReport(false);
    }
  };

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const activeRequestIdRef = useRef<string | null>(null);
  const activeConvIdRef = useRef<number | null>(activeConvId);
  const skipNextFetchConvIdRef = useRef<number | null>(null);
  const token = localStorage.getItem("token");

  const getMessageSuggestions = (msg: ChatMessage): string[] => {
    if (msg.metadata_json?.suggestions && msg.metadata_json.suggestions.length > 0) {
      return msg.metadata_json.suggestions.map(stripSuggestionMarkdown).filter(Boolean);
    }
    if (msg.metadata_json?.suggested_questions && msg.metadata_json.suggested_questions.length > 0) {
      return msg.metadata_json.suggested_questions.map(stripSuggestionMarkdown).filter(Boolean);
    }
    if (msg.content) {
      const match = msg.content.match(/(?:\*{0,2}(?:suggested\s+follow[- ]?ups?|suggested\s+questions?|follow[- ]?up\s+questions?):?\*{0,2})\s*\n([\s\S]+)$/i);
      if (match) {
        const lines = match[1].split("\n");
        const res: string[] = [];
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          const isBullet = /^(?:\d+[\.\)]|\-|\*|•)\s+/.test(trimmed);
          if (!isBullet && !trimmed.endsWith("?")) {
            if (res.length > 0) break;
            continue;
          }
          let cleaned = trimmed.replace(/^(?:\d+[\.\)]|\-|\*|•)\s*/, "").trim();
          cleaned = stripSuggestionMarkdown(cleaned);
          cleaned = cleaned.replace(/^["'](.*?)["']$/, "$1").trim();
          if (cleaned && cleaned.length > 5 && !cleaned.toLowerCase().startsWith("suggested")) {
            res.push(cleaned);
          }
        }
        return res.slice(0, 4);
      }
    }
    return [];
  };

  useEffect(() => {
    activeConvIdRef.current = activeConvId;
  }, [activeConvId]);

  // Scroll to bottom
  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, isLoading]);

  // Clean up any in-flight stream on unmount
  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
        abortControllerRef.current = null;
      }
      activeRequestIdRef.current = null;
    };
  }, []);

  // Handle Stop Streaming
  const handleStopGeneration = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    activeRequestIdRef.current = null;
    setIsLoading(false);
    setMessages((prev) =>
      prev.map((m, idx) =>
        idx === prev.length - 1 && m.sender_role === "assistant"
          ? {
              ...m,
              content: m.content
                ? m.content + "\n\n*(Generation stopped by user)*"
                : "*(Generation cancelled)*"
            }
          : m
      )
    );
    setTimeout(() => inputRef.current?.focus(), 0);
  };

  // Handle Select Conversation with In-flight Stream Abort
  const handleSelectConversation = (id: number) => {
    if (id === activeConvId) return;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    activeRequestIdRef.current = null;
    setIsLoading(false);
    setActiveConvId(id);
  };

  // Fetch Conversation List
  const fetchConversations = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/conversations`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (res.ok) {
        const data: ConversationItem[] = await res.json();
        setConversations(data);
        if (data.length > 0 && activeConvIdRef.current === null) {
          setActiveConvId(data[0].id);
        }
      }
    } catch (err) {
      console.error("Failed to load conversations:", err);
    }
  };

  useEffect(() => {
    fetchConversations();
  }, []);

  // Fetch Active Conversation Messages
  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      setActiveContext(null);
      setContextVersion(0);
      return;
    }

    if (skipNextFetchConvIdRef.current === activeConvId) {
      skipNextFetchConvIdRef.current = null;
      return;
    }

    const fetchMessages = async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/api/conversations/${activeConvId}`, {
          headers: { Authorization: `Bearer ${token}` }
        });
        if (res.ok) {
          const data = await res.json();
          setMessages(data.messages || []);
          setActiveContext(data.context_state || null);
          setContextVersion(typeof data.context_version === "number" ? data.context_version : 0);
        }
      } catch (err) {
        console.error("Failed to load messages:", err);
      }
    };

    fetchMessages();
  }, [activeConvId]);

  useEffect(() => {
    if (!evidenceDrawerData && reportMessageId === null) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (reportMessageId !== null) setReportMessageId(null);
        else if (evidenceDrawerData) setEvidenceDrawerData(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [evidenceDrawerData, reportMessageId]);

  // Handle New Conversation
  const handleNewChat = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    activeRequestIdRef.current = null;
    setIsLoading(false);
    setActiveConvId(null);
    setMessages([]);
    setActiveContext(null);
    setContextVersion(0);
    setInputText("");
  };

  const handleRemoveContextChip = async (removeField: string, removeKey?: string) => {
    if (!activeConvId || isSharedReadOnly) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/conversations/${activeConvId}/context`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          expected_context_version: contextVersion,
          remove_field: removeField,
          remove_key: removeKey,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        setActiveContext(data.context_state || null);
        setContextVersion(typeof data.context_version === "number" ? data.context_version : 0);
      } else if (res.status === 409) {
        toast.info("Context was updated by another turn; refreshing...");
      }
    } catch {
      toast.error("Failed to update conversation context");
    }
  };

  const handleResetContext = async () => {
    if (!activeConvId || isSharedReadOnly) return;
    try {
      const res = await fetch(`${API_BASE_URL}/api/conversations/${activeConvId}/context`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setActiveContext(null);
        setContextVersion(typeof data.context_version === "number" ? data.context_version : 0);
        toast.success("Analysis context reset");
      }
    } catch {
      toast.error("Failed to reset context");
    }
  };

  // Handle Send Message with True Token Streaming
  const handleSendMessage = async (customPrompt?: string) => {
    if (isSharedReadOnly) {
      toast.error("This conversation is shared with you as read-only. Only the creator can send messages.");
      return;
    }

    const textToSend = customPrompt || inputText;
    if (!textToSend.trim() || isLoading) return;

    const userMessageContent = textToSend.trim();
    setInputText("");

    // Optimistic user message
    const tempUserMsg: ChatMessage = {
      id: Date.now(),
      sender_role: "user",
      content: userMessageContent,
      query_type: "user",
      created_at: new Date().toISOString()
    };

    // Placeholder assistant message for incremental token streaming
    const assistantPlaceholderId = Date.now() + 1;
    const tempAssistantMsg: ChatMessage = {
      id: assistantPlaceholderId,
      sender_role: "assistant",
      content: "",
      created_at: new Date().toISOString()
    };

    setMessages((prev) => [...prev, tempUserMsg, tempAssistantMsg]);
    setIsLoading(true);

    const currentRequestId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `req_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;
    activeRequestIdRef.current = currentRequestId;
    const initialConvId = activeConvId;

    const abortCtrl = new AbortController();
    abortControllerRef.current = abortCtrl;

    try {
      const res = await fetch(`${API_BASE_URL}/api/chat`, {
        method: "POST",
        signal: abortCtrl.signal,
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          conversation_id: activeConvId,
          query: userMessageContent,
          source_preference: sourcePreference,
          database_id:
            sourcePreference === "database" && pinnedDatabaseId ? pinnedDatabaseId : undefined,
          deep_analysis: deepAnalysis,
          stream: true,
          expected_context_version: activeConvId ? contextVersion : undefined,
        })
      });

      if (!res.ok) {
        let errDetail = "Failed to generate response";
        try {
          const errJson = await res.json();
          if (errJson.detail) errDetail = errJson.detail;
        } catch {}
        throw new Error(errDetail);
      }

      if (!res.body) {
        throw new Error("No response body received from server");
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        if (abortCtrl.signal.aborted || activeRequestIdRef.current !== currentRequestId) {
          try {
            await reader.cancel();
          } catch {}
          return;
        }

        const { done, value } = await reader.read();
        if (done) {
          // The final SSE frame is not required to end with a blank line.
          // Flush the decoder and give the existing frame parser one last
          // delimiter so the UI receives the persisted completion metadata.
          buffer += decoder.decode();
          if (!buffer.trim()) break;
          buffer += "\n\n";
        } else {
          buffer += decoder.decode(value, { stream: true });
        }
        buffer = buffer.replace(/\r\n/g, "\n");
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";

        for (const part of parts) {
          if (abortCtrl.signal.aborted || activeRequestIdRef.current !== currentRequestId) {
            try {
              await reader.cancel();
            } catch {}
            return;
          }

          const lines = part.split("\n");
          let eventType = "message";
          const dataLines: string[] = [];
          for (const line of lines) {
            if (line.startsWith("event:")) {
              eventType = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trimStart());
            }
          }
          if (dataLines.length === 0) continue;
          const jsonStr = dataLines.join("\n").trim();
          if (!jsonStr || jsonStr === "[DONE]") continue;

          try {
            const parsed = JSON.parse(jsonStr);

            if (eventType === "step" && typeof parsed.step === "number") {
              setMessages((prev) =>
                prev.map((m) => {
                  if (m.id !== assistantPlaceholderId) return m;
                  const existing = m.metadata_json?.live_steps || [];
                  const nextStep: EngineTraceStep = {
                    step: parsed.step,
                    tool: parsed.tool || "tool",
                    status: parsed.status || "running",
                    summary: parsed.summary,
                    duration_ms: parsed.duration_ms,
                    args: parsed.args,
                    sql_query: parsed.sql_query,
                    doc_hits: parsed.doc_hits,
                    row_count: parsed.row_count,
                  };
                  const idx = existing.findIndex((s) => s.step === nextStep.step);
                  const updated =
                    idx >= 0
                      ? existing.map((s, i) => (i === idx ? { ...s, ...nextStep } : s))
                      : [...existing, nextStep].sort((a, b) => a.step - b.step);
                  return {
                    ...m,
                    metadata_json: {
                      ...m.metadata_json,
                      live_steps: updated,
                    },
                  };
                })
              );
              continue;
            }

            if (parsed.error) {
              toast.error(parsed.error);
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantPlaceholderId
                    ? { ...m, content: m.content || `*(Error: ${parsed.error})*` }
                    : m
                )
              );
            }

            if (parsed.chunk) {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantPlaceholderId
                    ? { ...m, content: m.content + parsed.chunk }
                    : m
                )
              );
            }

            if (parsed.done) {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantPlaceholderId
                    ? {
                        ...m,
                        id: parsed.message_id || m.id,
                        content:
                          typeof parsed.replaced_answer === "string"
                            ? parsed.replaced_answer
                            : m.content,
                        query_type: parsed.query_type || m.query_type,
                        metadata_json: {
                          ...m.metadata_json,
                          sources: parsed.sources,
                          sql_data: parsed.sql_data,
                          grounding: parsed.grounding,
                          sql_agent: parsed.sql_agent,
                          engine_trace: parsed.engine_trace || null,
                          suggestions: parsed.suggestions || parsed.suggested_questions || [],
                          clarification_needed: parsed.clarification_needed,
                          clarification_options: parsed.clarification_options,
                          interpreted_context: parsed.interpreted_context,
                          revalidation_notices: parsed.revalidation_notices,
                        }
                      }
                    : m
                )
              );

              if (parsed.context_state !== undefined) {
                setActiveContext(parsed.context_state || null);
              }
              if (typeof parsed.context_version === "number") {
                setContextVersion(parsed.context_version);
              }
              if (Array.isArray(parsed.revalidation_notices) && parsed.revalidation_notices.length > 0) {
                toast.info(parsed.revalidation_notices[0]);
              }
              if (parsed.context_conflict) {
                toast.info("Another message updated the conversation context concurrently.");
              }

              if (
                parsed.conversation_id &&
                (!activeConvIdRef.current || activeConvIdRef.current === initialConvId)
              ) {
                if (initialConvId === null) {
                  skipNextFetchConvIdRef.current = parsed.conversation_id;
                }
                setActiveConvId(parsed.conversation_id);
              }
              fetchConversations();
            }
          } catch {
            // Incomplete JSON chunk in buffer, will be completed in next frame
          }
        }

        if (done) break;
      }
    } catch (err: any) {
      if (err.name === "AbortError" || abortCtrl.signal.aborted || activeRequestIdRef.current !== currentRequestId) {
        return;
      }
      toast.error(err.message || "Failed to process chat query");
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantPlaceholderId
            ? {
                ...m,
                content:
                  m.content ||
                  "Sorry, I encountered an error connecting to the AI engine. Please try again."
              }
            : m
        )
      );
    } finally {
      if (activeRequestIdRef.current === currentRequestId) {
        abortControllerRef.current = null;
        activeRequestIdRef.current = null;
        setIsLoading(false);
      }
    }
  };

  const [convToDelete, setConvToDelete] = useState<ConversationItem | null>(null);
  const [isDeletingConv, setIsDeletingConv] = useState(false);

  // Delete Conversation
  const requestDeleteConversation = (e: React.MouseEvent, conv: ConversationItem) => {
    e.stopPropagation();
    if (!canModifyConversation(conv)) {
      toast.error("Permission denied: You cannot delete a shared conversation.");
      return;
    }
    setConvToDelete(conv);
  };

  const handleConfirmDeleteConversation = async () => {
    if (!convToDelete) return;
    const id = convToDelete.id;
    setIsDeletingConv(true);

    try {
      const res = await fetch(`${API_BASE_URL}/api/conversations/${id}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` }
      });
      if (res.ok) {
        toast.success("Conversation deleted");
        setConvToDelete(null);
        setConversations((prev) => prev.filter((c) => c.id !== id));
        if (activeConvId === id) {
          const remaining = conversations.filter((c) => c.id !== id);
          if (remaining.length > 0) {
            handleSelectConversation(remaining[0].id);
          } else {
            handleNewChat();
          }
        }
      } else {
        const errJson = await res.json().catch(() => null);
        toast.error(errJson?.detail || "Failed to delete conversation");
      }
    } catch (err) {
      toast.error("Failed to delete conversation");
    } finally {
      setIsDeletingConv(false);
    }
  };

  // Save Renamed Title
  const handleSaveRename = async (e: React.MouseEvent, id: number) => {
    e.stopPropagation();
    const targetConv = conversations.find((c) => c.id === id);
    if (targetConv && !canModifyConversation(targetConv)) {
      toast.error("Permission denied: You cannot rename a shared conversation.");
      setEditingConvId(null);
      return;
    }

    if (!editTitleText.trim()) return;

    try {
      const res = await fetch(`${API_BASE_URL}/api/conversations/${id}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ title: editTitleText.trim() })
      });
      if (res.ok) {
        toast.success("Conversation renamed");
        setConversations((prev) =>
          prev.map((c) => (c.id === id ? { ...c, title: editTitleText.trim() } : c))
        );
        setEditingConvId(null);
      } else {
        const errJson = await res.json().catch(() => null);
        toast.error(errJson?.detail || "Failed to rename conversation");
      }
    } catch (err) {
      toast.error("Failed to rename conversation");
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text);
    toast.success("Copied to clipboard");
  };

  const toggleSourceExpand = (msgId: number) => {
    setExpandedSources((prev) => ({
      ...prev,
      [msgId]: !prev[msgId]
    }));
  };

  const filteredConversations = conversations.filter((c) =>
    c.title.toLowerCase().includes(searchFilter.toLowerCase())
  );

  const samplePrompts = [
    { text: "What can DataSpeakAI do and how do I get started?", icon: Sparkles, pref: "auto" },
    { text: "How many total records or users are in our database?", icon: Database, pref: "database" },
    { text: "Summarize key findings from our uploaded documents", icon: FileText, pref: "documents" },
    { text: "Compare structured database numbers with our policy manual", icon: Layers, pref: "auto" }
  ];

  return (
    <PageShell fullBleed className="premium-page premium-chat-page relative flex-row min-h-0 h-[calc(100vh-4rem)] overflow-hidden">
      {/* 1. Left Conversation Sidebar */}
      {isChatHistoryOpen && (
        <button
          type="button"
          aria-label="Close chat history"
          className="fixed inset-0 z-20 bg-slate-950/50 backdrop-blur-xs lg:hidden"
          onClick={() => setIsChatHistoryOpen(false)}
        />
      )}
      <aside
        className={`chat-rail absolute inset-y-0 left-0 z-30 flex w-[min(19.5rem,calc(100vw-1rem))] flex-col border-r border-border/80 shadow-2xl transition-all duration-250 ease-in-out lg:static lg:z-auto lg:translate-x-0 lg:shadow-none ${
          isChatHistoryOpen ? "translate-x-0" : "-translate-x-full"
        } ${
          isDesktopRailOpen
            ? "lg:w-[19rem] lg:opacity-100"
            : "lg:w-0 lg:min-w-0 lg:border-r-0 lg:overflow-hidden lg:opacity-0 lg:pointer-events-none"
        }`}
      >
        <div className="p-4 border-b border-border/70 space-y-3 min-w-[17rem]">
          <div className="flex items-center gap-2">
            <Button
              onClick={handleNewChat}
              className="flex-1 h-10 justify-center gap-2 rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground shadow-xs font-semibold transition-colors cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              New Conversation
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Hide chat history"
              title="Hide chat history"
              onClick={() => {
                setIsChatHistoryOpen(false);
                toggleDesktopRail(false);
              }}
              className="h-10 w-10 shrink-0 rounded-xl border border-border/80 bg-muted/40 hover:bg-muted text-muted-foreground hover:text-foreground transition-colors cursor-pointer"
            >
              <PanelLeftClose className="w-4 h-4" />
            </Button>
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-muted-foreground absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <Input
              value={searchFilter}
              onChange={(e) => setSearchFilter(e.target.value)}
              placeholder="Search chat history..."
              className="pl-9 h-9 rounded-xl bg-muted/50 dark:bg-white/[0.04] border-border/80 text-xs focus-visible:ring-ring/40"
            />
          </div>
        </div>

        {/* Conversation List */}
        <div className="custom-sidebar-scroll flex-1 overflow-y-auto p-2.5 space-y-1.5">
          {filteredConversations.length === 0 ? (
            <div className="text-center py-12 px-4 text-muted-foreground text-xs">
              <div className="w-10 h-10 rounded-2xl bg-primary/10 text-primary flex items-center justify-center mx-auto mb-2.5">
                <MessageSquare className="w-5 h-5" />
              </div>
              <p className="font-medium text-foreground">No conversations yet</p>
              <p className="mt-1 text-xs text-muted-foreground">Start a new chat to explore your data.</p>
            </div>
          ) : (
            filteredConversations.map((conv) => {
              const isActive = conv.id === activeConvId;
              const isEditing = conv.id === editingConvId;

              return (
                <div
                  key={conv.id}
                  className={`group relative flex flex-col gap-1 p-3 rounded-xl transition-all border text-left ${
                    isActive
                      ? "bg-accent border-primary/40 shadow-xs"
                      : "border-transparent hover:bg-muted/60 dark:hover:bg-white/[0.04] hover:border-border/70"
                  }`}
                >
                  {isActive && (
                    <span
                      aria-hidden="true"
                      className="absolute left-0 top-2.5 bottom-2.5 w-1 rounded-r-full bg-primary"
                    />
                  )}
                  <div className="flex items-center justify-between gap-1">
                    {isEditing ? (
                      <div className="flex items-center gap-1 w-full" onClick={(e) => e.stopPropagation()}>
                        <Input
                          value={editTitleText}
                          onChange={(e) => setEditTitleText(e.target.value)}
                          className="h-7 text-xs"
                          autoFocus
                        />
                        <button
                          type="button"
                          aria-label="Save rename"
                          onClick={(e) => handleSaveRename(e, conv.id)}
                          className="p-1 hover:bg-primary/15 text-primary rounded-md"
                        >
                          <Check className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label="Cancel rename"
                          onClick={() => setEditingConvId(null)}
                          className="p-1 hover:bg-muted text-muted-foreground rounded-md"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            handleSelectConversation(conv.id);
                            setIsChatHistoryOpen(false);
                          }}
                          className="flex items-center gap-2 min-w-0 flex-1 text-left cursor-pointer rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          <MessageSquare
                            className={`w-3.5 h-3.5 flex-shrink-0 ${
                              isActive
                                ? "text-primary"
                                : "text-muted-foreground group-hover:text-foreground"
                            }`}
                          />
                          <span
                            className="text-xs font-semibold truncate text-foreground"
                          >
                            {conv.title}
                          </span>
                        </button>
                        {canModifyConversation(conv) ? (
                          <div className="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 flex items-center gap-0.5 transition-opacity">
                            <button
                              type="button"
                              aria-label={`Rename ${conv.title}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                setEditingConvId(conv.id);
                                setEditTitleText(conv.title);
                              }}
                              className="p-1 hover:bg-muted text-muted-foreground hover:text-foreground rounded-md"
                              title="Rename"
                            >
                              <Edit2 className="w-3 h-3" />
                            </button>
                            <button
                              type="button"
                              aria-label={`Delete ${conv.title}`}
                              onClick={(e) => requestDeleteConversation(e, conv)}
                              className="p-1 hover:bg-rose-500/15 text-rose-500 rounded-md"
                              title="Delete"
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          </div>
                        ) : (
                          <div className="opacity-0 group-hover:opacity-100 flex items-center gap-1 text-xs text-amber-600 dark:text-amber-400 font-medium transition-opacity">
                            <Lock className="w-2.5 h-2.5" />
                            <span>Read-only</span>
                          </div>
                        )}
                      </>
                    )}
                  </div>

                  {conv.last_message && !isEditing && (
                    <p className="text-xs text-muted-foreground truncate pl-5">
                      {conv.last_message.replace(/[#*`_>~]/g, "").replace(/\s+/g, " ").trim()}
                    </p>
                  )}

                  <div className="flex items-center gap-2 pl-5 pt-0.5 text-xs text-muted-foreground/85 tabular-nums">
                    <Clock className="w-2.5 h-2.5" />
                    <span>{new Date(conv.updated_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}</span>
                    <span>•</span>
                    <span>{conv.message_count} msgs</span>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </aside>

      {/* 2. Main Chat Thread Panel */}
      <section aria-label="Conversation" className="min-w-0 flex-1 flex flex-col bg-transparent overflow-hidden">
        {/* Frosted Glass Chat Header */}
        <header className="chat-header-glass min-h-16 border-b border-border/80 px-4 sm:px-6 py-2.5 flex flex-wrap items-center justify-between gap-3 flex-shrink-0 z-10">
          <div className="min-w-0 flex flex-1 items-center gap-3">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Open chat history"
              title="Open chat history"
              className="h-8 w-8 flex-shrink-0 rounded-lg border border-border/70 bg-muted/40 hover:bg-muted lg:hidden"
              onClick={() => setIsChatHistoryOpen(true)}
            >
              <Menu className="w-4 h-4" />
            </Button>
            {!isDesktopRailOpen && (
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label="Show chat history"
                title="Show chat history"
                className="hidden lg:inline-flex h-9 w-9 flex-shrink-0 rounded-xl border border-border/80 bg-muted/40 hover:bg-muted text-muted-foreground hover:text-foreground cursor-pointer"
                onClick={() => toggleDesktopRail(true)}
              >
                <PanelLeftOpen className="w-4 h-4" />
              </Button>
            )}
            <div className="relative w-9 h-9 rounded-xl bg-primary flex items-center justify-center text-primary-foreground shadow-xs shrink-0">
              <Bot className="w-4.5 h-4.5" />
              <span className="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full bg-emerald-400 ring-2 ring-card" />
            </div>
            <div className="min-w-0">
              <h1 className="text-sm font-bold text-foreground flex items-center gap-2 flex-wrap">
                <span className="truncate max-w-[min(42vw,24rem)]">{activeConv?.title || "Unified Conversational Assistant"}</span>
                {isSharedReadOnly && (
                  <Badge variant="outline" className="text-xs bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30 gap-1 font-medium">
                    <Users className="w-3 h-3" />
                    Shared (Read-Only)
                  </Badge>
                )}
                {activeConv?.is_shared && activeConv?.is_owner && (
                  <Badge variant="outline" className="text-xs bg-accent text-accent-foreground border-primary/30 gap-1 font-medium">
                    <Users className="w-3 h-3" />
                    Shared with Team
                  </Badge>
                )}
                {activeConv && !activeConv.is_shared && (
                  <Badge variant="outline" className="text-xs text-muted-foreground border-border/80 bg-muted/40 font-medium px-2 py-0">
                    Private
                  </Badge>
                )}
              </h1>
              <p className="text-xs text-muted-foreground truncate">
                Grounded Multi-Modal RAG &amp; NL-to-SQL Intelligence
              </p>
            </div>
          </div>

          {/* Sleek Compact Source Engine Pill Switcher (No Scrollbar!) */}
          <div className="no-scrollbar w-full overflow-x-auto sm:w-auto">
            <div className="flex w-max items-center gap-2 sm:ml-auto">
              <span className="text-xs text-muted-foreground font-medium hidden xl:inline">Engine:</span>
              <div className="inline-flex items-center rounded-xl border border-border/80 p-1 bg-muted/60 dark:bg-white/[0.04] text-xs gap-0.5">
                <button
                  type="button"
                  onClick={() => setSourcePreference("auto")}
                  className={`px-3 py-1.5 rounded-lg font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
                    sourcePreference === "auto"
                      ? "bg-card text-foreground shadow-xs ring-1 ring-primary/30"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/70 dark:hover:bg-white/[0.05]"
                  }`}
                >
                  <Sparkles className="w-3.5 h-3.5 text-primary" />
                  <span>Auto</span>
                </button>
                <button
                  type="button"
                  onClick={() => setSourcePreference("documents")}
                  className={`px-3 py-1.5 rounded-lg font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
                    sourcePreference === "documents"
                      ? "bg-card dark:bg-emerald-500/20 text-emerald-700 dark:text-emerald-200 shadow-xs ring-1 ring-emerald-500/25"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/70 dark:hover:bg-white/[0.05]"
                  }`}
                >
                  <FileText className="w-3.5 h-3.5 text-emerald-500 dark:text-emerald-400" />
                  <span>Docs (RAG)</span>
                </button>
                <button
                  type="button"
                  disabled={!userCanExecuteQueries}
                  title={
                    userCanExecuteQueries
                      ? "Query connected databases"
                      : "Your Viewer role has read-only Knowledge Base access"
                  }
                  onClick={() => setSourcePreference("database")}
                  className={`px-3 py-1.5 rounded-lg font-semibold transition-all flex items-center gap-1.5 ${
                    !userCanExecuteQueries
                      ? "opacity-45 cursor-not-allowed text-muted-foreground"
                      : sourcePreference === "database"
                      ? "bg-card dark:bg-violet-500/22 text-violet-700 dark:text-violet-200 shadow-xs ring-1 ring-violet-500/25"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/70 dark:hover:bg-white/[0.05]"
                  }`}
                >
                  <Database className="w-3.5 h-3.5 text-violet-500 dark:text-violet-400" />
                  <span>Database (SQL)</span>
                </button>
              </div>
            </div>
          </div>
        </header>

        {/* Message Thread Scroll Area */}
        <div className="custom-sidebar-scroll min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-8 space-y-6">
          {messages.length === 0 ? (
            <div className="max-w-2xl mx-auto py-14 text-center space-y-7">
              <div className="relative w-16 h-16 rounded-2xl bg-primary/10 border border-primary/25 flex items-center justify-center mx-auto text-primary shadow-xs">
                <Sparkles className="w-8 h-8" />
              </div>
              <div className="space-y-2">
                <h3 className="text-2xl font-bold tracking-tight text-foreground">
                  How can I assist with your data today?
                </h3>
                <p className="text-sm text-muted-foreground max-w-md mx-auto leading-relaxed">
                  Ask natural language questions across your uploaded PDFs, knowledge base manuals, or connected SQL &amp; NoSQL databases.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 pt-2 text-left">
                {samplePrompts.map((p, idx) => {
                  const Icon = p.icon;
                  return (
                    <button
                      key={idx}
                      onClick={() => {
                        const effectivePref =
                          !userCanExecuteQueries && p.pref === "database" ? "documents" : p.pref;
                        setSourcePreference(effectivePref as any);
                        handleSendMessage(p.text);
                      }}
                      className="p-4 rounded-2xl border border-border/80 hover:border-primary/50 bg-card hover:bg-accent/50 hover:-translate-y-0.5 transition-all text-left group shadow-xs hover:shadow-md cursor-pointer"
                    >
                      <div className="flex items-center gap-2 mb-2 text-xs font-semibold text-foreground group-hover:text-primary">
                        <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-primary/10 text-primary">
                          <Icon className="w-3.5 h-3.5" />
                        </span>
                        <span>Prompt Suggestion</span>
                      </div>
                      <p className="text-xs text-muted-foreground leading-relaxed">{p.text}</p>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            messages.map((msg) => {
              const isUser = msg.sender_role === "user";
              const sources = msg.metadata_json?.sources || [];
              const sqlData = msg.metadata_json?.sql_data;
              const routeType = msg.query_type || "rag";
              const isSourcesExpanded = !!expandedSources[msg.id];
              const suggestions = getMessageSuggestions(msg);

              return (
                <div
                  key={msg.id}
                  className={`flex w-full max-w-3xl gap-2 sm:gap-3 ${isUser ? "ml-auto flex-row-reverse" : "mr-auto"}`}
                >
                  {/* Avatar */}
                  <div
                    className={`w-8 h-8 rounded-xl flex items-center justify-center flex-shrink-0 text-xs ${
                      isUser
                        ? "bg-primary text-primary-foreground font-semibold shadow-xs"
                        : "bg-muted border border-border text-primary shadow-xs"
                    }`}
                  >
                    {isUser ? <User className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
                  </div>

                  {/* Bubble Content */}
                  <div className={`min-w-0 space-y-3 max-w-[calc(100%-2.5rem)] sm:max-w-[85%] ${isUser ? "items-end" : "items-start"}`}>
                    <div
                      className={`p-4 sm:p-5 rounded-2xl text-[13px] leading-relaxed ${
                        isUser
                          ? "bg-primary text-primary-foreground rounded-tr-xs shadow-xs"
                          : "chat-assistant-bubble text-foreground rounded-tl-xs"
                      }`}
                    >
                      {/* Engine Tag for Assistant */}
                      {!isUser && (
                        <div className="flex items-center justify-between gap-2 mb-2 pb-2 border-b border-border">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            {routeType === "rag" && (
                              <Badge variant="outline" className="bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25 text-xs">
                                <FileText className="w-2.5 h-2.5 mr-1" />
                                RAG Knowledge Base
                              </Badge>
                            )}
                            {routeType === "sql" && (
                              <Badge variant="outline" className="bg-violet-500/10 text-violet-700 dark:text-violet-300 border-violet-500/25 text-xs">
                                <Database className="w-2.5 h-2.5 mr-1" />
                                SQL Database Query
                              </Badge>
                            )}
                            {routeType === "hybrid" && (
                              <Badge variant="outline" className="bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-500/25 text-xs">
                                <Layers className="w-2.5 h-2.5 mr-1" />
                                Hybrid Multi-Source
                              </Badge>
                            )}
                            {routeType === "conversational" && (
                              <Badge variant="outline" className="bg-accent text-accent-foreground border-primary/25 text-xs">
                                <Bot className="w-2.5 h-2.5 mr-1" />
                                Platform Assistant
                              </Badge>
                            )}
                            {msg.metadata_json?.sql_agent?.corrections_made && (
                              <Badge variant="outline" className="bg-accent text-accent-foreground border-primary/25 text-xs">
                                <Sparkles className="w-2.5 h-2.5 mr-1" />
                                Self-Corrected (Attempt {msg.metadata_json.sql_agent.attempts || 2})
                              </Badge>
                            )}
                          </div>
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              aria-label="Inspect evidence"
                              onClick={() =>
                                setEvidenceDrawerData({
                                  message_id: msg.id,
                                  answer: msg.content,
                                  query_type: msg.query_type,
                                  sources: msg.metadata_json?.sources || [],
                                  grounding_data: msg.metadata_json?.grounding || (msg as any).grounding_data || null,
                                  sql_data: msg.metadata_json?.sql_data || null,
                                  sql_agent: msg.metadata_json?.sql_agent || null,
                                  engine_trace: msg.metadata_json?.engine_trace || null,
                                })
                              }
                              className="text-muted-foreground hover:text-primary px-1.5 py-0.5 rounded text-xs inline-flex items-center gap-1 transition-colors"
                              title="Inspect Evidence"
                            >
                              <ShieldCheck className="w-3 h-3" />
                              Inspect Evidence
                            </button>
                            <button
                              type="button"
                              aria-label="Report issue on response"
                              onClick={() => setReportMessageId(msg.id)}
                              className="text-muted-foreground hover:text-destructive px-1.5 py-0.5 rounded text-xs inline-flex items-center gap-1 transition-colors"
                              title="Report issue"
                            >
                              <Flag className="w-3 h-3" />
                              Report issue
                            </button>
                            <button
                              type="button"
                              aria-label="Copy response"
                              onClick={() => copyToClipboard(msg.content)}
                              className="text-muted-foreground hover:text-foreground p-1 rounded transition-colors"
                              title="Copy response"
                            >
                              <Copy className="w-3 h-3" />
                            </button>
                          </div>
                        </div>
                      )}

                      {/* Live / Persisted ReAct Step Badges */}
                      {!isUser && (() => {
                        const stepBadges =
                          msg.metadata_json?.engine_trace?.step_trace?.length
                            ? msg.metadata_json.engine_trace.step_trace
                            : msg.metadata_json?.live_steps || [];
                        if (stepBadges.length === 0) return null;
                        return (
                          <div className="flex flex-wrap items-center gap-1.5 mb-2.5" data-testid="react-step-badges">
                            {stepBadges.map((s) => {
                              const st = (s.status || "running").toLowerCase();
                              const pillStyle =
                                st === "completed"
                                  ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                                  : st === "error" || st === "failed"
                                  ? "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30"
                                  : st === "duplicate_blocked" || st === "blocked"
                                  ? "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30"
                                  : "bg-primary/15 text-primary border-primary/30";
                              return (
                                <span
                                  key={s.step}
                                  title={s.summary || `${s.tool} (${s.status})`}
                                  className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium border ${pillStyle}`}
                                >
                                  {st === "running" && (
                                    <span className="w-1.5 h-1.5 rounded-full bg-current animate-pulse" />
                                  )}
                                  <span className="font-mono">#{s.step}</span>
                                  <span>{s.tool}</span>
                                  {s.duration_ms !== undefined && s.duration_ms !== null && (
                                    <span className="opacity-75 font-mono tabular-nums">
                                      {Math.round(s.duration_ms)}ms
                                    </span>
                                  )}
                                </span>
                              );
                            })}
                          </div>
                        );
                      })()}

                      {/* Natural Language Message Body */}
                      {isUser ? (
                        <div className="whitespace-pre-wrap">{msg.content}</div>
                      ) : (
                        <div className="min-w-0 break-words">
                          {msg.content ? (
                            <SafeMarkdown
                              content={
                                suggestions.length > 0 ? stripSuggestedFollowups(msg.content) : msg.content
                              }
                              onCitationClick={(citeText) => {
                                const match = sources.find((s) =>
                                  citeText.toLowerCase().includes(s.document_name.toLowerCase())
                                );
                                if (match) setSelectedCitation(match);
                              }}
                            />
                          ) : isLoading ? (
                            <span className="inline-flex items-center gap-1.5 text-muted-foreground py-1">
                              <span className="w-1.5 h-1.5 rounded-full bg-blue-500 animate-pulse" />
                              <span className="w-1.5 h-1.5 rounded-full bg-blue-500 animate-pulse [animation-delay:150ms]" />
                              <span className="w-1.5 h-1.5 rounded-full bg-blue-500 animate-pulse [animation-delay:300ms]" />
                              <span className="text-xs ml-1 text-muted-foreground">Thinking & streaming...</span>
                            </span>
                          ) : null}
                        </div>
                      )}

                      {/* Hallucination / Low Grounding Disclaimer */}
                      {msg.metadata_json?.grounding?.disclaimer && (
                        <div className="mt-2.5 p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-300 text-xs flex items-start gap-2">
                          <span className="font-semibold text-xs leading-none mt-0.5">⚠️</span>
                          <span className="leading-relaxed">{msg.metadata_json.grounding.disclaimer}</span>
                        </div>
                      )}
                    </div>

                    {/* SQL Execution Card (if present) */}
                    {sqlData && sqlData.status === "success" && (
                      <div className="bg-card border border-border rounded-xl p-3 shadow-xs space-y-2 text-xs">
                        <div className="flex items-center justify-between border-b border-border pb-2">
                          <div className="flex items-center gap-1.5 font-semibold text-foreground tabular-nums">
                            <TableIcon className="w-3.5 h-3.5 text-primary" />
                            <span>Executed SQL ({sqlData.row_count} rows • {sqlData.execution_time_ms}ms)</span>
                          </div>
                          <button
                            onClick={() => copyToClipboard(sqlData.generated_sql)}
                            className="text-xs text-primary hover:text-primary/80 flex items-center gap-1 font-medium"
                          >
                            <Copy className="w-3 h-3" />
                            Copy SQL
                          </button>
                        </div>

                        <pre className="p-2.5 rounded-lg bg-gray-900 text-gray-100 font-mono text-xs overflow-x-auto">
                          {sqlData.generated_sql}
                        </pre>

                        {/* Interactive Data Table Preview */}
                        {sqlData.rows.length > 0 && (
                          <div className="overflow-x-auto max-h-56 border border-border rounded-lg">
                            <table className="w-full text-left text-xs border-collapse tabular-nums">
                              <thead className="bg-muted/60 border-b border-border text-foreground font-semibold sticky top-0">
                                <tr>
                                  {sqlData.columns.map((col, cIdx) => (
                                    <th key={cIdx} className="p-2 border-r border-border last:border-r-0 whitespace-nowrap">
                                      {col}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-border">
                                {sqlData.rows.slice(0, 15).map((row, rIdx) => (
                                  <tr key={rIdx} className="hover:bg-muted/40">
                                    {sqlData.columns.map((col, cIdx) => (
                                      <td key={cIdx} className="p-2 border-r border-border last:border-r-0 text-muted-foreground whitespace-nowrap">
                                        {row[col] !== null ? formatCell(row[col]) : <span className="text-gray-300">NULL</span>}
                                      </td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Source Citations Section (if RAG chunks exist) */}
                    {sources.length > 0 && (
                      <div className="bg-card border border-border rounded-xl p-3 shadow-xs space-y-2">
                        <button
                          type="button"
                          onClick={() => toggleSourceExpand(msg.id)}
                          aria-expanded={isSourcesExpanded}
                          className="w-full flex items-center justify-between cursor-pointer text-xs font-semibold text-foreground hover:text-primary transition-colors select-none text-left"
                        >
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <FileText className="w-3.5 h-3.5 text-blue-600" />
                            <span>Grounding Sources ({sources.length} Citation{sources.length > 1 ? "s" : ""})</span>
                            {msg.metadata_json?.grounding && (
                              <Badge
                                variant="outline"
                                className={`text-xs px-2 py-0.5 font-medium ${
                                  msg.metadata_json.grounding.status === "supported"
                                    ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25"
                                    : msg.metadata_json.grounding.status === "partially_supported"
                                    ? "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25"
                                    : msg.metadata_json.grounding.status === "unverified"
                                    ? "bg-yellow-500/10 text-yellow-800 dark:text-yellow-300 border-yellow-500/30"
                                    : msg.metadata_json.grounding.status === "no_claims"
                                    ? "bg-muted text-muted-foreground border-border"
                                    : msg.metadata_json.grounding.status === "unsupported"
                                    ? "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25"
                                    : (msg.metadata_json.grounding.confidence ?? 0) >= 0.65
                                    ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25"
                                    : "bg-yellow-500/10 text-yellow-800 dark:text-yellow-300 border-yellow-500/30"
                                }`}
                                title={msg.metadata_json.grounding.unverified_reason || msg.metadata_json.grounding.disclaimer || undefined}
                              >
                                {msg.metadata_json.grounding.status === "supported"
                                  ? `Verified (${msg.metadata_json.grounding.verified_claims_count ?? 0}/${msg.metadata_json.grounding.total_claims_count ?? 0} claims)`
                                  : msg.metadata_json.grounding.status === "partially_supported"
                                  ? `Partial Grounding (${msg.metadata_json.grounding.verified_claims_count ?? 0}/${msg.metadata_json.grounding.total_claims_count ?? 0} claims)`
                                  : msg.metadata_json.grounding.status === "unverified"
                                  ? "⚠️ Unverified Evidence"
                                  : msg.metadata_json.grounding.status === "no_claims"
                                  ? "No Factual Claims"
                                  : msg.metadata_json.grounding.status === "unsupported"
                                  ? "Evidence Not Supported"
                                  : (msg.metadata_json.grounding.confidence ?? 0) >= 0.65
                                  ? "Verified Grounding"
                                  : "Unverified Grounding"}
                              </Badge>
                            )}
                          </div>
                          {isSourcesExpanded ? (
                            <ChevronUp className="w-3.5 h-3.5 text-muted-foreground" />
                          ) : (
                            <ChevronDown className="w-3.5 h-3.5 text-muted-foreground" />
                          )}
                        </button>

                        {/* Collapsible Citation Cards */}
                        {isSourcesExpanded && (
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-2 border-t border-border">
                            {sources.map((src, sIdx) => (
                              <div
                                key={sIdx}
                                className="w-full p-2.5 rounded-xl border border-border/80 hover:border-primary/50 bg-muted/40 dark:bg-white/[0.03] hover:bg-accent/50 transition-all space-y-1.5 text-left"
                              >
                                <button
                                  type="button"
                                  onClick={() => setSelectedCitation(src)}
                                  className="w-full text-left space-y-1 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg"
                                >
                                  <div className="flex items-center justify-between gap-2 text-xs font-semibold text-foreground">
                                    <span className="truncate max-w-[140px]">{src.document_name}</span>
                                    <div className="flex items-center gap-1 shrink-0 tabular-nums">
                                      {src.page_number && (
                                        <Badge variant="secondary" className="text-xs px-1.5 py-0">
                                          p. {src.page_number}
                                        </Badge>
                                      )}
                                      {src.retrieval_similarity !== undefined && (
                                        <Badge variant="outline" className="text-xs px-1.5 py-0 bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-500/25" title="Retrieval similarity">
                                          sim: {Math.round(src.retrieval_similarity * 100)}%
                                        </Badge>
                                      )}
                                      {(src.claim_support_score !== undefined || src.score !== undefined) && (
                                        <Badge
                                          variant="outline"
                                          className={`text-xs px-1.5 py-0 ${
                                            src.grounding_status === "unverified"
                                              ? "bg-yellow-500/10 text-yellow-800 dark:text-yellow-300 border-yellow-500/30"
                                              : (src.claim_support_score ?? src.score ?? 0) >= 0.65
                                              ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25"
                                              : "bg-muted text-muted-foreground border-border"
                                          }`}
                                        >
                                          {src.grounding_status === "unverified"
                                            ? "Unverified"
                                            : `support: ${Math.round((src.claim_support_score ?? src.score ?? 0) * 100)}%`}
                                        </Badge>
                                      )}
                                    </div>
                                  </div>
                                  <p className="text-xs text-muted-foreground line-clamp-2 leading-relaxed">
                                    "{src.snippet}"
                                  </p>
                                </button>
                                <div className="flex items-center justify-between text-xs text-primary font-medium pt-1">
                                  <button
                                    type="button"
                                    onClick={() => setSelectedCitation(src)}
                                    className="hover:underline cursor-pointer"
                                  >
                                    Inspect chunk
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setEvidenceDrawerData({
                                        message_id: msg.id,
                                        answer: msg.content,
                                        query_type: msg.query_type,
                                        sources: msg.metadata_json?.sources || [],
                                        grounding_data: msg.metadata_json?.grounding || null,
                                        sql_data: msg.metadata_json?.sql_data || null,
                                        sql_agent: msg.metadata_json?.sql_agent || null,
                                        engine_trace: msg.metadata_json?.engine_trace || null,
                                      });
                                    }}
                                    className="inline-flex items-center gap-1 underline hover:text-primary/80 cursor-pointer"
                                  >
                                    Inspect Evidence
                                    <ExternalLink className="w-3 h-3" />
                                  </button>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Clarification Option Pills (NR-4.1-C) */}
                    {!isUser &&
                      msg.query_type === "clarification" &&
                      Array.isArray(msg.metadata_json?.clarification_options) &&
                      msg.metadata_json.clarification_options.length > 0 && (
                        <div className="pt-1 flex flex-wrap items-center gap-1.5" data-testid="clarification-options">
                          <span className="text-xs font-medium text-amber-700 dark:text-amber-300 mr-1">Choose an option:</span>
                          {msg.metadata_json.clarification_options.map((opt, oIdx) => (
                            <button
                              key={oIdx}
                              type="button"
                              disabled={isLoading || isSharedReadOnly}
                              onClick={() => handleSendMessage(opt)}
                              className="text-xs bg-amber-500/10 text-amber-800 dark:text-amber-200 border border-amber-500/30 rounded-full px-3 py-1 hover:bg-amber-500/20 transition-colors cursor-pointer"
                            >
                              {opt}
                            </button>
                          ))}
                        </div>
                      )}

                    {/* Suggested Follow-up Questions Chips */}
                    {!isUser && suggestions.length > 0 && (
                      <div className="pt-1.5 flex flex-wrap items-center gap-2">
                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground font-semibold mr-0.5">
                          <Sparkles className="w-3.5 h-3.5 text-violet-500 dark:text-violet-400" />
                          <span>Suggested:</span>
                        </div>
                        {suggestions.map((sugg, sIdx) => (
                          <button
                            key={sIdx}
                            type="button"
                            disabled={isLoading}
                            onClick={() => {
                              setInputText(sugg);
                              inputRef.current?.focus();
                            }}
                            className={`chat-suggestion-chip text-xs font-medium rounded-full px-3.5 py-1.5 shadow-2xs flex items-center gap-1.5 group text-left ${
                              isLoading ? "opacity-50 cursor-not-allowed" : "cursor-pointer"
                            }`}
                            title={isLoading ? "Please wait for response" : "Click to populate chat input"}
                          >
                            <span>{sugg}</span>
                            <ArrowRight className="w-3 h-3 shrink-0 opacity-60 group-hover:opacity-100 group-hover:translate-x-0.5 transition-all" />
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}

          {/* Loading Typing Indicator */}
          {isLoading && (
            <div className="flex gap-3 max-w-2xl mr-auto items-center">
              <div className="w-8 h-8 rounded-xl bg-muted border border-border text-primary flex items-center justify-center shadow-xs">
                <Bot className="w-4 h-4 animate-pulse" />
              </div>
              <div className="chat-assistant-bubble px-4 py-3 rounded-2xl rounded-tl-xs flex items-center gap-2.5">
                <RefreshCw className="w-3.5 h-3.5 text-violet-500 animate-spin" />
                <span className="text-xs text-muted-foreground font-medium">
                  {deepAnalysis
                    ? "Running multi-step hybrid analysis..."
                    : sourcePreference === "database"
                    ? "Querying connected database..."
                    : sourcePreference === "documents"
                    ? "Searching knowledge base..."
                    : "Analyzing your question..."}
                </span>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* 3. Lavish Floating Glass Chat Composer Dock */}
        <div className="px-4 sm:px-6 pb-4 pt-2 flex-shrink-0">
          <ActiveContextBar
            activeContext={activeContext}
            isSharedReadOnly={isSharedReadOnly}
            onRemoveChip={handleRemoveContextChip}
            onReset={handleResetContext}
          />
          {isSharedReadOnly ? (
            <div className="max-w-4xl mx-auto p-3.5 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-center flex items-center justify-center gap-2.5 text-xs text-amber-800 dark:text-amber-200 shadow-xs">
              <Lock className="w-4 h-4 text-amber-600 dark:text-amber-400 flex-shrink-0" />
              <span>
                <strong>Read-Only Conversation:</strong> This thread was shared with you. You can review all answers, source citations, and query results, but only the creator can submit new messages.
              </span>
            </div>
          ) : (
            <div className="w-full max-w-4xl mx-auto space-y-2">
              <div className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  aria-pressed={deepAnalysis}
                  onClick={() => setDeepAnalysis((prev) => !prev)}
                  disabled={isLoading}
                  title="Force multi-step hybrid ReAct analysis across SQL and Knowledge Base sources"
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    deepAnalysis
                      ? "bg-accent text-accent-foreground border-primary/40 shadow-xs"
                      : "bg-muted/50 text-muted-foreground border-border hover:text-foreground hover:bg-muted"
                  }`}
                >
                  <Layers className={`w-3 h-3 ${deepAnalysis ? "text-primary" : "text-muted-foreground"}`} />
                  <span>Deep Analysis</span>
                </button>
                {deepAnalysis && (
                  <span className="text-xs text-muted-foreground">
                    Multi-step cross-source reasoning enabled
                  </span>
                )}
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  handleSendMessage();
                }}
                className="chat-composer-dock relative flex items-center w-full rounded-2xl p-1.5 transition-all"
              >
                <Input
                  ref={inputRef}
                  value={inputText}
                  onChange={(e) => setInputText(e.target.value)}
                  placeholder="Ask about your documents or databases..."
                  disabled={isLoading}
                  className="flex-1 h-11 border-0 bg-transparent dark:bg-transparent shadow-none focus-visible:ring-0 focus-visible:border-0 px-3.5 text-sm text-foreground placeholder:text-muted-foreground"
                />
                {isLoading ? (
                  <Button
                    type="button"
                    size="sm"
                    onClick={handleStopGeneration}
                    title="Stop generation"
                    className="h-9 px-3.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white shadow-sm flex items-center gap-1.5 text-xs font-semibold transition-all cursor-pointer shrink-0"
                  >
                    <div className="w-2.5 h-2.5 bg-white rounded-xs" />
                    <span>Stop</span>
                  </Button>
                ) : (
                  <Button
                    type="submit"
                    size="sm"
                    aria-label="Send message"
                    disabled={!inputText.trim()}
                    className="h-9 w-10 p-0 rounded-xl bg-primary hover:bg-primary/90 disabled:opacity-40 text-primary-foreground shadow-xs transition-colors cursor-pointer shrink-0"
                  >
                    <Send className="w-4 h-4" />
                  </Button>
                )}
              </form>
            </div>
          )}
          <div className="text-center mt-2.5">
            <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground/85">
              <Sparkles className="w-3 h-3 text-violet-500/80" />
              Grounded AI responses powered by your tenant&apos;s connected databases &amp; knowledge base.
            </span>
          </div>
        </div>
      </section>

      {/* Citation Chunk Details Modal */}
      <Dialog open={!!selectedCitation} onOpenChange={() => setSelectedCitation(null)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-sm font-bold text-foreground">
              <FileText className="w-4 h-4 text-blue-600" />
              <span>Source Citation Details</span>
            </DialogTitle>
            <DialogDescription className="text-xs text-muted-foreground">
              Grounded document chunk retrieved from tenant knowledge base.
            </DialogDescription>
          </DialogHeader>

          {selectedCitation && (
            <div className="space-y-3 pt-2 text-xs">
              <div className="grid grid-cols-2 gap-2 p-2.5 rounded-lg bg-muted/40 border border-border text-xs">
                <div>
                  <span className="text-muted-foreground">Document:</span>
                  <p className="font-semibold text-foreground">{selectedCitation.document_name}</p>
                </div>
                <div>
                  <span className="text-muted-foreground">Page Number:</span>
                  <p className="font-semibold text-foreground">
                    {selectedCitation.page_number ? `Page ${selectedCitation.page_number}` : "N/A"}
                  </p>
                </div>
                <div>
                  <span className="text-muted-foreground">Content Type:</span>
                  <p className="font-semibold text-foreground capitalize">{selectedCitation.content_type}</p>
                </div>
                <div>
                  <span className="text-muted-foreground">Relevance Score:</span>
                  <p className="font-semibold text-foreground">{selectedCitation.score || "N/A"}</p>
                </div>
              </div>

              <div>
                <span className="text-muted-foreground block mb-1 font-medium">Extracted Text Content:</span>
                <div className="p-3 bg-gray-900 text-gray-100 rounded-lg max-h-60 overflow-y-auto font-mono text-xs leading-relaxed whitespace-pre-wrap">
                  {selectedCitation.snippet}
                </div>
              </div>

              <div className="flex justify-end pt-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setSelectedCitation(null)}
                >
                  Close
                </Button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
      {/* Evidence Explorer Slide-Over Drawer (NR-4.1-B) */}
      {evidenceDrawerData && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Evidence Explorer"
          onClick={(e) => {
            if (e.target === e.currentTarget) setEvidenceDrawerData(null);
          }}
          className="fixed inset-0 z-50 flex justify-end bg-black/40 backdrop-blur-xs"
        >
          <div className="w-full max-w-lg bg-background border-l border-border h-full flex flex-col shadow-2xl p-5">
            <div className="flex items-center justify-between pb-3 mb-3 border-b border-border">
              <h3 className="text-base font-semibold text-foreground">Evidence Explorer</h3>
              <button
                type="button"
                onClick={() => setEvidenceDrawerData(null)}
                className="px-2.5 py-1 rounded-md text-xs border border-border hover:bg-muted"
              >
                Close
              </button>
            </div>
            <div className="flex-1 min-h-0 overflow-y-auto">
              <EvidenceInspector data={evidenceDrawerData} />
            </div>
          </div>
        </div>
      )}
      <ConfirmActionDialog
        open={Boolean(convToDelete)}
        onOpenChange={(open) => !open && setConvToDelete(null)}
        title={`Delete conversation "${convToDelete?.title || ""}"?`}
        description="This permanently deletes this conversation and its message history. This action cannot be undone."
        confirmLabel="Delete Conversation"
        loading={isDeletingConv}
        onConfirm={handleConfirmDeleteConversation}
      />

      {/* Report Issue Modal (NR-4.2-B) */}
      {reportMessageId !== null && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label="Report issue on response">
          <form
            onSubmit={handleReportSubmit}
            className="w-full max-w-md rounded-xl bg-card border border-border p-5 space-y-4 shadow-xl"
          >
            <h3 className="text-base font-semibold text-foreground">Report Issue on Response</h3>
            <select
              aria-label="Issue category"
              value={reportCategory}
              onChange={(e) => setReportCategory(e.target.value)}
              className="w-full rounded-lg border border-border px-3 py-2 text-sm bg-background text-foreground"
            >
              <option value="wrong_calculation">Wrong calculation</option>
              <option value="wrong_source">Wrong source</option>
              <option value="missing_answer">Missing answer</option>
              <option value="unsafe_access">Unsafe access</option>
              <option value="unclear_response">Unclear response</option>
            </select>
            <textarea
              aria-label="Describe what went wrong"
              value={reportComment}
              onChange={(e) => setReportComment(e.target.value)}
              placeholder="Describe what went wrong..."
              className="w-full rounded-lg border border-border px-3 py-2 text-sm bg-background text-foreground"
              rows={3}
            />
            <input
              aria-label="Expected answer or correction"
              value={reportCorrection}
              onChange={(e) => setReportCorrection(e.target.value)}
              placeholder="Expected answer / correction (optional)"
              className="w-full rounded-lg border border-border px-3 py-2 text-sm bg-background text-foreground"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setReportMessageId(null)}
                className="px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submittingReport}
                className="px-3 py-1.5 text-sm rounded-lg bg-destructive text-destructive-foreground hover:bg-destructive/90 disabled:opacity-50"
              >
                {submittingReport ? "Submitting..." : "Submit Report"}
              </button>
            </div>
          </form>
        </div>
      )}
    </PageShell>
  );
}
