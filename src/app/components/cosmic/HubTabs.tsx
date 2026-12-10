import { Link, useLocation } from "react-router";
import { cn } from "../ui/utils";
import { findActiveNav, resolveTabHref } from "../shell/navigation";

/** Underline tab bar linking the pages of the current hub (Data sources, Insights, …). */
export function HubTabs({ className }: { className?: string }) {
  const { pathname } = useLocation();
  const { hub, tab: activeTab } = findActiveNav(pathname);
  if (hub.tabs.length < 2) return null;
  return (
    <nav aria-label={`${hub.label} sections`} className={cn("-mb-px overflow-x-auto no-scrollbar", className)}>
      <ul className="flex min-w-max items-stretch gap-6">
        {hub.tabs.map((tab) => {
          const active = tab === activeTab;
          return (
            <li key={tab.label}>
              <Link
                to={resolveTabHref(tab)}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative inline-flex h-11 items-center whitespace-nowrap px-0.5 text-[15px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-sm",
                  active ? "font-semibold text-foreground" : "font-medium text-subtle-foreground hover:text-foreground",
                )}
              >
                {tab.label}
                {active && (
                  <span
                    aria-hidden="true"
                    className="absolute inset-x-0 bottom-0 h-0.5 rounded-full bg-primary shadow-[0_0_10px_var(--primary)]"
                  />
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
