import type { ReactNode } from "react";
import { useLocation } from "react-router";
import { cn } from "../ui/utils";
import { findActiveNav } from "../shell/navigation";
import { HubTabs } from "./HubTabs";

/**
 * The page's single <h1>, its description and actions. Inside a hub with
 * several pages it also renders the hub tab bar underneath, as in the mockups.
 * `title` defaults to the hub name ("Data sources"), `description` to the hub's.
 */
export function PageHeader({
  title,
  description,
  actions,
  badge,
  eyebrow,
  tabs = true,
  className,
}: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  badge?: ReactNode;
  eyebrow?: ReactNode;
  tabs?: boolean;
  className?: string;
}) {
  const { pathname } = useLocation();
  const { hub } = findActiveNav(pathname);
  const showTabs = tabs && hub.tabs.length > 1;
  return (
    <header className={cn("mb-6", showTabs && "border-b border-hairline", className)}>
      <div className="flex flex-wrap items-end gap-4 pb-5">
        <div className="flex min-w-[260px] flex-1 flex-col gap-1.5">
          {eyebrow && <span className="eyebrow text-primary">{eyebrow}</span>}
          <h1 className="flex flex-wrap items-center gap-3 text-[28px] font-bold leading-tight tracking-[-0.02em] sm:text-[30px]">
            {title ?? hub.label}
            {badge}
          </h1>
          {(description ?? hub.description) && (
            <p className="text-[15px] leading-relaxed text-subtle-foreground">{description ?? hub.description}</p>
          )}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
      </div>
      {showTabs && <HubTabs />}
    </header>
  );
}
