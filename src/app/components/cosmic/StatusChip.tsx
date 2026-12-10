import type { ReactNode } from "react";
import { cn } from "../ui/utils";

export type StatusTone = "success" | "warning" | "danger" | "info" | "violet" | "neutral";

const TONES: Record<StatusTone, { chip: string; dot: string }> = {
  success: { chip: "bg-success/10 text-success", dot: "bg-success" },
  warning: { chip: "bg-warning/10 text-warning", dot: "bg-warning" },
  danger: { chip: "bg-destructive/10 text-destructive", dot: "bg-destructive" },
  info: { chip: "bg-primary/10 text-primary", dot: "bg-primary" },
  violet: { chip: "bg-violet/12 text-violet dark:text-violet-soft", dot: "bg-violet dark:bg-violet-soft" },
  neutral: { chip: "bg-muted text-muted-foreground", dot: "bg-muted-foreground" },
};

/** Mono status pill with a dot: "● Healthy", "● Indexing". `live` pulses the dot. */
export function StatusChip({
  tone = "neutral",
  live = false,
  children,
  className,
}: {
  tone?: StatusTone;
  live?: boolean;
  children: ReactNode;
  className?: string;
}) {
  const t = TONES[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-1 font-mono text-[11px] leading-none",
        t.chip,
        className,
      )}
    >
      <span aria-hidden="true" className={cn("size-1.5 rounded-full", t.dot, live && "live-dot")} />
      {children}
    </span>
  );
}
