import type { ReactNode } from "react";
import { cn } from "../ui/utils";

/** Card with an optional heading row (title + right-aligned action), per the mockups. */
export function SectionCard({
  title,
  eyebrow,
  action,
  children,
  className,
  bodyClassName,
  as: Tag = "section",
}: {
  title?: ReactNode;
  eyebrow?: ReactNode;
  action?: ReactNode;
  children?: ReactNode;
  className?: string;
  bodyClassName?: string;
  as?: "section" | "div" | "article";
}) {
  return (
    <Tag
      data-slot="card"
      className={cn(
        "min-w-0 rounded-xl border border-border bg-card text-card-foreground p-5 shadow-[var(--shadow-card)]",
        className,
      )}
    >
      {(title || action || eyebrow) && (
        <div className="mb-3.5 flex items-center justify-between gap-3">
          <div className="min-w-0">
            {eyebrow && <div className="eyebrow mb-1">{eyebrow}</div>}
            {title && <h2 className="truncate text-base font-semibold tracking-tight">{title}</h2>}
          </div>
          {action && <div className="shrink-0 text-sm">{action}</div>}
        </div>
      )}
      <div className={bodyClassName}>{children}</div>
    </Tag>
  );
}
