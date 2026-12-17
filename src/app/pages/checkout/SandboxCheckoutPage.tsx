import React, { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { AlertCircle, ArrowLeft, CheckCircle2, CreditCard, Lock, ShieldCheck, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";

interface PlanSummary {
  name: string;
  priceLabel: string;
  features: string[];
}

const PLAN_SUMMARIES: Record<string, PlanSummary> = {
  pro: {
    name: "Pro Plan",
    priceLabel: "$49.00 / month",
    features: [
      "2,500,000 monthly AI tokens",
      "5,000 monthly billable units",
      "Up to 15 connected databases",
      "OIDC SSO & scheduled reports",
    ],
  },
  enterprise: {
    name: "Enterprise Plan",
    priceLabel: "$199.00 / month",
    features: [
      "10,000,000 monthly AI tokens",
      "50,000 monthly billable units",
      "Up to 100 connected databases",
      "OIDC SSO, SCIM 2.0 & priority support",
    ],
  },
};

function getAuthToken(): string | null {
  return localStorage.getItem("token") || localStorage.getItem("access_token");
}

export function SandboxCheckoutPage() {
  const { sessionId = "" } = useParams<{ sessionId: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const planTier = (searchParams.get("plan_tier") || "pro").toLowerCase();
  const plan = useMemo(
    () => PLAN_SUMMARIES[planTier] || PLAN_SUMMARIES.pro,
    [planTier]
  );

  const [cardNumber, setCardNumber] = useState("4242 4242 4242 4242");
  const [cardholderName, setCardholderName] = useState("DataSpeak Evaluator");
  const [expiry, setExpiry] = useState("12/28");
  const [cvc, setCvc] = useState("424");
  const [submitting, setSubmitting] = useState(false);
  const [declineError, setDeclineError] = useState<string | null>(null);

  const applyPreset = (type: "approve" | "decline") => {
    setDeclineError(null);
    if (type === "approve") {
      setCardNumber("4242 4242 4242 4242");
    } else {
      setCardNumber("4000 0000 0000 0002");
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sessionId) {
      setDeclineError("Missing sandbox checkout session ID.");
      return;
    }

    const token = getAuthToken();
    if (!token) {
      toast.error("Please sign in to complete checkout.");
      navigate("/login");
      return;
    }

    setSubmitting(true);
    setDeclineError(null);

    try {
      const res = await fetch(`${API_BASE_URL}/api/billing/sandbox/complete`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          session_id: decodeURIComponent(sessionId),
          card_number: cardNumber,
          cardholder_name: cardholderName.trim() || undefined,
          expiry: expiry.trim() || undefined,
          cvc: cvc.trim() || undefined,
        }),
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg =
          typeof data?.detail === "string"
            ? data.detail
            : `Payment failed (${res.status})`;
        setDeclineError(msg);
        toast.error(msg);
        return;
      }

      toast.success(
        `Payment approved! Receipt ${data.receipt_number} issued.`
      );

      const redirectUrl = String(data.redirect_url || "/dashboard/billing?checkout=success");
      try {
        const parsed = new URL(redirectUrl, window.location.origin);
        if (parsed.origin === window.location.origin) {
          navigate(`${parsed.pathname}${parsed.search}`);
          return;
        }
      } catch {
        // Fallback to direct assignment below
      }
      window.location.assign(redirectUrl);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Network error during checkout";
      setDeclineError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-4xl grid grid-cols-1 lg:grid-cols-5 rounded-2xl overflow-hidden border border-slate-800 bg-slate-900 shadow-2xl">
        {/* Left: Order Summary */}
        <div className="lg:col-span-2 bg-slate-950 p-6 sm:p-8 border-b lg:border-b-0 lg:border-r border-slate-800 flex flex-col justify-between">
          <div>
            <button
              type="button"
              onClick={() => navigate("/dashboard/billing?checkout=canceled")}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300 hover:text-white mb-6"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Cancel & return to Billing
            </button>

            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 text-xs font-medium mb-4">
              <Sparkles className="w-3.5 h-3.5" />
              Interactive Sandbox Checkout
            </div>

            <h1 className="text-2xl font-bold text-white">{plan.name}</h1>
            <p className="text-3xl font-extrabold text-primary mt-2 tabular-nums">
              {plan.priceLabel}
            </p>
            <p className="text-xs text-slate-400 mt-1">
              Billed monthly · Cancel or switch anytime
            </p>

            <ul className="mt-6 space-y-2.5">
              {plan.features.map((feat) => (
                <li
                  key={feat}
                  className="flex items-start gap-2 text-sm text-slate-200"
                >
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <span>{feat}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="mt-8 pt-4 border-t border-slate-800/80 flex items-center gap-2 text-xs text-slate-400">
            <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>
              HMAC-signed sandbox session · No real card is charged.
            </span>
          </div>
        </div>

        {/* Right: Card Payment Form */}
        <div className="lg:col-span-3 p-6 sm:p-8 bg-slate-900">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-lg font-semibold text-white flex items-center gap-2">
              <CreditCard className="w-5 h-5 text-indigo-400" />
              Payment details
            </h2>
            <span className="inline-flex items-center gap-1 text-xs text-slate-400">
              <Lock className="w-3.5 h-3.5" />
              256-bit TLS
            </span>
          </div>

          {/* 1-click test presets */}
          <div className="mb-5 p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/70">
            <p className="text-xs font-medium text-slate-300 mb-2">
              Quick test card presets:
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => applyPreset("approve")}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25 transition-colors"
              >
                Use Visa 4242 (Approve)
              </button>
              <button
                type="button"
                onClick={() => applyPreset("decline")}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-rose-500/15 text-rose-300 border border-rose-500/30 hover:bg-rose-500/25 transition-colors"
              >
                Use Card 4000 (Decline)
              </button>
            </div>
          </div>

          {declineError && (
            <div
              role="alert"
              className="mb-4 p-3 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200 text-sm flex items-start gap-2"
            >
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{declineError}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label
                htmlFor="sandbox-card-number"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Card number
              </label>
              <input
                id="sandbox-card-number"
                type="text"
                value={cardNumber}
                onChange={(e) => setCardNumber(e.target.value)}
                placeholder="4242 4242 4242 4242"
                required
                className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            <div>
              <label
                htmlFor="sandbox-cardholder"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Cardholder name
              </label>
              <input
                id="sandbox-cardholder"
                type="text"
                value={cardholderName}
                onChange={(e) => setCardholderName(e.target.value)}
                required
                className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="sandbox-expiry"
                  className="block text-xs font-medium text-slate-300 mb-1.5"
                >
                  Expiry (MM/YY)
                </label>
                <input
                  id="sandbox-expiry"
                  type="text"
                  value={expiry}
                  onChange={(e) => setExpiry(e.target.value)}
                  required
                  className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
              <div>
                <label
                  htmlFor="sandbox-cvc"
                  className="block text-xs font-medium text-slate-300 mb-1.5"
                >
                  CVC
                </label>
                <input
                  id="sandbox-cvc"
                  type="text"
                  value={cvc}
                  onChange={(e) => setCvc(e.target.value)}
                  required
                  className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
            </div>

            <div className="pt-2 flex flex-col sm:flex-row gap-3">
              <button
                type="submit"
                disabled={submitting}
                className="flex-1 py-2.5 px-4 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white text-sm font-semibold transition-colors cursor-pointer"
              >
                {submitting ? "Processing payment..." : `Pay ${plan.priceLabel.split(" ")[0]} & Activate`}
              </button>
              <button
                type="button"
                onClick={() => navigate("/dashboard/billing?checkout=canceled")}
                disabled={submitting}
                className="py-2.5 px-4 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-300 text-sm font-medium transition-colors cursor-pointer"
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
