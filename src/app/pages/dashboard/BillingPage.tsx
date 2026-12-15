import { useState, useEffect, useCallback } from "react";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  CreditCard,
  DollarSign,
  ExternalLink,
  FileText,
  Info,
  Printer,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { API_BASE_URL } from "../../config/api";

export type PlanTier = "free" | "pro" | "enterprise";
export type HardLimitAction = "reject" | "downgrade_model" | "alert_only";

export interface PlanEntitlementOut {
  plan_tier: PlanTier | string;
  display_name: string;
  unit_amount_minor: number;
  currency: string;
  monthly_tokens: number;
  monthly_billable_units: number;
  max_databases: number;
  features: {
    sso_oidc: boolean;
    scim: boolean;
    scheduled_reports: boolean;
    custom_budgets: boolean;
  };
}

export interface PlansResponse {
  plan_version: number;
  currency: string;
  plans: PlanEntitlementOut[];
}

export interface SubscriptionOut {
  id?: number;
  tenant_id?: number;
  plan_tier: PlanTier | string;
  status: string;
  checkout_mode?: string | null;
  unit_amount_minor?: number;
  currency?: string;
  cancel_at_period_end?: boolean;
  grace_period_ends_at?: string | null;
  current_period_start?: string | null;
  current_period_end?: string | null;
}

export interface TenantBudgetPolicyOut {
  tenant_id: number;
  monthly_budget_minor: number;
  currency: string;
  hard_limit_action: HardLimitAction;
  downgrade_provider?: string | null;
  downgrade_model?: string | null;
  warning_threshold_pct: number;
  measured_spend_minor: number;
  utilization_pct: number;
  budget_status: "ok" | "warning" | "exceeded" | string;
}

export interface InvoiceOut {
  id: number;
  stripe_invoice_id?: string | null;
  receipt_number?: string | null;
  amount_due_minor: number;
  amount_paid_minor: number;
  currency: string;
  status: string;
  billing_period_start?: string | null;
  billing_period_end?: string | null;
  hosted_invoice_url?: string | null;
  failure_reason?: string | null;
  created_at: string;
}

export interface InvoiceReceiptOut {
  invoice_id: number;
  receipt_number: string;
  tenant_name: string;
  plan_tier: string;
  plan_display_name: string;
  amount_due_minor: number;
  amount_paid_minor: number;
  currency: string;
  status: string;
  checkout_mode: string;
  payment_method?: string | null;
  transaction_id?: string | null;
  billing_period_start?: string | null;
  billing_period_end?: string | null;
  created_at: string;
}

export type NoticeValue =
  | string
  | boolean
  | { active?: boolean; message?: string; reason?: string; grace_period_ends_at?: string | null }
  | null
  | undefined;

export interface BillingOverviewResponse {
  subscription: SubscriptionOut;
  entitlements: PlanEntitlementOut;
  measured_spend_minor: number;
  measured_tokens: number;
  estimated_legacy_tokens: number;
  billable_units_used: number;
  billable_units_limit: number;
  currency: string;
  payment_problem?: NoticeValue;
  cancellation_notice?: NoticeValue;
  budget_policy?: TenantBudgetPolicyOut | null;
  invoices: InvoiceOut[];
  billing_mode?: string;
  gateway_mode?: "sandbox" | "stripe_test" | "stripe_live" | string;
}

export interface BillingPageProps {
  initialPlans?: PlanEntitlementOut[];
  initialOverview?: BillingOverviewResponse | null;
  initialBudgetAction?: HardLimitAction;
  skipInitialFetch?: boolean;
}

export function formatMinorCurrency(amountMinor: number, currency = "usd"): string {
  const safeCurrency = (currency || "usd").toUpperCase();
  const value = (Number.isFinite(amountMinor) ? amountMinor : 0) / 100;
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: safeCurrency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `$${value.toFixed(2)}`;
  }
}

export function usdToMinorUnits(usdInput: string | number): number {
  const parsed = typeof usdInput === "number" ? usdInput : Number(usdInput);
  if (!Number.isFinite(parsed) || parsed < 0) return 0;
  return Math.round(parsed * 100);
}

function getAuthToken(): string | null {
  try {
    return typeof localStorage !== "undefined" ? localStorage.getItem("token") : null;
  } catch {
    return null;
  }
}

function extractNoticeMessage(notice: NoticeValue, fallback: string): string | null {
  if (!notice) return null;
  if (typeof notice === "string") return notice;
  if (typeof notice === "boolean") return notice ? fallback : null;
  if (typeof notice === "object") {
    if (notice.active === false) return null;
    return notice.message || notice.reason || fallback;
  }
  return null;
}

export function BillingPage({
  initialPlans = [],
  initialOverview = null,
  initialBudgetAction,
  skipInitialFetch = false,
}: BillingPageProps) {
  const [plans, setPlans] = useState<PlanEntitlementOut[]>(initialPlans);
  const [plansLoadError, setPlansLoadError] = useState<string | null>(null);
  const [overview, setOverview] = useState<BillingOverviewResponse | null>(initialOverview);
  const [loading, setLoading] = useState(!skipInitialFetch);
  const [checkoutReturnNotice, setCheckoutReturnNotice] = useState<string | null>(null);

  const [checkingOutTier, setCheckingOutTier] = useState<string | null>(null);
  const [openingPortal, setOpeningPortal] = useState(false);
  const [reconciling, setReconciling] = useState(false);
  const [updatingLifecycle, setUpdatingLifecycle] = useState(false);
  const [activeReceipt, setActiveReceipt] = useState<InvoiceReceiptOut | null>(null);
  const [loadingReceiptId, setLoadingReceiptId] = useState<number | null>(null);

  // Budget policy form state
  const [budgetUsd, setBudgetUsd] = useState<string>(() =>
    initialOverview?.budget_policy
      ? (initialOverview.budget_policy.monthly_budget_minor / 100).toFixed(2)
      : "100.00"
  );
  const [hardLimitAction, setHardLimitAction] = useState<HardLimitAction>(
    initialBudgetAction ?? initialOverview?.budget_policy?.hard_limit_action ?? "alert_only"
  );
  const [downgradeProvider, setDowngradeProvider] = useState<string>(
    initialOverview?.budget_policy?.downgrade_provider || "gemini"
  );
  const [downgradeModel, setDowngradeModel] = useState<string>(
    initialOverview?.budget_policy?.downgrade_model || "gemini-2.5-flash"
  );
  const [warningThresholdPct, setWarningThresholdPct] = useState<string>(
    String(initialOverview?.budget_policy?.warning_threshold_pct ?? 80)
  );
  const [savingBudget, setSavingBudget] = useState(false);

  const authHeaders = () => {
    const token = getAuthToken();
    return {
      Authorization: `Bearer ${token ?? ""}`,
      "Content-Type": "application/json",
    };
  };

  const fetchBillingData = useCallback(async () => {
    setLoading(true);
    setPlansLoadError(null);
    try {
      const token = getAuthToken();
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const [plansRes, overviewRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/billing/plans`, { headers }),
        fetch(`${API_BASE_URL}/api/billing/overview`, { headers }),
      ]);

      if (plansRes.ok) {
        const plansJson: PlansResponse = await plansRes.json();
        setPlans(Array.isArray(plansJson.plans) ? plansJson.plans : []);
      } else {
        setPlans([]);
        setPlansLoadError("The plan catalog could not be loaded. Refresh to try again.");
      }

      if (overviewRes.ok) {
        const ov: BillingOverviewResponse = await overviewRes.json();
        setOverview(ov);
        if (ov.budget_policy) {
          setBudgetUsd((ov.budget_policy.monthly_budget_minor / 100).toFixed(2));
          setHardLimitAction(ov.budget_policy.hard_limit_action || "alert_only");
          setDowngradeProvider(ov.budget_policy.downgrade_provider || "gemini");
          setDowngradeModel(ov.budget_policy.downgrade_model || "gemini-2.5-flash");
          setWarningThresholdPct(String(ov.budget_policy.warning_threshold_pct ?? 80));
        }
      } else {
        const err = await overviewRes.json().catch(() => ({}));
        toast.error(err.detail || "Failed to load billing overview");
      }
    } catch {
      setPlansLoadError("The plan catalog could not be loaded. Refresh to try again.");
      toast.error("Failed to load billing and budget details");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const handleReturnParams = async () => {
      if (typeof window === "undefined") return;
      const params = new URLSearchParams(window.location.search);
      const checkoutStatus = params.get("checkout");
      const sessionId = params.get("session_id");

      if (checkoutStatus === "success" && sessionId) {
        try {
          const res = await fetch(`${API_BASE_URL}/api/billing/checkout-session/confirm`, {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ session_id: sessionId }),
          });
          const data = await res.json().catch(() => ({}));
          if (!cancelled && res.ok) {
            const receiptText = data.receipt_number ? ` (Receipt ${data.receipt_number})` : "";
            const msg = `Subscription confirmed on ${String(data.plan_tier || "selected").toUpperCase()} plan${receiptText}.`;
            setCheckoutReturnNotice(msg);
            toast.success(msg);
          } else if (!cancelled) {
            setCheckoutReturnNotice(
              "Checkout completed. Refreshing subscription status..."
            );
          }
        } catch {
          if (!cancelled) {
            setCheckoutReturnNotice(
              "Checkout completed. Use Reconcile Subscription if your plan has not updated yet."
            );
          }
        } finally {
          window.history.replaceState({}, "", window.location.pathname);
          if (!skipInitialFetch && !cancelled) {
            fetchBillingData();
          }
        }
        return;
      }

      if (checkoutStatus === "success") {
        setCheckoutReturnNotice(
          "Checkout session completed. Entitlements activate upon confirmation—use Reconcile Subscription if your plan has not updated yet."
        );
      } else if (checkoutStatus === "canceled") {
        setCheckoutReturnNotice("Checkout was canceled. Your current subscription remains unchanged.");
      }

      if (!skipInitialFetch) {
        fetchBillingData();
      }
    };

    void handleReturnParams();
    return () => {
      cancelled = true;
    };
  }, [fetchBillingData, skipInitialFetch]);

  const handleCheckout = async (planTier: "pro" | "enterprise") => {
    setCheckingOutTier(planTier);
    try {
      const origin = typeof window !== "undefined" ? window.location.origin : "";
      const res = await fetch(`${API_BASE_URL}/api/billing/checkout-session`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
          plan_tier: planTier,
          success_url: `${origin}/dashboard/billing?checkout=success`,
          cancel_url: `${origin}/dashboard/billing?checkout=canceled`,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to start checkout session");
        return;
      }
      toast.info(
        "Checkout session created. Plan entitlements activate upon Stripe webhook confirmation."
      );
      if (data.checkout_url && typeof window !== "undefined") {
        window.location.href = data.checkout_url;
      }
    } catch {
      toast.error("Failed to initiate checkout session");
    } finally {
      setCheckingOutTier(null);
    }
  };

  const handlePortalSession = async () => {
    setOpeningPortal(true);
    try {
      const returnUrl =
        typeof window !== "undefined" ? `${window.location.origin}/dashboard/billing` : "";
      const res = await fetch(`${API_BASE_URL}/api/billing/portal-session`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ return_url: returnUrl }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to open billing portal");
        return;
      }
      if (data.portal_url && typeof window !== "undefined") {
        window.location.href = data.portal_url;
      } else {
        toast.success(`Billing portal session ready (${data.mode || "configured"})`);
      }
    } catch {
      toast.error("Failed to open billing portal");
    } finally {
      setOpeningPortal(false);
    }
  };

  const handleReconcile = async () => {
    setReconciling(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/billing/reconcile`, {
        method: "POST",
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to reconcile subscription");
        return;
      }
      toast.success(
        data.downgraded_for_grace_expiry
          ? `Subscription reconciled: downgraded to ${data.plan_tier} after grace period expiry`
          : `Subscription reconciled (${data.plan_tier}: ${data.status})`
      );
      fetchBillingData();
    } catch {
      toast.error("Failed to reconcile subscription");
    } finally {
      setReconciling(false);
    }
  };

  const handleCancelSubscription = async (immediate: boolean) => {
    setUpdatingLifecycle(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/billing/subscription/cancel`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ immediate }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to cancel subscription");
        return;
      }
      toast.success(
        immediate
          ? "Subscription downgraded to Starter (Free) immediately."
          : "Subscription scheduled to cancel at the end of the current period."
      );
      await fetchBillingData();
    } catch {
      toast.error("Failed to update subscription cancellation");
    } finally {
      setUpdatingLifecycle(false);
    }
  };

  const handleResumeSubscription = async () => {
    setUpdatingLifecycle(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/billing/subscription/resume`, {
        method: "POST",
        headers: authHeaders(),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to resume subscription");
        return;
      }
      toast.success("Subscription cancellation canceled — auto-renewal resumed.");
      await fetchBillingData();
    } catch {
      toast.error("Failed to resume subscription");
    } finally {
      setUpdatingLifecycle(false);
    }
  };

  const handleViewReceipt = async (invoiceId: number) => {
    setLoadingReceiptId(invoiceId);
    try {
      const res = await fetch(`${API_BASE_URL}/api/billing/invoices/${invoiceId}/receipt`, {
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to load invoice receipt");
        return;
      }
      setActiveReceipt(data as InvoiceReceiptOut);
    } catch {
      toast.error("Failed to load invoice receipt");
    } finally {
      setLoadingReceiptId(null);
    }
  };

  const handleSaveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    const monthlyBudgetMinor = usdToMinorUnits(budgetUsd);
    const thresholdPct = Number(warningThresholdPct);
    if (!Number.isFinite(thresholdPct) || thresholdPct < 1 || thresholdPct > 100) {
      toast.error("Warning threshold must be between 1% and 100%");
      return;
    }
    if (hardLimitAction === "downgrade_model" && (!downgradeProvider.trim() || !downgradeModel.trim())) {
      toast.error("Provide both downgrade provider and downgrade model");
      return;
    }

    setSavingBudget(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/billing/budget`, {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({
          monthly_budget_minor: monthlyBudgetMinor,
          hard_limit_action: hardLimitAction,
          downgrade_provider:
            hardLimitAction === "downgrade_model" ? downgradeProvider.trim() : null,
          downgrade_model: hardLimitAction === "downgrade_model" ? downgradeModel.trim() : null,
          warning_threshold_pct: thresholdPct,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        toast.error(data.detail || "Failed to update budget policy");
        return;
      }
      toast.success("Monthly budget policy updated");
      fetchBillingData();
    } catch {
      toast.error("Failed to update budget policy");
    } finally {
      setSavingBudget(false);
    }
  };

  const currency = overview?.currency || overview?.budget_policy?.currency || "usd";
  const paymentProblemMsg = extractNoticeMessage(
    overview?.payment_problem,
    "Payment failed or past due. Update your payment method before the grace period expires to avoid downgrade."
  );
  const cancellationMsg = extractNoticeMessage(
    overview?.cancellation_notice ?? (overview?.subscription?.cancel_at_period_end ? true : null),
    "Your subscription is scheduled for cancellation at the end of the current billing period."
  );

  const budgetMinor = overview?.budget_policy?.monthly_budget_minor ?? 0;
  const measuredSpendMinor =
    overview?.measured_spend_minor ?? overview?.budget_policy?.measured_spend_minor ?? 0;
  const utilizationPct =
    overview?.budget_policy?.utilization_pct ??
    (budgetMinor > 0 ? Math.min(100, Math.round((measuredSpendMinor / budgetMinor) * 100)) : 0);
  const budgetStatus = overview?.budget_policy?.budget_status || "ok";

  const statusBadgeClass = (st: string) => {
    const normalized = (st || "").toLowerCase();
    if (normalized === "active" || normalized === "paid") {
      return "bg-emerald-100 text-emerald-800";
    }
    if (normalized === "past_due" || normalized === "open" || normalized === "warning") {
      return "bg-amber-100 text-amber-800";
    }
    if (normalized === "canceled" || normalized === "uncollectible" || normalized === "exceeded") {
      return "bg-rose-100 text-rose-800";
    }
    return "bg-slate-100 text-slate-700";
  };

  const gatewayModeLabel = (() => {
    const gm = overview?.gateway_mode;
    if (gm === "stripe_live") return "Stripe Live";
    if (gm === "stripe_test") return "Stripe Test";
    if (gm === "sandbox") return "Interactive Sandbox";
    return overview?.billing_mode === "live" ? "Stripe Live" : "Interactive Sandbox";
  })();

  return (
    <div className="premium-page premium-billing-page p-6 space-y-6 max-w-6xl mx-auto">
      <div className="premium-page-header flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <CreditCard className="w-6 h-6 text-primary" />
            Billing &amp; Budgets
          </h1>
          <p className="text-sm text-muted-foreground">
            Manage subscription plans, Stripe billing portal, measured spend budgets, and invoices.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {overview && (
            <span
              data-testid="billing-gateway-badge"
              className="text-xs px-2.5 py-1 rounded-full border bg-muted font-medium"
            >
              Gateway: {gatewayModeLabel}
            </span>
          )}
          <button
            type="button"
            onClick={fetchBillingData}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium rounded-md border bg-background hover:bg-muted disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Return URL webhook clarification */}
      {checkoutReturnNotice && (
        <div className="p-4 rounded-lg border border-blue-200 bg-blue-50 flex items-start gap-3">
          <Info className="w-5 h-5 text-blue-700 shrink-0 mt-0.5" />
          <p className="text-xs text-blue-900">{checkoutReturnNotice}</p>
        </div>
      )}

      {/* Payment Problem Banner */}
      {paymentProblemMsg && (
        <div
          role="alert"
          className="p-4 rounded-lg border border-rose-300 bg-rose-50 flex items-start gap-3"
        >
          <ShieldAlert className="w-5 h-5 text-rose-700 shrink-0 mt-0.5" />
          <div className="text-sm text-rose-900 space-y-0.5">
            <div className="font-semibold">Payment Problem</div>
            <p className="text-xs">{paymentProblemMsg}</p>
          </div>
        </div>
      )}

      {/* Cancellation Notice Banner */}
      {cancellationMsg && (
        <div
          role="status"
          className="p-4 rounded-lg border border-amber-300 bg-amber-50 flex items-start gap-3"
        >
          <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
          <div className="text-sm text-amber-900 space-y-0.5">
            <div className="font-semibold">Cancellation Notice</div>
            <p className="text-xs">{cancellationMsg}</p>
          </div>
        </div>
      )}

      {loading && !overview ? (
        <div className="p-6 text-sm text-muted-foreground border rounded-lg bg-card">
          Loading subscription and budget details...
        </div>
      ) : (
        <>
          {/* Current Plan & Entitlements Card */}
          <div className="p-5 rounded-lg border bg-card space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold">
                    Current Plan:{" "}
                    {overview?.entitlements?.display_name ||
                      overview?.subscription?.plan_tier ||
                      "Starter"}
                  </h2>
                  <span
                    className={`text-xs px-2.5 py-0.5 rounded-full font-medium ${statusBadgeClass(
                      overview?.subscription?.status || "active"
                    )}`}
                  >
                    {overview?.subscription?.status || "active"}
                  </span>
                </div>
                <p className="text-xs text-muted-foreground">
                  Entitlements are synchronized from verified webhook events and database
                  subscription state.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {overview?.subscription?.plan_tier &&
                  overview.subscription.plan_tier !== "free" && (
                    <>
                      {overview.subscription.cancel_at_period_end ? (
                        <button
                          type="button"
                          onClick={handleResumeSubscription}
                          disabled={updatingLifecycle}
                          className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md border border-emerald-500/40 bg-emerald-500/10 text-emerald-700 hover:bg-emerald-500/20 disabled:opacity-50"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          Resume Subscription
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleCancelSubscription(false)}
                          disabled={updatingLifecycle}
                          className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md border border-amber-500/40 bg-amber-500/10 text-amber-800 hover:bg-amber-500/20 disabled:opacity-50"
                        >
                          Schedule Cancel at Period End
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleCancelSubscription(true)}
                        disabled={updatingLifecycle}
                        className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md border border-rose-500/40 bg-rose-500/10 text-rose-700 hover:bg-rose-500/20 disabled:opacity-50"
                      >
                        Downgrade to Free Now
                      </button>
                    </>
                  )}
                <button
                  type="button"
                  onClick={handleReconcile}
                  disabled={reconciling}
                  className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md border bg-background hover:bg-muted disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${reconciling ? "animate-spin" : ""}`} />
                  {reconciling ? "Reconciling..." : "Reconcile Subscription"}
                </button>
                <button
                  type="button"
                  onClick={handlePortalSession}
                  disabled={openingPortal}
                  className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90 disabled:opacity-50"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                  {openingPortal ? "Opening..." : "Manage Billing Portal"}
                </button>
              </div>
            </div>

            {overview?.entitlements && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-2">
                <div className="p-3 rounded-md border bg-muted/30">
                  <div className="text-xs text-muted-foreground">Monthly Token Quota</div>
                  <div className="text-base font-semibold">
                    {overview.entitlements.monthly_tokens.toLocaleString()}
                  </div>
                </div>
                <div className="p-3 rounded-md border bg-muted/30">
                  <div className="text-xs text-muted-foreground">Monthly Billable Units</div>
                  <div className="text-base font-semibold">
                    {overview.billable_units_used.toLocaleString()} /{" "}
                    {overview.entitlements.monthly_billable_units.toLocaleString()}
                  </div>
                </div>
                <div className="p-3 rounded-md border bg-muted/30">
                  <div className="text-xs text-muted-foreground">Max Databases</div>
                  <div className="text-base font-semibold">
                    {overview.entitlements.max_databases}
                  </div>
                </div>
                <div className="p-3 rounded-md border bg-muted/30">
                  <div className="text-xs text-muted-foreground">Entitled Features</div>
                  <div className="text-xs font-medium mt-1 flex flex-wrap gap-1.5">
                    {overview.entitlements.features.sso_oidc && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                        OIDC SSO
                      </span>
                    )}
                    {overview.entitlements.features.scim && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                        SCIM 2.0
                      </span>
                    )}
                    {overview.entitlements.features.scheduled_reports && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                        Schedules
                      </span>
                    )}
                    {overview.entitlements.features.custom_budgets && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                        Custom Budgets
                      </span>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Available Plans Grid */}
          <div className="space-y-3">
            <div>
              <h2 className="text-lg font-semibold">Available Plans</h2>
              <p className="text-xs text-muted-foreground">
                Upgrades create a checkout session. Plan entitlements activate only upon verified
                webhook confirmation, never from browser redirect alone.
              </p>
            </div>
            {loading ? (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4" aria-label="Loading plans">
                {[1, 2, 3].map((plan) => (
                  <div key={plan} className="h-48 animate-pulse rounded-xl border border-border bg-card" />
                ))}
              </div>
            ) : plansLoadError ? (
              <div role="alert" className="flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50/70 p-5 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-start gap-3">
                  <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
                  <div>
                    <p className="text-sm font-semibold">Plan catalog unavailable</p>
                    <p className="mt-1 text-xs text-muted-foreground">{plansLoadError}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={fetchBillingData}
                  className="inline-flex items-center justify-center gap-2 rounded-lg border border-border bg-background px-3 py-2 text-sm font-medium hover:bg-muted"
                >
                  <RefreshCw className="h-4 w-4" />
                  Retry
                </button>
              </div>
            ) : plans.length === 0 ? (
              <div role="status" className="rounded-xl border border-dashed border-border bg-muted/40 p-6 text-center">
                <CreditCard className="mx-auto h-6 w-6 text-muted-foreground" />
                <p className="mt-2 text-sm font-semibold">No plans are available</p>
                <p className="mt-1 text-xs text-muted-foreground">Plan options will appear here when the catalog is configured.</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {plans.map((plan) => {
                const isCurrent =
                  (overview?.subscription?.plan_tier || "free").toLowerCase() ===
                  plan.plan_tier.toLowerCase();
                const isUpgradeable = plan.plan_tier === "pro" || plan.plan_tier === "enterprise";
                return (
                  <div
                    key={plan.plan_tier}
                    className={`p-5 rounded-lg border bg-card flex flex-col justify-between space-y-4 ${
                      isCurrent ? "border-primary ring-1 ring-primary/20" : ""
                    }`}
                  >
                    <div className="space-y-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-base font-semibold">{plan.display_name}</span>
                        {isCurrent && (
                          <span className="text-[11px] px-2 py-0.5 rounded-full bg-primary/10 text-primary font-medium">
                            Current Plan
                          </span>
                        )}
                      </div>
                      <div className="text-2xl font-bold">
                        {formatMinorCurrency(plan.unit_amount_minor, plan.currency)}
                        <span className="text-xs font-normal text-muted-foreground"> / month</span>
                      </div>
                      <ul className="text-xs text-muted-foreground space-y-1.5">
                        <li className="flex items-center gap-1.5">
                          <Check className="w-3.5 h-3.5 text-emerald-600" />
                          {plan.monthly_tokens.toLocaleString()} monthly tokens
                        </li>
                        <li className="flex items-center gap-1.5">
                          <Check className="w-3.5 h-3.5 text-emerald-600" />
                          {plan.monthly_billable_units.toLocaleString()} billable units
                        </li>
                        <li className="flex items-center gap-1.5">
                          <Check className="w-3.5 h-3.5 text-emerald-600" />
                          Up to {plan.max_databases} database connections
                        </li>
                        <li className="flex items-center gap-1.5">
                          <Check
                            className={`w-3.5 h-3.5 ${
                              plan.features.sso_oidc ? "text-emerald-600" : "text-slate-300"
                            }`}
                          />
                          Enterprise OIDC SSO &amp; SCIM:{" "}
                          {plan.features.sso_oidc ? "Included" : "Upgrade required"}
                        </li>
                      </ul>
                    </div>

                    {isUpgradeable && !isCurrent ? (
                      <button
                        type="button"
                        disabled={checkingOutTier === plan.plan_tier}
                        onClick={() => handleCheckout(plan.plan_tier as "pro" | "enterprise")}
                        className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90 disabled:opacity-50"
                      >
                        <ArrowUpRight className="w-3.5 h-3.5" />
                        {checkingOutTier === plan.plan_tier
                          ? "Redirecting..."
                          : `Upgrade to ${plan.display_name}`}
                      </button>
                    ) : (
                      <div className="text-xs text-center py-2 rounded-md border bg-muted/40 text-muted-foreground">
                        {isCurrent ? "Active tier" : "Base tier"}
                      </div>
                    )}
                  </div>
                );
                })}
              </div>
            )}
          </div>

          {/* Measured Spend & Budget Controls */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="p-5 rounded-lg border bg-card space-y-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-semibold flex items-center gap-2">
                  <DollarSign className="w-4 h-4 text-primary" />
                  Measured Spend &amp; Token Separation
                </h2>
                <span
                  className={`text-xs px-2.5 py-0.5 rounded-full font-medium ${statusBadgeClass(
                    budgetStatus
                  )}`}
                >
                  Budget: {budgetStatus}
                </span>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">Measured Operational Spend</span>
                  <span className="font-semibold">
                    {formatMinorCurrency(measuredSpendMinor, currency)} /{" "}
                    {formatMinorCurrency(budgetMinor, currency)} (
                    {utilizationPct.toFixed(1)}%)
                  </span>
                </div>
                <div className="w-full h-2.5 bg-muted rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      budgetStatus === "exceeded"
                        ? "bg-rose-600"
                        : budgetStatus === "warning"
                        ? "bg-amber-500"
                        : "bg-emerald-600"
                    }`}
                    style={{ width: `${Math.min(100, Math.max(0, utilizationPct))}%` }}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="p-3 rounded-md border border-emerald-200 bg-emerald-50/70">
                  <div className="text-xs font-semibold text-emerald-900">
                    Measured (Provider) Tokens
                  </div>
                  <div className="text-lg font-bold text-emerald-950">
                    {(overview?.measured_tokens ?? 0).toLocaleString()}
                  </div>
                  <div className="text-[11px] text-emerald-800">
                    Counted toward budget spend
                  </div>
                </div>
                <div className="p-3 rounded-md border border-amber-200 bg-amber-50/70">
                  <div className="text-xs font-semibold text-amber-900">
                    Estimated / Legacy Tokens
                  </div>
                  <div className="text-lg font-bold text-amber-950">
                    {(overview?.estimated_legacy_tokens ?? 0).toLocaleString()}
                  </div>
                  <div className="text-[11px] text-amber-800">
                    Excluded from billed spend
                  </div>
                </div>
              </div>
            </div>

            {/* Budget Policy Form */}
            <form onSubmit={handleSaveBudget} className="p-5 rounded-lg border bg-card space-y-4">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-semibold flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-primary" />
                  Monthly Budget Guardrails
                </h2>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="monthly-budget-usd" className="block text-xs font-medium mb-1">
                    Monthly Budget (USD)
                  </label>
                  <input
                    id="monthly-budget-usd"
                    type="number"
                    step="0.01"
                    min="0"
                    value={budgetUsd}
                    onChange={(e) => setBudgetUsd(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label
                    htmlFor="warning-threshold-pct"
                    className="block text-xs font-medium mb-1"
                  >
                    Warning Threshold (%)
                  </label>
                  <input
                    id="warning-threshold-pct"
                    type="number"
                    min={1}
                    max={100}
                    value={warningThresholdPct}
                    onChange={(e) => setWarningThresholdPct(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="hard-limit-action" className="block text-xs font-medium mb-1">
                  Hard Limit Enforcement Action
                </label>
                <select
                  id="hard-limit-action"
                  value={hardLimitAction}
                  onChange={(e) => setHardLimitAction(e.target.value as HardLimitAction)}
                  className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                >
                  <option value="reject">Reject Requests (HTTP 402)</option>
                  <option value="downgrade_model">Downgrade to Lower-Cost Model</option>
                  <option value="alert_only">Alert Only (Allow Execution)</option>
                </select>
              </div>

              {hardLimitAction === "downgrade_model" && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-3 rounded-md border bg-muted/40">
                  <div>
                    <label
                      htmlFor="downgrade-provider"
                      className="block text-xs font-medium mb-1"
                    >
                      Downgrade Provider
                    </label>
                    <input
                      id="downgrade-provider"
                      required
                      placeholder="gemini"
                      value={downgradeProvider}
                      onChange={(e) => setDowngradeProvider(e.target.value)}
                      className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                    />
                  </div>
                  <div>
                    <label htmlFor="downgrade-model" className="block text-xs font-medium mb-1">
                      Downgrade Model
                    </label>
                    <input
                      id="downgrade-model"
                      required
                      placeholder="gemini-2.5-flash"
                      value={downgradeModel}
                      onChange={(e) => setDowngradeModel(e.target.value)}
                      className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                    />
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={savingBudget}
                className="px-4 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90 disabled:opacity-50"
              >
                {savingBudget ? "Saving..." : "Save Budget Policy"}
              </button>
            </form>
          </div>

          {/* Invoices Table */}
          <div className="p-5 rounded-lg border bg-card space-y-4">
            <div>
              <h2 className="text-base font-semibold">Invoices</h2>
              <p className="text-xs text-muted-foreground">
                Billing history formatted from verified integer minor units.
              </p>
            </div>

            {!overview?.invoices || overview.invoices.length === 0 ? (
              <p className="text-sm text-muted-foreground">No invoices recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs text-muted-foreground">
                      <th className="py-2 pr-4">Period</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2 pr-4">Amount Due</th>
                      <th className="py-2 pr-4">Amount Paid</th>
                      <th className="py-2 pr-4">Failure Reason</th>
                      <th className="py-2 text-right">Invoice</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.invoices.map((inv) => (
                      <tr key={inv.id} className="border-b last:border-b-0">
                        <td className="py-2.5 pr-4 text-xs">
                          {inv.billing_period_start && inv.billing_period_end
                            ? `${new Date(inv.billing_period_start).toLocaleDateString()} – ${new Date(
                                inv.billing_period_end
                              ).toLocaleDateString()}`
                            : new Date(inv.created_at).toLocaleDateString()}
                        </td>
                        <td className="py-2.5 pr-4">
                          <span
                            className={`text-xs px-2 py-0.5 rounded-full font-medium ${statusBadgeClass(
                              inv.status
                            )}`}
                          >
                            {inv.status}
                          </span>
                        </td>
                        <td className="py-2.5 pr-4 font-mono text-xs">
                          {formatMinorCurrency(inv.amount_due_minor, inv.currency)}
                        </td>
                        <td className="py-2.5 pr-4 font-mono text-xs">
                          {formatMinorCurrency(inv.amount_paid_minor, inv.currency)}
                        </td>
                        <td className="py-2.5 pr-4 text-xs text-rose-700">
                          {inv.failure_reason || "-"}
                        </td>
                        <td className="py-2.5 text-right text-xs space-x-3">
                          {inv.hosted_invoice_url && (
                            <a
                              href={inv.hosted_invoice_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-primary hover:underline"
                            >
                              Hosted <ExternalLink className="w-3 h-3" />
                            </a>
                          )}
                          <button
                            type="button"
                            onClick={() => handleViewReceipt(inv.id)}
                            disabled={loadingReceiptId === inv.id}
                            className="inline-flex items-center gap-1 text-primary hover:underline disabled:opacity-50"
                          >
                            <FileText className="w-3 h-3" />
                            {loadingReceiptId === inv.id ? "Loading..." : "View Receipt"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {/* Printable Invoice Receipt Modal */}
      {activeReceipt && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Invoice Receipt"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
        >
          <div className="w-full max-w-lg rounded-xl border bg-card text-card-foreground shadow-2xl p-6 space-y-5">
            <div className="flex items-start justify-between gap-4 border-b pb-4">
              <div>
                <p className="text-xs uppercase tracking-wider text-muted-foreground font-semibold">
                  Payment Receipt
                </p>
                <h3 className="text-lg font-bold mt-0.5">{activeReceipt.receipt_number}</h3>
                <p className="text-xs text-muted-foreground">
                  Issued {new Date(activeReceipt.created_at).toLocaleString()}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close receipt modal"
                onClick={() => setActiveReceipt(null)}
                className="p-1.5 rounded-md hover:bg-muted text-muted-foreground"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <div className="text-xs text-muted-foreground">Organization</div>
                <div className="font-medium">{activeReceipt.tenant_name}</div>
              </div>
              <div>
                <div className="text-xs text-muted-foreground">Plan</div>
                <div className="font-medium">{activeReceipt.plan_display_name}</div>
              </div>
              <div>
                <div className="text-xs text-muted-foreground">Status</div>
                <div className="font-medium capitalize">{activeReceipt.status}</div>
              </div>
              <div>
                <div className="text-xs text-muted-foreground">Checkout Mode</div>
                <div className="font-medium capitalize">{activeReceipt.checkout_mode}</div>
              </div>
              <div>
                <div className="text-xs text-muted-foreground">Amount Paid</div>
                <div className="font-bold text-base">
                  {formatMinorCurrency(activeReceipt.amount_paid_minor, activeReceipt.currency)}
                </div>
              </div>
              <div>
                <div className="text-xs text-muted-foreground">Payment Method</div>
                <div className="font-medium">{activeReceipt.payment_method || "card"}</div>
              </div>
            </div>

            {activeReceipt.transaction_id && (
              <div className="p-2.5 rounded-md bg-muted/50 text-xs font-mono break-all">
                Transaction: {activeReceipt.transaction_id}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2 border-t print:hidden">
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90"
              >
                <Printer className="w-3.5 h-3.5" />
                Print / Save PDF
              </button>
              <button
                type="button"
                onClick={() => setActiveReceipt(null)}
                className="px-3.5 py-2 text-xs font-medium rounded-md border hover:bg-muted"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
