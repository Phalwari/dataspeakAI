import type { ReactNode } from "react";
import { cn } from "../ui/utils";
import { Sparkline } from "./Sparkline";

export type DeltaTone = "up" | "down" | "neutral" | "warning" | "violet";

const DELTA_CLASS: Record<DeltaTone, string> = {
  up: "text-success",
  down: "text-destructive",
  neutral: "text-muted-foreground",
  warning: "text-warning",
  violet: "text-violet dark:text-violet-soft",
};

/**
 * KPI tile: mono caption, large tabular value, optional note and sparkline.
 * Only pass `note` / `trend` when the API actually provides them.
 */
export function StatCard({
  label,
  value,
  note,
  noteTone = "neutral",
  trend,
  icon,
  className,
}: {
  label: ReactNode;
  value: ReactNode;
  note?: ReactNode;
  noteTone?: DeltaTone;
  trend?: number[];
  icon?: ReactNode;
  className?: string;
}) {
  return (
    <div
      data-slot="card"
      className={cn(
        "lift flex min-w-0 flex-col gap-1.5 rounded-xl border border-border bg-card p-[18px] shadow-[var(--shadow-card)]",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="eyebrow truncate">{label}</span>
        {icon && <span className="text-muted-foreground [&_svg]:size-4">{icon}</span>}
      </div>
      <span className="text-[30px] font-bold leading-tight tracking-[-0.02em] tabular-nums">{value}</span>
      {note && <span className={cn("font-mono text-xs", DELTA_CLASS[noteTone])}>{note}</span>}
      {trend && trend.length > 1 && <Sparkline values={trend} />}
    </div>
  );
}
