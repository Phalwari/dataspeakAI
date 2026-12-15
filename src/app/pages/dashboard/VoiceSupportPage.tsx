import { useCallback, useEffect, useMemo, useState } from "react";
import { PhoneCall, RefreshCw, ShieldCheck, MessageSquare, CheckCircle2, Sparkles, AlertTriangle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "../../components/ui/button";
import { PlanLimitBanner } from "../../components/PlanLimitBanner";
import { EvidenceInspector, EvidenceInspectorData } from "../../components/EvidenceInspector";
import {
  SupportEscalation,
  VoiceCallSession,
  VoiceCallTurn,
  fetchEscalations,
  fetchVoiceSessionDetail,
  fetchVoiceSessions,
  promoteTurnToEval,
  replyToEscalation,
  resolveEscalation,
  sendTurnToKnowledgeGaps,
} from "./voiceSupport";

export function VoiceSupportPage() {
  const [activeTab, setActiveTab] = useState<"sessions" | "escalations">("sessions");
  const [sessions, setSessions] = useState<VoiceCallSession[]>([]);
  const [selectedSessionId, setSelectedSessionId] = useState<number | null>(null);
  const [sessionDetail, setSessionDetail] = useState<VoiceCallSession | null>(null);

  const [escalations, setEscalations] = useState<SupportEscalation[]>([]);
  const [selectedEscId, setSelectedEscId] = useState<number | null>(null);
  const [replyText, setReplyText] = useState("");
  const [loading, setLoading] = useState(true);
  const [inspectorData, setInspectorData] = useState<EvidenceInspectorData | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [sessList, escList] = await Promise.all([fetchVoiceSessions(), fetchEscalations()]);
      setSessions(sessList);
      setEscalations(escList);
      if (sessList.length > 0 && selectedSessionId === null) {
        setSelectedSessionId(sessList[0].id);
      }
      if (escList.length > 0 && selectedEscId === null) {
        setSelectedEscId(escList[0].id);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load voice support data");
    } finally {
      setLoading(false);
    }
  }, [selectedSessionId, selectedEscId]);

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    if (selectedSessionId === null) {
      setSessionDetail(null);
      return;
    }
    fetchVoiceSessionDetail(selectedSessionId)
      .then(setSessionDetail)
      .catch((err) => toast.error(err instanceof Error ? err.message : "Failed to load call turns"));
  }, [selectedSessionId]);

  const selectedEscalation = useMemo(
    () => escalations.find((e) => e.id === selectedEscId) || null,
    [escalations, selectedEscId]
  );

  const handleSendReply = async () => {
    if (!selectedEscalation || !replyText.trim()) return;
    try {
      const msg = await replyToEscalation(selectedEscalation.id, replyText.trim());
      setEscalations((prev) =>
        prev.map((e) =>
          e.id === selectedEscalation.id
            ? { ...e, status: e.status === "open" ? "in_progress" : e.status, messages: [...(e.messages || []), msg] }
            : e
        )
      );
      setReplyText("");
      toast.success("Reply sent to visitor");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to send reply");
    }
  };

  const handleResolve = async (escId: number) => {
    try {
      const updated = await resolveEscalation(escId);
      setEscalations((prev) => prev.map((e) => (e.id === escId ? { ...e, status: updated.status } : e)));
      toast.success("Escalation marked resolved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to resolve escalation");
    }
  };

  const handlePromoteEval = async (turnId: number) => {
    try {
      await promoteTurnToEval(turnId);
      toast.success("Promoted turn to Voice Support Evals");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to promote turn");
    }
  };

  const handleSendToGaps = async (turnId: number) => {
    try {
      await sendTurnToKnowledgeGaps(turnId);
      toast.success("Sent turn to Knowledge Gaps queue");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to send to knowledge gaps");
    }
  };

  const openEvidence = (turn: VoiceCallTurn) => {
    setInspectorData({
      query: turn.transcript_masked,
      answer: turn.transcript_masked,
      query_type: "rag",
      grounding_status: turn.grounding_status || "supported",
      sources: (turn.citations_json || []).map((c) => ({
        document_name: c.filename || `Doc #${c.document_id ?? "?"}`,
        score: c.score,
      })),
    });
  };

  return (
    <div className="p-6 space-y-6 bg-background text-foreground">
      <PlanLimitBanner resource="voice" />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <PhoneCall className="w-6 h-6 text-primary" />
            Voice Support &amp; Escalations
          </h1>
          <p className="text-sm text-muted-foreground">
            Inspect PII-masked AI voice transcripts, verify citations, and reply to escalated visitors live.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant={activeTab === "sessions" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("sessions")}
          >
            Call Sessions ({sessions.length})
          </Button>
          <Button
            variant={activeTab === "escalations" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("escalations")}
          >
            Escalations ({escalations.filter((e) => e.status !== "resolved").length})
          </Button>
          <Button variant="ghost" size="sm" onClick={loadAll} disabled={loading} aria-label="Refresh voice support">
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </Button>
        </div>
      </div>

      {activeTab === "sessions" ? (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
          <section className="lg:col-span-2 rounded-xl border border-border bg-card text-card-foreground overflow-hidden">
            <header className="px-4 py-3 border-b border-border text-sm font-semibold">Recent Calls</header>
            <div className="divide-y divide-border max-h-[540px] overflow-y-auto">
              {sessions.length === 0 ? (
                <p className="p-4 text-xs text-muted-foreground">No voice call sessions recorded yet.</p>
              ) : (
                sessions.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => setSelectedSessionId(s.id)}
                    className={`w-full text-left px-4 py-3 hover:bg-muted/50 transition ${
                      selectedSessionId === s.id ? "bg-muted/70" : ""
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs font-medium">
                      <span className="uppercase tracking-wide text-primary">{s.channel}</span>
                      <span className="text-muted-foreground">{s.duration_seconds}s · {s.status}</span>
                    </div>
                    <p className="text-sm font-medium mt-1 truncate">{s.summary_text || `Session #${s.id}`}</p>
                    <p className="text-xs text-muted-foreground mt-0.5">{s.provider_engine}</p>
                  </button>
                ))
              )}
            </div>
          </section>

          <section className="lg:col-span-3 rounded-xl border border-border bg-card text-card-foreground p-4 space-y-3">
            <h2 className="text-sm font-semibold">Call Transcript &amp; Grounding</h2>
            {!sessionDetail ? (
              <p className="text-xs text-muted-foreground">Select a call session to inspect turns.</p>
            ) : (
              <div className="space-y-3 max-h-[500px] overflow-y-auto">
                {(sessionDetail.turns || []).map((t) => (
                  <div key={t.id} className="rounded-lg border border-border bg-background p-3 space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold uppercase">{t.role}</span>
                      {t.grounding_status && (
                        <span className="px-2 py-0.5 rounded bg-muted text-muted-foreground">{t.grounding_status}</span>
                      )}
                    </div>
                    <p className="text-sm">{t.transcript_masked}</p>
                    {t.role === "assistant" && (
                      <div className="flex flex-wrap gap-2 pt-1">
                        {t.citations_json && t.citations_json.length > 0 && (
                          <Button variant="outline" size="sm" onClick={() => openEvidence(t)}>
                            <ShieldCheck className="w-3.5 h-3.5 mr-1" />
                            Inspect Citations ({t.citations_json.length})
                          </Button>
                        )}
                        <Button variant="outline" size="sm" onClick={() => handlePromoteEval(t.id)}>
                          <Sparkles className="w-3.5 h-3.5 mr-1" />
                          Promote to Eval
                        </Button>
                        <Button variant="outline" size="sm" onClick={() => handleSendToGaps(t.id)}>
                          <AlertTriangle className="w-3.5 h-3.5 mr-1" />
                          Send to Knowledge Gaps
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
          <section className="lg:col-span-2 rounded-xl border border-border bg-card text-card-foreground overflow-hidden">
            <header className="px-4 py-3 border-b border-border text-sm font-semibold">Escalation Queue</header>
            <div className="divide-y divide-border max-h-[540px] overflow-y-auto">
              {escalations.length === 0 ? (
                <p className="p-4 text-xs text-muted-foreground">No escalations in queue.</p>
              ) : (
                escalations.map((e) => (
                  <button
                    key={e.id}
                    type="button"
                    onClick={() => setSelectedEscId(e.id)}
                    className={`w-full text-left px-4 py-3 hover:bg-muted/50 transition ${
                      selectedEscId === e.id ? "bg-muted/70" : ""
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs font-medium">
                      <span className="uppercase">{e.channel}</span>
                      <span className="text-muted-foreground">{e.status}</span>
                    </div>
                    <p className="text-sm font-medium mt-1 line-clamp-2">{e.summary_text}</p>
                  </button>
                ))
              )}
            </div>
          </section>

          <section className="lg:col-span-3 rounded-xl border border-border bg-card text-card-foreground p-4 flex flex-col gap-3">
            {!selectedEscalation ? (
              <p className="text-xs text-muted-foreground">Select an escalation to reply.</p>
            ) : (
              <>
                <div className="flex items-center justify-between border-b border-border pb-2">
                  <div className="flex items-center gap-2 text-sm font-semibold">
                    <MessageSquare className="w-4 h-4 text-primary" />
                    Escalation #{selectedEscalation.id}
                  </div>
                  {selectedEscalation.status !== "resolved" && (
                    <Button variant="outline" size="sm" onClick={() => handleResolve(selectedEscalation.id)}>
                      <CheckCircle2 className="w-4 h-4 mr-1" />
                      Resolve
                    </Button>
                  )}
                </div>
                <div className="flex-1 space-y-2 max-h-[360px] overflow-y-auto">
                  {(selectedEscalation.messages || []).map((m) => (
                    <div key={m.id} className="rounded-lg border border-border bg-background p-2.5 text-sm">
                      <div className="text-xs font-semibold uppercase text-muted-foreground mb-0.5">{m.sender_role}</div>
                      <div>{m.content_masked}</div>
                    </div>
                  ))}
                </div>
                <div className="flex gap-2 pt-2 border-t border-border">
                  <input
                    type="text"
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    placeholder="Reply to visitor..."
                    className="flex-1 rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground"
                  />
                  <Button onClick={handleSendReply}>Send Reply</Button>
                </div>
              </>
            )}
          </section>
        </div>
      )}

      {inspectorData && (
        <div className="fixed inset-y-0 right-0 z-50 w-full max-w-lg bg-card border-l border-border shadow-xl overflow-y-auto p-4">
          <div className="flex justify-end mb-2">
            <Button variant="ghost" size="sm" onClick={() => setInspectorData(null)}>
              Close
            </Button>
          </div>
          <EvidenceInspector data={inspectorData} />
        </div>
      )}
    </div>
  );
}
