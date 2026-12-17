import { API_BASE_URL } from "../../config/api";

export const WALKTHROUGH_STORAGE_KEY = "dataspeak_walkthrough_completed_at";

export interface WalkthroughStep {
  id: string;
  stepNumber: number;
  title: string;
  summary: string;
  actionHint: string;
  primaryRoute: string;
  primaryLabel: string;
  secondaryRoutes?: Array<{ label: string; href: string }>;
  tourTarget?: string;
}

export const WALKTHROUGH_STEPS: WalkthroughStep[] = [
  {
    id: "plan-quotas",
    stepNumber: 1,
    title: "Plan & Quotas",
    summary:
      "Review your active tier, token and query quotas, spend caps, and upgrade seamlessly via Stripe Checkout or Interactive Sandbox.",
    actionHint: "Check your current tier or test an upgrade to Pro.",
    primaryRoute: "/dashboard/billing",
    primaryLabel: "Open Billing & Budgets",
    tourTarget: "billing-header",
  },
  {
    id: "data-sources",
    stepNumber: 2,
    title: "Connect DB or Upload CSV / PDF",
    summary:
      "Connect read-only PostgreSQL, MySQL, MongoDB, or SQLite databases, upload CSV/XLSX spreadsheets for instant EDA, or index PDFs.",
    actionHint: "Add a live database or jump straight to CSV Analytics.",
    primaryRoute: "/dashboard/databases",
    primaryLabel: "Open Databases",
    secondaryRoutes: [
      { label: "CSV Analytics", href: "/dashboard/csv-analytics" },
      { label: "Upload Docs", href: "/dashboard/upload-documents" },
    ],
    tourTarget: "databases-header",
  },
  {
    id: "insights-v2",
    stepNumber: 3,
    title: "Explore Insights V2",
    summary:
      "Run deterministic SQL metric recipes, interactive drill-down charts, and AutoML target predictions without manual query writing.",
    actionHint: "Select a database or dataset to inspect KPIs and charts.",
    primaryRoute: "/dashboard/insights",
    primaryLabel: "Open DB Insights",
    secondaryRoutes: [
      { label: "CSV Analytics", href: "/dashboard/csv-analytics" },
    ],
    tourTarget: "insights-header",
  },
  {
    id: "grounded-chat",
    stepNumber: 4,
    title: "Grounded AI Chat & Evidence",
    summary:
      "Ask natural-language questions across SQL databases and documents, then verify every citation and generated SQL query in Evidence Explorer.",
    actionHint: "Ask a question and inspect the attached citations.",
    primaryRoute: "/dashboard/chat",
    primaryLabel: "Open AI Assistant",
    secondaryRoutes: [
      { label: "Evidence Explorer", href: "/dashboard/evidence" },
    ],
  },
  {
    id: "widget-voice",
    stepNumber: 5,
    title: "Deploy Widget & Voice",
    summary:
      "Generate an origin-allowlisted publishable widget key for your site, customize its look, and review PII-masked voice call escalations.",
    actionHint: "Copy your embed snippet or review voice transcripts.",
    primaryRoute: "/dashboard/chatbot",
    primaryLabel: "Open Chatbot Widget",
    secondaryRoutes: [
      { label: "Voice Support", href: "/dashboard/voice-support" },
    ],
    tourTarget: "widget-header",
  },
];

export function readLocalWalkthroughCompletedAt(): string | null {
  try {
    return localStorage.getItem(WALKTHROUGH_STORAGE_KEY);
  } catch {
    return null;
  }
}

/**
 * Persists walkthrough completion (or reset when `completed === false`) to
 * `PATCH /api/users/me/walkthrough` with localStorage fallback.
 */
export async function persistWalkthroughState(completed: boolean): Promise<string | null> {
  const localValue = completed ? new Date().toISOString() : null;
  try {
    if (localValue) {
      localStorage.setItem(WALKTHROUGH_STORAGE_KEY, localValue);
    } else {
      localStorage.removeItem(WALKTHROUGH_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota / privacy mode errors
  }

  let token: string | null = null;
  try {
    token = localStorage.getItem("token");
  } catch {
    token = null;
  }
  if (!token) {
    return localValue;
  }

  try {
    const res = await fetch(`${API_BASE_URL}/api/users/me/walkthrough`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ completed }),
    });
    if (!res.ok) {
      return localValue;
    }
    const user = await res.json();
    const serverVal = typeof user?.walkthrough_completed_at === "string"
      ? user.walkthrough_completed_at
      : localValue;
    try {
      if (serverVal) {
        localStorage.setItem(WALKTHROUGH_STORAGE_KEY, serverVal);
      } else {
        localStorage.removeItem(WALKTHROUGH_STORAGE_KEY);
      }
    } catch {
      // Ignore storage errors
    }
    return serverVal;
  } catch {
    return localValue;
  }
}
