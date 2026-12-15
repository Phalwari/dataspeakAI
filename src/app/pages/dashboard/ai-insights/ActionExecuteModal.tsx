import React, { useState, useEffect } from "react";
import { Loader2, Bell, BookmarkCheck, BookOpenCheck, ShieldAlert } from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "../../../components/ui/dialog";
import { Button } from "../../../components/ui/button";
import { canManageSources, type PermissionUser } from "../../../utils/permissions";

export type ActionKind = "create_alert" | "save_analysis" | "resolve_knowledge_gap";

export interface ActionPayload {
  action_kind?: ActionKind | string;
  title?: string;
  connection_id?: number | null;
  glossary_sql?: string | null;
  comparison_op?: string;
  threshold_value?: number | null;
  cadence?: string;
  analysis_type?: string;
  definition_json?: Record<string, any>;
  gap_id?: number;
  question?: string;
  draft_answer?: string;
  visibility?: "public" | "internal" | string;
}

export interface ExecutableRecommendation {
  id: number;
  insight_id: number;
  action_step: string;
  priority: string;
  action_type?: string;
  action_url?: string | null;
  status: string;
  action_payload_json?: ActionPayload | null;
  executed_resource_type?: string | null;
  executed_resource_id?: number | null;
  executed_resource_url?: string | null;
  executed_at?: string | null;
}

export interface RecommendationExecuteOverrides {
  action_kind?: string;
  title?: string;
  threshold_value?: number;
  comparison_op?: string;
  cadence?: string;
  answer_markdown?: string;
  visibility?: string;
  question_override?: string;
}

interface ActionExecuteModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  recommendation: ExecutableRecommendation | null;
  currentUser: PermissionUser | null;
  executing: boolean;
  onConfirm: (overrides: RecommendationExecuteOverrides) => Promise<void>;
}

const ACTION_META: Record<
  ActionKind,
  { label: string; description: string; icon: React.ReactNode }
> = {
  create_alert: {
    label: "Create KPI Alert",
    description:
      "Creates an approved glossary metric and an active threshold alert rule evaluated against your database.",
    icon: <Bell className="w-4 h-4 text-amber-600 dark:text-amber-400" />,
  },
  save_analysis: {
    label: "Save Analysis",
    description:
      "Saves a reusable analysis template and captures an initial snapshot run.",
    icon: <BookmarkCheck className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />,
  },
  resolve_knowledge_gap: {
    label: "Publish FAQ Answer",
    description:
      "Resolves the flagged knowledge gap and publishes the approved answer into your Knowledge Base.",
    icon: <BookOpenCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />,
  },
};

export function ActionExecuteModal({
  open,
  onOpenChange,
  recommendation,
  currentUser,
  executing,
  onConfirm,
}: ActionExecuteModalProps) {
  const payload = recommendation?.action_payload_json ?? {};
  const actionKind = (payload.action_kind || "create_alert") as ActionKind;
  const meta = ACTION_META[actionKind] ?? ACTION_META.create_alert;

  const [title, setTitle] = useState("");
  const [comparisonOp, setComparisonOp] = useState("gt");
  const [thresholdValue, setThresholdValue] = useState("");
  const [cadence, setCadence] = useState("daily");
  const [questionOverride, setQuestionOverride] = useState("");
  const [answerMarkdown, setAnswerMarkdown] = useState("");
  const [visibility, setVisibility] = useState("internal");

  useEffect(() => {
    if (!recommendation) return;
    const p = recommendation.action_payload_json ?? {};
    setTitle(p.title || recommendation.action_step || "");
    setComparisonOp(p.comparison_op || "gt");
    setThresholdValue(
      typeof p.threshold_value === "number" ? String(p.threshold_value) : ""
    );
    setCadence(p.cadence || "daily");
    setQuestionOverride(p.question || "");
    setAnswerMarkdown(p.draft_answer || "");
    setVisibility(p.visibility === "public" ? "public" : "internal");
  }, [recommendation]);

  const userCanManageSources = canManageSources(currentUser);
  const blockedByPermissions =
    actionKind === "resolve_knowledge_gap" && !userCanManageSources;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!recommendation || blockedByPermissions) return;

    const overrides: RecommendationExecuteOverrides = {
      action_kind: actionKind,
    };

    if (actionKind === "create_alert") {
      overrides.title = title.trim() || undefined;
      overrides.comparison_op = comparisonOp;
      overrides.cadence = cadence;
      const parsedThreshold = Number(thresholdValue);
      if (thresholdValue.trim() !== "" && !Number.isNaN(parsedThreshold)) {
        overrides.threshold_value = parsedThreshold;
      }
    } else if (actionKind === "save_analysis") {
      overrides.title = title.trim() || undefined;
    } else if (actionKind === "resolve_knowledge_gap") {
      overrides.question_override = questionOverride.trim() || undefined;
      overrides.answer_markdown = answerMarkdown.trim();
      overrides.visibility = visibility;
    }

    await onConfirm(overrides);
  };

  const canSubmit =
    !executing &&
    !blockedByPermissions &&
    (actionKind !== "resolve_knowledge_gap" || answerMarkdown.trim().length > 0);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {meta.icon}
            <span>{meta.label}</span>
          </DialogTitle>
          <DialogDescription>{meta.description}</DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          {blockedByPermissions && (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200"
            >
              <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
              <span>
                Only admins or source managers can resolve knowledge gaps and
                publish FAQ answers.
              </span>
            </div>
          )}

          {(actionKind === "create_alert" || actionKind === "save_analysis") && (
            <div className="space-y-1.5">
              <label
                htmlFor="exec-action-title"
                className="text-xs font-medium text-foreground"
              >
                Title
              </label>
              <input
                id="exec-action-title"
                aria-label="Action title"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                required
              />
            </div>
          )}

          {actionKind === "create_alert" && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="space-y-1.5">
                <label
                  htmlFor="exec-alert-op"
                  className="text-xs font-medium text-foreground"
                >
                  Condition
                </label>
                <select
                  id="exec-alert-op"
                  aria-label="Alert comparison operator"
                  value={comparisonOp}
                  onChange={(e) => setComparisonOp(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-2.5 py-2 text-sm text-foreground"
                >
                  <option value="gt">Greater than (&gt;)</option>
                  <option value="gte">At least (&gt;=)</option>
                  <option value="lt">Less than (&lt;)</option>
                  <option value="lte">At most (&lt;=)</option>
                  <option value="eq">Equals (=)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="exec-alert-threshold"
                  className="text-xs font-medium text-foreground"
                >
                  Threshold
                </label>
                <input
                  id="exec-alert-threshold"
                  aria-label="Alert threshold value"
                  type="number"
                  step="any"
                  value={thresholdValue}
                  onChange={(e) => setThresholdValue(e.target.value)}
                  placeholder="e.g. 10000"
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="exec-alert-cadence"
                  className="text-xs font-medium text-foreground"
                >
                  Cadence
                </label>
                <select
                  id="exec-alert-cadence"
                  aria-label="Alert evaluation cadence"
                  value={cadence}
                  onChange={(e) => setCadence(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-2.5 py-2 text-sm text-foreground"
                >
                  <option value="hourly">Hourly</option>
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="monthly">Monthly</option>
                </select>
              </div>
            </div>
          )}

          {actionKind === "save_analysis" &&
            payload.definition_json?.sql && (
              <div className="space-y-1.5">
                <div className="text-xs font-medium text-muted-foreground">
                  SQL Template Preview
                </div>
                <pre className="max-h-32 overflow-auto rounded-md border border-border bg-muted/40 p-2.5 text-[11px] font-mono text-foreground">
                  {String(payload.definition_json.sql)}
                </pre>
              </div>
            )}

          {actionKind === "resolve_knowledge_gap" && (
            <>
              <div className="space-y-1.5">
                <label
                  htmlFor="exec-gap-question"
                  className="text-xs font-medium text-foreground"
                >
                  FAQ Question
                </label>
                <input
                  id="exec-gap-question"
                  aria-label="FAQ question"
                  type="text"
                  value={questionOverride}
                  onChange={(e) => setQuestionOverride(e.target.value)}
                  disabled={blockedByPermissions}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground disabled:opacity-60"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="exec-gap-answer"
                  className="text-xs font-medium text-foreground"
                >
                  Answer (Markdown)
                </label>
                <textarea
                  id="exec-gap-answer"
                  aria-label="FAQ answer markdown"
                  rows={4}
                  value={answerMarkdown}
                  onChange={(e) => setAnswerMarkdown(e.target.value)}
                  disabled={blockedByPermissions}
                  required
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground disabled:opacity-60"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="exec-gap-visibility"
                  className="text-xs font-medium text-foreground"
                >
                  Visibility
                </label>
                <select
                  id="exec-gap-visibility"
                  aria-label="FAQ visibility"
                  value={visibility}
                  onChange={(e) => setVisibility(e.target.value)}
                  disabled={blockedByPermissions}
                  className="w-full rounded-md border border-input bg-background px-2.5 py-2 text-sm text-foreground disabled:opacity-60"
                >
                  <option value="internal">Internal (Workspace only)</option>
                  <option value="public">Public (Widget &amp; Docs)</option>
                </select>
              </div>
            </>
          )}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={executing}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={!canSubmit}
              title={
                blockedByPermissions
                  ? "Only admins or source managers can resolve knowledge gaps."
                  : undefined
              }
            >
              {executing ? (
                <>
                  <Loader2 className="w-4 h-4 mr-1.5 animate-spin" />
                  Executing...
                </>
              ) : (
                "Confirm & Execute"
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
