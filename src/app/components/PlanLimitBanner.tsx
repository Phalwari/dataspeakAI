import { useEffect, useState } from "react";
import { Link } from "react-router";
import { AlertTriangle, ArrowUpRight } from "lucide-react";
import { API_BASE_URL } from "../config/api";

export interface PlanLimitBannerProps {
  resource: "databases" | "documents" | "voice";
  currentCount?: number;
  className?: string;
}

interface BillingOverviewLite {
  entitlements?: {
    display_name?: string;
    max_databases?: number;
    monthly_tokens?: number;
    monthly_billable_units?: number;
  };
  measured_tokens?: number;
  billable_units_used?: number;
  billable_units_limit?: number;
}

export function PlanLimitBanner({
  resource,
  currentCount,
  className = "",
}: PlanLimitBannerProps) {
  const [overview, setOverview] = useState<BillingOverviewLite | null>(null);

  useEffect(() => {
    let active = true;
    const token =
      typeof window !== "undefined"
        ? localStorage.getItem("token") || localStorage.getItem("access_token")
        : null;
    if (!token) return;

    fetch(`${API_BASE_URL}/api/billing/overview`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data && typeof data === "object" && data.entitlements) {
          setOverview(data as BillingOverviewLite);
        }
      })
      .catch(() => {
        // Silent fail: quota banner must never block host page rendering
      });

    return () => {
      active = false;
    };
  }, []);

  if (!overview?.entitlements) return null;

  const planName = overview.entitlements.display_name || "Current";
  let used = 0;
  let limit = 0;
  let unitLabel = "units";

  if (resource === "databases") {
    if (typeof currentCount !== "number") return null;
    used = currentCount;
    limit = overview.entitlements.max_databases ?? 0;
    unitLabel = "database connections";
  } else {
    const unitsUsed = overview.billable_units_used ?? 0;
    const unitsLimit = overview.billable_units_limit ?? overview.entitlements.monthly_billable_units ?? 0;
    const tokensUsed = overview.measured_tokens ?? 0;
    const tokensLimit = overview.entitlements.monthly_tokens ?? 0;

    const unitPct = unitsLimit > 0 ? unitsUsed / unitsLimit : 0;
    const tokenPct = tokensLimit > 0 ? tokensUsed / tokensLimit : 0;
    if (tokenPct > unitPct) {
      used = tokensUsed;
      limit = tokensLimit;
      unitLabel = "monthly AI tokens";
    } else {
      used = unitsUsed;
      limit = unitsLimit;
      unitLabel = "monthly billable units";
    }
  }

  if (limit <= 0) return null;
  const pct = (used / limit) * 100;
  if (pct < 80) return null;

  const atLimit = pct >= 100;

  return (
    <div
      role="status"
      data-testid={`plan-limit-banner-${resource}`}
      className={`rounded-lg border px-4 py-3 flex flex-wrap items-center justify-between gap-3 ${
        atLimit
          ? "border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-500/40 dark:bg-rose-950/40 dark:text-rose-200"
          : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-950/40 dark:text-amber-200"
      } ${className}`}
    >
      <div className="flex items-start gap-2.5 text-xs sm:text-sm">
        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
        <div>
          <span className="font-semibold">
            {atLimit ? `${planName} plan limit reached` : `Approaching ${planName} plan limit`}:
          </span>{" "}
          {used.toLocaleString()} / {limit.toLocaleString()} {unitLabel} ({Math.round(pct)}%).
        </div>
      </div>

      <Link
        to="/dashboard/billing"
        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md text-xs font-semibold bg-primary text-primary-foreground hover:opacity-90 shrink-0"
      >
        Upgrade Plan
        <ArrowUpRight className="w-3.5 h-3.5" />
      </Link>
    </div>
  );
}
