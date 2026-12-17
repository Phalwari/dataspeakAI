import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { ArrowLeft, ArrowRight, CheckCircle2, Compass, RotateCcw, X } from "lucide-react";
import { Button } from "../ui/button";
import { cn } from "../ui/utils";
import {
  WALKTHROUGH_STEPS,
  persistWalkthroughState,
} from "./walkthroughSteps";

export interface WalkthroughTourProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  completedAt: string | null;
  onCompletedAtChange: (value: string | null) => void;
}

export function WalkthroughTour({
  open,
  onOpenChange,
  completedAt,
  onCompletedAtChange,
}: WalkthroughTourProps) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [stepIndex, setStepIndex] = useState(0);
  const [saving, setSaving] = useState(false);

  const step = WALKTHROUGH_STEPS[stepIndex] ?? WALKTHROUGH_STEPS[0];
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === WALKTHROUGH_STEPS.length - 1;

  // Highlight matching target element while tour is open
  useEffect(() => {
    if (!open) return;
    const selector = step.tourTarget
      ? `[data-tour-target="${step.tourTarget}"]`
      : `a[href="${step.primaryRoute}"]`;
    const targetEl = document.querySelector(selector) as HTMLElement | null;
    if (!targetEl) return;

    const prevOutline = targetEl.style.outline;
    const prevOffset = targetEl.style.outlineOffset;
    targetEl.style.outline = "2px solid var(--primary)";
    targetEl.style.outlineOffset = "3px";

    return () => {
      targetEl.style.outline = prevOutline;
      targetEl.style.outlineOffset = prevOffset;
    };
  }, [open, step, pathname]);

  // Escape dismisses without breaking focus
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onOpenChange(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onOpenChange]);

  const goToStep = (nextIndex: number) => {
    const clamped = Math.max(0, Math.min(WALKTHROUGH_STEPS.length - 1, nextIndex));
    setStepIndex(clamped);
    const targetStep = WALKTHROUGH_STEPS[clamped];
    if (targetStep && pathname !== targetStep.primaryRoute) {
      navigate(targetStep.primaryRoute);
    }
  };

  const handleFinishOrSkip = async () => {
    setSaving(true);
    try {
      const persisted = await persistWalkthroughState(true);
      onCompletedAtChange(persisted);
      onOpenChange(false);
    } finally {
      setSaving(false);
    }
  };

  const handleReplay = async () => {
    setSaving(true);
    try {
      const cleared = await persistWalkthroughState(false);
      onCompletedAtChange(cleared);
      goToStep(0);
    } finally {
      setSaving(false);
    }
  };

  if (!open) return null;

  return (
    <aside
      role="dialog"
      aria-modal="false"
      aria-label="Guided System Walkthrough"
      data-testid="walkthrough-tour"
      className="fixed bottom-4 right-4 z-50 w-[min(430px,calc(100vw-2rem))] rounded-2xl border border-primary/40 bg-card text-card-foreground shadow-2xl p-5 space-y-4"
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary border border-primary/25">
            <Compass className="w-4 h-4" />
          </span>
          <div className="min-w-0">
            <div className="mono text-xs uppercase tracking-[0.1em] text-primary tabular-nums">
              System Walkthrough · Step {step.stepNumber} of {WALKTHROUGH_STEPS.length}
            </div>
            <h2 className="text-base font-semibold text-foreground truncate m-0">
              {step.title}
            </h2>
          </div>
        </div>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Close walkthrough"
          onClick={() => onOpenChange(false)}
          className="h-8 w-8 shrink-0 text-muted-foreground hover:text-foreground"
        >
          <X className="w-4 h-4" />
        </Button>
      </div>

      {/* Step progress pills */}
      <div className="flex items-center gap-1.5" role="tablist" aria-label="Walkthrough steps">
        {WALKTHROUGH_STEPS.map((s, idx) => (
          <button
            key={s.id}
            type="button"
            role="tab"
            aria-selected={idx === stepIndex}
            aria-label={`Step ${s.stepNumber}: ${s.title}`}
            onClick={() => goToStep(idx)}
            className={cn(
              "h-2 flex-1 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              idx === stepIndex
                ? "bg-primary"
                : idx < stepIndex
                  ? "bg-primary/45"
                  : "bg-muted hover:bg-muted-foreground/30",
            )}
          />
        ))}
      </div>

      {/* Body */}
      <div className="space-y-2.5">
        <p className="text-sm text-muted-foreground leading-relaxed m-0">
          {step.summary}
        </p>
        <div className="rounded-xl border border-border bg-muted/50 px-3 py-2 text-xs text-foreground">
          <span className="font-medium text-primary">Try now:</span> {step.actionHint}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => navigate(step.primaryRoute)}
            className="h-8 text-xs"
          >
            {step.primaryLabel}
          </Button>
          {step.secondaryRoutes?.map((sec) => (
            <Button
              key={sec.href}
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => navigate(sec.href)}
              className="h-8 text-xs text-muted-foreground hover:text-foreground"
            >
              {sec.label}
            </Button>
          ))}
        </div>
      </div>

      {/* Footer controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-hairline">
        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={handleFinishOrSkip}
            disabled={saving}
            className="h-8 text-xs text-muted-foreground hover:text-foreground"
          >
            Skip
          </Button>
          {completedAt && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={handleReplay}
              disabled={saving}
              className="h-8 text-xs gap-1 text-muted-foreground hover:text-foreground"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Replay
            </Button>
          )}
        </div>

        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => goToStep(stepIndex - 1)}
            disabled={isFirst || saving}
            className="h-8 gap-1 text-xs"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back
          </Button>
          {isLast ? (
            <Button
              type="button"
              size="sm"
              onClick={handleFinishOrSkip}
              disabled={saving}
              className="h-8 gap-1.5 text-xs"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              Finish Tour
            </Button>
          ) : (
            <Button
              type="button"
              size="sm"
              onClick={() => goToStep(stepIndex + 1)}
              disabled={saving}
              className="h-8 gap-1 text-xs"
            >
              Next
              <ArrowRight className="w-3.5 h-3.5" />
            </Button>
          )}
        </div>
      </div>
    </aside>
  );
}
