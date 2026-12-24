import { type ReactNode } from "react";
import { NavLink, useInRouterContext } from "react-router";
import { cn } from "../ui/utils";

export interface SubNavTab {
  label: string;
  href: string;
  end?: boolean;
}

export const ANALYTICS_HUB_TABS: SubNavTab[] = [
  { label: "DB Insights", href: "/dashboard/insights", end: true },
  { label: "CSV Analytics", href: "/dashboard/csv-analytics", end: true },
  { label: "AI Insights", href: "/dashboard/ai-insights", end: true },
  { label: "Saved Analyses", href: "/dashboard/analyses", end: true },
];

export const DATA_GOVERNANCE_TABS: SubNavTab[] = [
  { label: "Databases", href: "/dashboard/databases", end: true },
  { label: "Business Glossary", href: "/dashboard/glossary", end: true },
  { label: "Governed Joins", href: "/dashboard/joins", end: true },
  { label: "Monitoring", href: "/dashboard/monitoring", end: true },
  { label: "Policies", href: "/dashboard/governance-policies", end: true },
];

export interface PageShellProps {
  children: ReactNode;
  className?: string;
  fullBleed?: boolean;
}

/**
 * Standardized outer layout container for dashboard pages.
 * Keeps spacing, max-width, and semantic surface cadence uniform across routes.
 */
export function PageShell({ children, className, fullBleed = false }: PageShellProps) {
  if (fullBleed) {
    return (
      <div data-slot="page-shell" className={cn("h-full w-full flex flex-col min-h-0", className)}>
        {children}
      </div>
    );
  }

  return (
    <div
      data-slot="page-shell"
      className={cn("mx-auto w-full max-w-[1440px] space-y-6", className)}
    >
      {children}
    </div>
  );
}

export interface PageSubNavProps {
  items: SubNavTab[];
  label: string;
  className?: string;
}

/**
 * Contextual pill sub-navigation bar linking sibling pages without hiding any URLs.
 */
export function PageSubNav({ items, label, className }: PageSubNavProps) {
  const inRouter = useInRouterContext();

  return (
    <nav
      aria-label={label}
      data-slot="page-subnav"
      className={cn(
        "inline-flex flex-wrap items-center gap-1 rounded-xl border border-border bg-muted/60 p-1",
        className,
      )}
    >
      {items.map((item) =>
        inRouter ? (
          <NavLink
            key={item.href}
            to={item.href}
            end={item.end}
            className={({ isActive }) =>
              cn(
                "inline-flex items-center rounded-lg px-3 py-1.5 text-xs font-medium transition-colors",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                isActive
                  ? "bg-card text-foreground border border-border/80 shadow-xs"
                  : "text-muted-foreground hover:text-foreground hover:bg-card/50 border border-transparent",
              )
            }
          >
            {item.label}
          </NavLink>
        ) : (
          <a
            key={item.href}
            href={item.href}
            className="inline-flex items-center rounded-lg px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground hover:bg-card/50 border border-transparent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {item.label}
          </a>
        ),
      )}
    </nav>
  );
}

export interface PageHeaderProps {
  title: string;
  subtitle?: ReactNode;
  eyebrow?: string;
  icon?: ReactNode;
  badge?: ReactNode;
  actions?: ReactNode;
  subNav?: ReactNode;
  children?: ReactNode;
  className?: string;
  tourTarget?: string;
}

/**
 * Unified dashboard header card. Renders the single route <h1> with consistent
 * typography, subtitle, optional eyebrow/badge, primary action slot, and contextual sub-nav.
 */
export function PageHeader({
  title,
  subtitle,
  eyebrow,
  icon,
  badge,
  actions,
  subNav,
  children,
  className,
  tourTarget,
}: PageHeaderProps) {
  return (
    <header
      data-slot="page-header"
      data-tour-target={tourTarget}
      className={cn(
        "ds-page-header rounded-2xl border border-border bg-card px-5 py-4 sm:px-6 sm:py-5 text-card-foreground shadow-xs",
        className,
      )}
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0 space-y-1">
          {eyebrow && (
            <div className="mono text-xs uppercase tracking-[0.12em] text-muted-foreground">
              {eyebrow}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2.5">
            {icon && (
              <span
                aria-hidden="true"
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-border bg-primary/10 text-primary"
              >
                {icon}
              </span>
            )}
            <h1 className="text-2xl font-semibold tracking-tight text-foreground m-0">
              {title}
            </h1>
            {badge}
          </div>
          {subtitle && (
            <p className="text-sm text-muted-foreground max-w-3xl m-0">{subtitle}</p>
          )}
        </div>
        {actions && (
          <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>
        )}
      </div>

      {subNav && (
        <div className="mt-4 pt-3 border-t border-border flex flex-wrap items-center justify-between gap-3">
          {subNav}
        </div>
      )}

      {children && <div className="mt-4">{children}</div>}
    </header>
  );
}
