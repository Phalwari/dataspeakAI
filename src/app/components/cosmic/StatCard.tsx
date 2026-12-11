import type { ReactNode } from "react";
import { cn } from "../ui/utils";
import { Sparkline } from "./Sparkline";
import type { SourceLogo } from "../../utils/sourceLogos";

const MAX_LOGOS = 3;

export type DeltaTone = "up" | "down" | "neutral" | "warning" | "violet";

const DELTA_CLASS: Record<DeltaTone, string> = {
  up: "text-success",
  down: "text-destructive",
  neutral: "text-muted-foreground",
  warning: "text-warning",
  violet: "text-violet dark:text-violet-soft",
};

/**
 * KPI tile: icon tile and label on one row, then a large tabular value and a short note.
 * Only pass `note` / `trend` when the API actually provides them.
 */
export function StatCard({
  label,
  value,
  note,
  noteTone = "neutral",
  trend,
  icon,
  logos,
  title,
  className,
}: {
  label: ReactNode;
  value: ReactNode;
  note?: ReactNode;
  noteTone?: DeltaTone;
  trend?: number[];
  icon?: ReactNode;
  /** Real logos of what is counted (database engines, file types); shown instead of the icon. */
  logos?: SourceLogo[];
  /** Full value as a tooltip, for values that may be cut short. */
  title?: string;
  className?: string;
}) {
  return (
    <div data-slot="card" className={cn("kpi-card", className)}>
      <div className="flex min-w-0 items-center gap-3">
        {logos && logos.length > 0 ? (
          <span className="kpi-card-logos">
            {logos.slice(0, MAX_LOGOS).map((logo) => (
              <span
                key={logo.src}
                className={cn("kpi-card-logo", !logo.alt && "kpi-card-logo-art")}
                title={logo.alt || undefined}
              >
                <img src={logo.src} alt={logo.alt} aria-hidden={logo.alt ? undefined : true} width={20} height={20} />
              </span>
            ))}
            {logos.length > MAX_LOGOS && (
              <span className="kpi-card-logo kpi-card-logo-more">+{logos.length - MAX_LOGOS}</span>
            )}
          </span>
        ) : (
          icon && (
            <span className="kpi-card-icon" aria-hidden="true">
              {icon}
            </span>
          )
        )}
        <span className="line-clamp-2 min-w-0 text-sm font-medium leading-tight text-muted-foreground">{label}</span>
      </div>
      <span
        className="mt-2.5 truncate text-2xl font-bold leading-tight tracking-[-0.02em] text-foreground tabular-nums"
        title={title}
      >
        {value}
      </span>
      {note && <span className={cn("mt-0.5 truncate text-xs", DELTA_CLASS[noteTone])}>{note}</span>}
      {trend && trend.length > 1 && <Sparkline values={trend} />}
    </div>
  );
}
