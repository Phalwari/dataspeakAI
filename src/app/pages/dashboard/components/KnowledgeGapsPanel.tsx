// Phase FE-2 — Knowledge Gaps triage tab for the Feedback Workspace.
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { BookPlus, EyeOff, Globe, Lock, RefreshCw, Inbox } from "lucide-react";
import { Badge } from "../../../components/ui/badge";
import { Button } from "../../../components/ui/button";
import { Label } from "../../../components/ui/label";
import { Textarea } from "../../../components/ui/textarea";
import {
  buildResolveRequest,
  channelLabel,
  dismissKnowledgeGap,
  fetchKnowledgeGaps,
  formatLastSeen,
  resolveKnowledgeGap,
  visibilityLabel,
  type KnowledgeGap,
  type KnowledgeGapVisibility,
} from "../knowledgeGaps";

interface KnowledgeGapsPanelProps {
  canManage: boolean;
}

export function KnowledgeGapsPanel({ canManage }: KnowledgeGapsPanelProps) {
  const [gaps, setGaps] = useState<KnowledgeGap[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [answer, setAnswer] = useState("");
  const [question, setQuestion] = useState("");
  const [visibility, setVisibility] = useState<KnowledgeGapVisibility>("internal");
  const [busy, setBusy] = useState(false);

  const selected = useMemo(() => gaps.find((g) => g.id === selectedId) || null, [gaps, selectedId]);
  const request = buildResolveRequest(answer, visibility, question);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const page = await fetchKnowledgeGaps("open");
      setGaps(page.items);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load knowledge gaps");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const select = (gap: KnowledgeGap) => {
    setSelectedId(gap.id);
    setAnswer("");
    setQuestion(gap.scrubbed_question);
    setVisibility(gap.visibility);
  };

  const onResolve = async () => {
    if (!selected || !request) return;
    setBusy(true);
    try {
      const result = await resolveKnowledgeGap(selected.id, request);
      if (result.index_status === "Completed") {
        toast.success("Answer added to the knowledge base");
      } else {
        toast.warning("Answer saved, but indexing did not finish. Retry it from the Knowledge Base page.");
      }
      setSelectedId(null);
      setAnswer("");
      await load();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to add the answer to the knowledge base");
    } finally {
      setBusy(false);
    }
  };

  const onDismiss = async (gap: KnowledgeGap) => {
    setBusy(true);
    try {
      await dismissKnowledgeGap(gap.id);
      toast.success("Knowledge gap dismissed");
      setGaps((prev) => prev.filter((g) => g.id !== gap.id));
      if (selectedId === gap.id) setSelectedId(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to dismiss the knowledge gap");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
      <section className="lg:col-span-3 rounded-xl border border-border bg-card text-card-foreground">
        <header className="flex items-center justify-between px-4 py-3 border-b border-border">
          <div>
            <h2 className="text-sm font-semibold">Unanswered questions</h2>
            <p className="text-xs text-muted-foreground">
              Questions the assistant could not answer from your sources. Personal details are removed before saving.
            </p>
          </div>
          <Button variant="ghost" size="sm" onClick={load} disabled={loading} aria-label="Refresh knowledge gaps">
            <RefreshCw className="w-4 h-4" />
          </Button>
        </header>
        {loading ? (
          <p className="p-6 text-sm text-muted-foreground">Loading knowledge gaps…</p>
        ) : gaps.length === 0 ? (
          <div className="p-8 flex flex-col items-center gap-2 text-muted-foreground">
            <Inbox className="w-6 h-6" />
            <p className="text-sm">No open knowledge gaps. Your assistant is answering everything it is asked.</p>
          </div>
        ) : (
          <ul className="divide-y divide-border" aria-label="Knowledge gaps">
            {gaps.map((gap) => (
              <li key={gap.id}>
                <button
                  type="button"
                  onClick={() => select(gap)}
                  aria-pressed={gap.id === selectedId}
                  className={`w-full text-left px-4 py-3 transition hover:bg-accent ${
                    gap.id === selectedId ? "bg-accent" : ""
                  }`}
                >
                  <p className="text-sm font-medium break-words">{gap.scrubbed_question}</p>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <Badge variant="secondary">{channelLabel(gap.source_channel)}</Badge>
                    <span>
                      asked {gap.occurrence_count} {gap.occurrence_count === 1 ? "time" : "times"}
                    </span>
                    <span>· last seen {formatLastSeen(gap.last_seen_at)}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="lg:col-span-2 rounded-xl border border-border bg-card text-card-foreground p-4 space-y-4">
        {!selected ? (
          <p className="text-sm text-muted-foreground">Select a question to review it.</p>
        ) : !canManage ? (
          <div className="space-y-2">
            <p className="text-sm font-medium break-words">{selected.scrubbed_question}</p>
            <p className="text-xs text-muted-foreground">
              Only administrators and developers can answer or dismiss knowledge gaps.
            </p>
          </div>
        ) : (
          <>
            <div className="space-y-1.5">
              <Label htmlFor="kg-question">Question (FAQ heading)</Label>
              <Textarea id="kg-question" rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="kg-answer">Answer (Markdown)</Label>
              <Textarea
                id="kg-answer"
                rows={8}
                value={answer}
                placeholder="Write the answer your assistant should give next time."
                onChange={(e) => setAnswer(e.target.value)}
              />
            </div>
            <fieldset className="space-y-1.5">
              <legend className="text-sm font-medium">Who can use this answer</legend>
              <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Answer visibility">
                {(["public", "internal"] as const).map((v) => (
                  <Button
                    key={v}
                    type="button"
                    role="radio"
                    aria-checked={visibility === v}
                    variant={visibility === v ? "default" : "outline"}
                    size="sm"
                    onClick={() => setVisibility(v)}
                  >
                    {v === "public" ? <Globe className="w-4 h-4" /> : <Lock className="w-4 h-4" />}
                    {visibilityLabel(v)}
                  </Button>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">
                {visibility === "public"
                  ? "Your website chatbot and staff can use this answer."
                  : "Only signed-in staff can use this answer; the website chatbot never sees it."}
              </p>
            </fieldset>
            <div className="flex flex-wrap gap-2 pt-2">
              <Button type="button" onClick={onResolve} disabled={!request || busy}>
                <BookPlus className="w-4 h-4" />
                Add to Knowledge Base
              </Button>
              <Button type="button" variant="outline" onClick={() => onDismiss(selected)} disabled={busy}>
                <EyeOff className="w-4 h-4" />
                Dismiss
              </Button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
