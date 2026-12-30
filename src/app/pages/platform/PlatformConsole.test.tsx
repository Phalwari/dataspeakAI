// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { ThemeProvider } from "next-themes";
import { PlatformLayout } from "../../components/PlatformLayout";
import { PlatformOverviewPage } from "./PlatformOverviewPage";
import { PlatformTenantsPage } from "./PlatformTenantsPage";
import { PlatformTelemetryPage } from "./PlatformTelemetryPage";
import { PlatformAuditPage } from "./PlatformAuditPage";
import { PlatformTeamPage } from "./PlatformTeamPage";
import { PlatformAccountPage } from "./PlatformAccountPage";
import { TenantDetailSheet } from "../admin/components/TenantDetailSheet";
import { toast } from "sonner";

vi.mock("sonner", () => ({
  toast: {
    error: vi.fn(),
    success: vi.fn(),
    info: vi.fn(),
  },
}));

function renderPlatformShell(initialPath = "/platform") {
  return render(
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem={false}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="/platform" element={<PlatformLayout />}>
            <Route index element={<div data-testid="platform-outlet">Overview Outlet</div>} />
            <Route path="tenants" element={<div>Tenants Outlet</div>} />
          </Route>
          <Route path="/login" element={<div>Login Page</div>} />
          <Route path="/dashboard" element={<div>Customer Dashboard</div>} />
        </Routes>
      </MemoryRouter>
    </ThemeProvider>
  );
}

describe("PlatformLayout shell & permission boundary", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "test-platform-token");
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders top navbar, 6 nav links, Support badge, theme toggle, and Sign out for support operator", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 10,
          email: "support@dataspeak.ai",
          full_name: "Sam Support",
          role: "Member",
          is_platform_admin: false,
          platform_role: "support",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderPlatformShell();

    await waitFor(() => {
      expect(screen.getByTestId("platform-outlet")).toBeInTheDocument();
    });

    expect(screen.getByText("DataSpeak")).toBeInTheDocument();
    expect(screen.getByText("Platform")).toBeInTheDocument();

    for (const label of ["Overview", "Tenants", "Telemetry", "Team", "Audit", "Account"]) {
      expect(screen.getByRole("link", { name: new RegExp(label, "i") })).toBeInTheDocument();
    }

    expect(screen.getByText("Sam Support")).toBeInTheDocument();
    expect(screen.getByText("Support")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /toggle theme/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign out/i })).toBeInTheDocument();
  });

  it("renders Superadmin badge for superadmin operator", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 1,
          email: "admin@dataspeak.ai",
          full_name: "Root Operator",
          role: "Admin",
          is_platform_admin: true,
          platform_role: "superadmin",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderPlatformShell();

    await waitFor(() => {
      expect(screen.getByTestId("platform-outlet")).toBeInTheDocument();
    });

    expect(screen.getByText("Root Operator")).toBeInTheDocument();
    expect(screen.getByText("Superadmin")).toBeInTheDocument();
  });

  it("renders HTTP 403 Forbidden Platform Permission Boundary for customer Admin", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 42,
          email: "owner@acme.com",
          full_name: "Acme Admin",
          role: "Admin",
          is_platform_admin: false,
          platform_role: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderPlatformShell();

    await waitFor(() => {
      expect(screen.getByText(/HTTP 403 Forbidden/i)).toBeInTheDocument();
    });

    expect(screen.getByText(/Platform Permission Boundary/i)).toBeInTheDocument();
    expect(screen.queryByTestId("platform-outlet")).not.toBeInTheDocument();
  });
});

function renderPlatformRoutes(initialPath: string) {
  return render(
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem={false}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="/platform" element={<PlatformLayout />}>
            <Route index element={<PlatformOverviewPage />} />
            <Route path="tenants" element={<PlatformTenantsPage />} />
            <Route path="telemetry" element={<PlatformTelemetryPage />} />
            <Route path="team" element={<PlatformTeamPage />} />
            <Route path="audit" element={<PlatformAuditPage />} />
            <Route path="account" element={<PlatformAccountPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </ThemeProvider>
  );
}

const SUPERADMIN_ME = {
  id: 1,
  email: "admin@dataspeak.ai",
  full_name: "Root Operator",
  role: "Admin",
  is_platform_admin: true,
  platform_role: "superadmin",
};

const SUPPORT_ME = {
  id: 10,
  email: "support@dataspeak.ai",
  full_name: "Sam Support",
  role: "Member",
  is_platform_admin: false,
  platform_role: "support",
};

const SAMPLE_OVERVIEW = {
  tenants: { total: 12, active: 9, trialing: 2, suspended: 1 },
  capabilities: { total_enabled: 27, databases: 14, widgets: 6, voice_configs: 3, connectors: 4 },
  new_this_month: { count: 3 },
  billing_attention_30d: { count: 2 },
  near_quota_limit: { count: 1 },
  operational_alerts: { total: 2, llm_keys_in_cooldown: 1, failed_connector_syncs: 1 },
  suspended_or_cancelled: { total: 2, suspended: 1, cancelled: 1 },
};

const SAMPLE_TENANTS = [
  {
    id: 1,
    company: "Acme Corp",
    email: "owner@acme.com",
    plan: "Pro",
    queries: 500,
    databases: 2,
    users_count: 5,
    status: "active",
    joined: "Nov 01, 2026",
    usage: 95,
    subscription_status: "active",
    cancel_at_period_end: false,
    current_period_end: "2026-12-20T00:00:00Z",
    widgets_count: 1,
    voice_enabled: true,
    connectors_count: 2,
    billing_attention_30d: false,
  },
  {
    id: 2,
    company: "Beta Labs",
    email: "ops@betalabs.io",
    plan: "Starter",
    queries: 40,
    databases: 1,
    users_count: 2,
    status: "active",
    joined: "Dec 02, 2026",
    usage: 25,
    subscription_status: "trialing",
    cancel_at_period_end: true,
    current_period_end: "2026-12-25T00:00:00Z",
    widgets_count: 0,
    voice_enabled: false,
    connectors_count: 0,
    billing_attention_30d: true,
  },
  {
    id: 3,
    company: "Gamma Suspended",
    email: "admin@gamma.co",
    plan: "Enterprise",
    queries: 1000,
    databases: 4,
    users_count: 10,
    status: "suspended",
    joined: "Oct 10, 2026",
    usage: 10,
    subscription_status: "canceled",
    cancel_at_period_end: false,
    current_period_end: null,
    widgets_count: 2,
    voice_enabled: false,
    connectors_count: 1,
    billing_attention_30d: false,
  },
];

const SAMPLE_TENANT_DETAIL = {
  id: 1,
  company: "Acme Corp",
  status: "active",
  suspended_at: null,
  suspended_reason: null,
  created_at: "2026-11-01T00:00:00Z",
  billing_period: "2026-12",
  limits: {
    plan: "Pro",
    token_limit: 1000000,
    billable_units_limit: 1000,
    monthly_query_limit: 5000,
    monthly_voice_minutes_limit: 120,
    max_databases: 10,
    quota_source: "plan",
  },
  period_usage: { tokens: 250000, billable_units: 950, cost_usd: 1.25, queries: 500 },
  usage_percent: 95,
  counts: {
    users: 5,
    databases: 2,
    documents: 12,
    active_api_keys: 2,
    enabled_widget_keys: 1,
    total_queries: 500,
  },
};

function installResizeObserverMock() {
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class ResizeObserver {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  }
}

describe("PlatformOverviewPage", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "test-platform-token");
    installResizeObserverMock();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders all 7 live cards from GET /api/admin/overview with working links and zero Simulated text", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/overview")) {
        return new Response(JSON.stringify(SAMPLE_OVERVIEW), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform");

    await waitFor(() => {
      expect(screen.getByText("Capabilities enabled")).toBeInTheDocument();
    });

    expect(screen.getByText("Every organization on DataSpeak at a glance.")).toBeInTheDocument();

    for (const heading of [
      "Capabilities enabled",
      "New this month",
      "Billing attention in 30d",
      "Near quota limit",
      "Operational health alerts",
      "Suspended & cancelled",
    ]) {
      expect(screen.getByText(heading)).toBeInTheDocument();
    }
    expect(screen.getAllByText("Tenants").length).toBeGreaterThanOrEqual(1);

    expect(screen.queryByText(/Simulated/i)).not.toBeInTheDocument();

    const hrefs = screen
      .getAllByRole("link", { name: /^View( all)?$/i })
      .map((el) => el.getAttribute("href"));

    expect(hrefs).toContain("/platform/tenants");
    expect(hrefs).toContain("/platform/tenants?filter=billing_attention");
    expect(hrefs).toContain("/platform/tenants?filter=near_limit");
    expect(hrefs).toContain("/platform/telemetry");
    expect(hrefs).toContain("/platform/tenants?filter=suspended_cancelled");
  });
});

describe("PlatformTenantsPage", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "test-platform-token");
    installResizeObserverMock();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  function mockTenantsFetch(me: typeof SUPERADMIN_ME | typeof SUPPORT_ME) {
    return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(me), { status: 200 });
      }
      if (url.endsWith("/api/admin/tenants")) {
        return new Response(JSON.stringify(SAMPLE_TENANTS), { status: 200 });
      }
      if (url.endsWith("/api/admin/tenants/1")) {
        return new Response(JSON.stringify(SAMPLE_TENANT_DETAIL), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });
  }

  it("applies URL ?filter=near_limit, billing_attention, suspended_cancelled, and trialing filters", async () => {
    mockTenantsFetch(SUPERADMIN_ME);
    renderPlatformRoutes("/platform/tenants?filter=near_limit");

    await waitFor(() => {
      expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    });
    expect(screen.queryByText("Beta Labs")).not.toBeInTheDocument();
    expect(screen.queryByText("Gamma Suspended")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Billing attention/i }));
    expect(screen.getByText("Beta Labs")).toBeInTheDocument();
    expect(screen.queryByText("Acme Corp")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Suspended & cancelled/i }));
    expect(screen.getByText("Gamma Suspended")).toBeInTheDocument();
    expect(screen.queryByText("Beta Labs")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Trialing/i }));
    expect(screen.getByText("Beta Labs")).toBeInTheDocument();
    expect(screen.queryByText("Gamma Suspended")).not.toBeInTheDocument();
  });

  it("shows only Rebuild Index to Support in TenantDetailSheet", async () => {
    mockTenantsFetch(SUPPORT_ME);
    renderPlatformRoutes("/platform/tenants");

    await waitFor(() => {
      expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Acme Corp"));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Rebuild index/i })).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /^Suspend$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Quota override/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Revoke all keys/i })).not.toBeInTheDocument();
  });

  it("shows all superadmin actions to Superadmin in TenantDetailSheet", async () => {
    mockTenantsFetch(SUPERADMIN_ME);
    renderPlatformRoutes("/platform/tenants");

    await waitFor(() => {
      expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Acme Corp"));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Suspend$/i })).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Quota override/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Revoke all keys/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Rebuild index/i })).toBeInTheDocument();
  });

  it("excludes suspended tenants from near_limit and trialing filters", async () => {
    const suspendedWithHighUsageAndTrial = [
      ...SAMPLE_TENANTS,
      {
        id: 99,
        company: "Delta Suspended Trial",
        email: "ops@delta.test",
        plan: "Starter",
        queries: 500,
        databases: 1,
        users_count: 2,
        status: "suspended",
        joined: "Mar 01, 2026",
        usage: 98,
        subscription_status: "trialing",
        cancel_at_period_end: false,
        widgets_count: 0,
        voice_enabled: false,
        connectors_count: 0,
        billing_attention_30d: false,
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/tenants")) {
        return new Response(JSON.stringify(suspendedWithHighUsageAndTrial), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/tenants?filter=near_limit");

    await waitFor(() => {
      expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    });
    expect(screen.queryByText("Delta Suspended Trial")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Trialing/i }));
    expect(screen.getByText("Beta Labs")).toBeInTheDocument();
    expect(screen.queryByText("Delta Suspended Trial")).not.toBeInTheDocument();
  });
});

describe("PlatformTelemetryPage", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "test-platform-token");
    installResizeObserverMock();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders live LlmTelemetryPanel, system health, and Global Platform Activity Curve", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/stats")) {
        return new Response(
          JSON.stringify({
            total_tenants: 12,
            total_users: 48,
            total_queries: 1200,
            active_databases: 14,
            document_count: 85,
            platform_stats: [],
            platform_activity: [{ date: "2026-12-09", name: "Dec 9", queries: 42 }],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/admin/system-health")) {
        return new Response(
          JSON.stringify({
            status: "healthy",
            active_db_pools: 4,
            profiling_queue: { queued: 0, running: 0 },
            cached_dashboards_count: 7,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/admin/llm-telemetry")) {
        return new Response(
          JSON.stringify({
            gateway: {
              total_requests: 320,
              total_tokens: { total: 45000, input: 30000, output: 15000 },
              latency_ms: { p50: 180, p95: 420 },
              ttft_ms: { p50: 90, p95: 210 },
              error_count: 1,
              error_rate: 0.003,
              errors_by_status: {},
              requests_by_tier: { standard: 320 },
              requests_by_provider: { gemini: 320 },
              keys: { total_tracked: 2, active: 2, in_cooldown: 0, details: [] },
            },
            daily_usage: [{ date: "2026-12-09", tokens: 45000, cost_usd: 0.12 }],
            period_cost_usd: 0.12,
            period_tokens: 45000,
            billing_period: "2026-12",
          }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/telemetry");

    await waitFor(() => {
      expect(screen.getByTestId("llm-telemetry-panel")).toBeInTheDocument();
    });
    expect(screen.getByText("Global Platform Activity Curve")).toBeInTheDocument();
    expect(screen.getByText("Service Health & Dependency Probes")).toBeInTheDocument();
    expect(screen.getByText(/4 pools/i)).toBeInTheDocument();
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("renders Acquisition & Traffic Funnel metrics, top sources, and top entry pages", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/stats")) {
        return new Response(
          JSON.stringify({
            total_tenants: 12,
            total_users: 48,
            total_queries: 1200,
            active_databases: 14,
            document_count: 85,
            platform_activity: [],
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/admin/system-health")) {
        return new Response(
          JSON.stringify({ status: "healthy", active_db_pools: 2, cached_dashboards_count: 3 }),
          { status: 200 }
        );
      }
      if (url.includes("/api/admin/llm-telemetry")) {
        return new Response(
          JSON.stringify({
            gateway: {
              total_requests: 10,
              total_tokens: { total: 1000, input: 600, output: 400 },
              latency_ms: { p50: 100, p95: 200 },
              ttft_ms: { p50: 50, p95: 120 },
              error_count: 0,
              error_rate: 0,
              errors_by_status: {},
              requests_by_tier: {},
              requests_by_provider: {},
              keys: { total_tracked: 1, active: 1, in_cooldown: 0, details: [] },
            },
            daily_usage: [],
            period_cost_usd: 0,
            period_tokens: 1000,
            billing_period: "2026-12",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/admin/acquisition-telemetry")) {
        return new Response(
          JSON.stringify({
            days: 14,
            totals: {
              unique_visitors: 120,
              pageviews: 340,
              tool_runs: 45,
              cta_clicks: 18,
              signups: 6,
              visitor_to_signup_rate_pct: 5.0,
            },
            daily_series: [],
            top_sources: [{ source: "hackernews", visitors: 80, pageviews: 210, signups: 4 }],
            top_paths: [{ path: "/tools/sql-to-erd", visitors: 60, pageviews: 150 }],
            recent_signups: [],
          }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/telemetry");

    await waitFor(() => {
      expect(screen.getByText("Acquisition & Traffic Funnel")).toBeInTheDocument();
    });
    expect(screen.getByText("Unique Visitors")).toBeInTheDocument();
    expect(screen.getByText("Tool Runs")).toBeInTheDocument();
    expect(screen.getByText("Workspace Signups")).toBeInTheDocument();
    expect(screen.getByText("5.0%")).toBeInTheDocument();
    expect(screen.getByText("hackernews")).toBeInTheDocument();
    expect(screen.getByText("/tools/sql-to-erd")).toBeInTheDocument();
  });

  it("reports non-404 acquisition telemetry failures via toast.error", async () => {
    vi.mocked(toast.error).mockClear();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/stats")) {
        return new Response(
          JSON.stringify({ total_tenants: 1, total_users: 1, total_queries: 0, active_databases: 0, document_count: 0, platform_activity: [] }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/admin/system-health")) {
        return new Response(JSON.stringify({ status: "healthy", active_db_pools: 0, cached_dashboards_count: 0 }), { status: 200 });
      }
      if (url.includes("/api/admin/llm-telemetry")) {
        return new Response(
          JSON.stringify({
            gateway: { total_requests: 0, total_tokens: { total: 0, input: 0, output: 0 }, latency_ms: { p50: 0, p95: 0 }, ttft_ms: { p50: 0, p95: 0 }, error_count: 0, error_rate: 0, errors_by_status: {}, requests_by_tier: {}, requests_by_provider: {}, keys: { total_tracked: 0, active: 0, in_cooldown: 0, details: [] } },
            daily_usage: [], period_cost_usd: 0, period_tokens: 0, billing_period: "2026-12",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/admin/acquisition-telemetry")) {
        return new Response(JSON.stringify({ detail: "db error" }), { status: 500 });
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/telemetry");

    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith(expect.stringContaining("acquisition"));
    });
  });
});

describe("TenantDetailSheet acquisition metadata", () => {
  afterEach(() => {
    cleanup();
  });

  const baseDetail = {
    id: 7,
    company: "Acme BI",
    status: "active" as const,
    suspended_at: null,
    suspended_reason: null,
    created_at: "2026-12-28T00:00:00Z",
    billing_period: "2026-12",
    limits: {
      plan: "free",
      token_limit: 100000,
      billable_units_limit: 100,
      monthly_query_limit: 500,
      monthly_voice_minutes_limit: 10,
      max_databases: 3,
      quota_source: "plan",
    },
    period_usage: { tokens: 0, billable_units: 0, cost_usd: 0, queries: 0, voice_minutes: 0 },
    usage_percent: 0,
    counts: {
      users: 1,
      databases: 0,
      documents: 0,
      active_api_keys: 0,
      enabled_widget_keys: 0,
      total_queries: 0,
    },
  };

  it("renders attribution fields when present and falls back to Direct / Unattributed", () => {
    const { rerender } = render(
      <TenantDetailSheet
        open={true}
        onOpenChange={() => {}}
        detail={{
          ...baseDetail,
          acquisition_source: "widget",
          acquisition_medium: "powered_by",
          acquisition_campaign: "free_footer",
          acquisition_referrer: "customer.example.com",
          acquisition_landing_path: "/pricing",
        }}
        loading={false}
        writesEnabled={true}
        onAction={() => {}}
      />
    );

    expect(screen.getByText("Acquisition")).toBeInTheDocument();
    expect(screen.getByText("widget")).toBeInTheDocument();
    expect(screen.getByText("customer.example.com")).toBeInTheDocument();
    expect(screen.getByText("/pricing")).toBeInTheDocument();

    rerender(
      <TenantDetailSheet
        open={true}
        onOpenChange={() => {}}
        detail={{
          ...baseDetail,
          acquisition_source: null,
          acquisition_medium: null,
          acquisition_campaign: null,
          acquisition_referrer: null,
          acquisition_landing_path: null,
        }}
        loading={false}
        writesEnabled={true}
        onAction={() => {}}
      />
    );
    expect(screen.getByText("Direct / Unattributed")).toBeInTheDocument();
  });
});

describe("PlatformAuditPage", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "test-platform-token");
    installResizeObserverMock();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders AuditLogTable including team.* actions with Platform Team target fallback", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/tenants")) {
        return new Response(JSON.stringify(SAMPLE_TENANTS), { status: 200 });
      }
      if (url.includes("/api/admin/audit-logs")) {
        return new Response(
          JSON.stringify({
            total: 2,
            limit: 25,
            offset: 0,
            items: [
              {
                id: 1,
                actor_user_id: 1,
                actor_email: "admin@dataspeak.ai",
                action: "team.member_created",
                target_tenant_id: null,
                target_resource: "user:10",
                reason: "Onboarded support engineer",
                metadata_json: { platform_role: "support" },
                created_at: "2026-12-10T07:00:00Z",
              },
              {
                id: 2,
                actor_user_id: 1,
                actor_email: "admin@dataspeak.ai",
                action: "tenant.suspend",
                target_tenant_id: 1,
                target_resource: "tenant:1",
                reason: "Abuse investigation",
                metadata_json: null,
                created_at: "2026-12-10T06:00:00Z",
              },
            ],
          }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/audit");

    await waitFor(() => {
      expect(screen.getByText("Onboarded support engineer")).toBeInTheDocument();
    });
    expect(screen.getByText("Platform Team")).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Acme Corp" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Team member created" })).toBeInTheDocument();
  });
});

const SAMPLE_TEAM = [
  {
    id: 1,
    email: "admin@dataspeak.ai",
    full_name: "Root Operator",
    platform_role: "superadmin" as const,
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
  },
  {
    id: 10,
    email: "support@dataspeak.ai",
    full_name: "Sam Support",
    platform_role: "support" as const,
    is_active: true,
    created_at: "2026-12-02T00:00:00Z",
  },
];

describe("PlatformTeamPage", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "test-platform-token");
    installResizeObserverMock();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("shows read-only team roster for Support without Add Team Member or mutation controls", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPPORT_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/team")) {
        return new Response(JSON.stringify(SAMPLE_TEAM), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/team");

    await waitFor(() => {
      expect(screen.getByText("support@dataspeak.ai")).toBeInTheDocument();
    });

    expect(screen.getByText("admin@dataspeak.ai")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add team member/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /change role/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /deactivate/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /reset password/i })).not.toBeInTheDocument();
  });

  it("allows Superadmin to add a team member, view one-time temporary password, change role, deactivate, and reset password with reason", async () => {
    let roster = [...SAMPLE_TEAM];
    const requests: { url: string; method: string; body: unknown }[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      if (url.endsWith("/api/auth/me")) {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/admin/team") && method === "GET") {
        return new Response(JSON.stringify(roster), { status: 200 });
      }
      if (url.endsWith("/api/admin/team") && method === "POST") {
        requests.push({ url, method, body });
        const created = {
          id: 22,
          email: body.email,
          full_name: body.full_name,
          platform_role: body.platform_role,
          is_active: true,
          created_at: "2026-12-10T08:00:00Z",
        };
        roster = [...roster, created];
        return new Response(
          JSON.stringify({
            member: created,
            temporary_password: "TempPass!2026",
            email_sent: false,
          }),
          { status: 201 }
        );
      }
      if (url.endsWith("/api/admin/team/10") && method === "PATCH") {
        requests.push({ url, method, body });
        roster = roster.map((m) =>
          m.id === 10
            ? {
                ...m,
                platform_role: body.platform_role ?? m.platform_role,
                is_active: body.is_active ?? m.is_active,
              }
            : m
        );
        return new Response(JSON.stringify(roster.find((m) => m.id === 10)), { status: 200 });
      }
      if (url.endsWith("/api/admin/team/10/reset-password") && method === "POST") {
        requests.push({ url, method, body });
        return new Response(JSON.stringify({ temporary_password: "ResetPass!999" }), { status: 200 });
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/team");

    await waitFor(() => {
      expect(screen.getByText("support@dataspeak.ai")).toBeInTheDocument();
    });

    // 1. Add Team Member
    fireEvent.click(screen.getByRole("button", { name: /add team member/i }));
    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "newop@dataspeak.ai" } });
    fireEvent.change(screen.getByLabelText(/full name/i), { target: { value: "Nina Operator" } });
    fireEvent.change(screen.getByLabelText(/reason/i), { target: { value: "New support hire" } });
    fireEvent.click(screen.getByRole("button", { name: /create member/i }));

    await waitFor(() => {
      expect(screen.getByText("TempPass!2026")).toBeInTheDocument();
    });
    expect(requests.some((r) => r.method === "POST" && r.url.endsWith("/api/admin/team"))).toBe(true);

    // 2. Change role of Sam Support (id: 10)
    fireEvent.click(screen.getAllByRole("button", { name: /change role/i })[1]);
    fireEvent.change(screen.getByLabelText(/reason/i), { target: { value: "Promoted to superadmin" } });
    fireEvent.click(screen.getByRole("button", { name: /confirm/i }));

    await waitFor(() => {
      expect(requests.some((r) => r.method === "PATCH" && r.url.endsWith("/api/admin/team/10"))).toBe(true);
    });

    // 3. Reset password of Sam Support (id: 10)
    fireEvent.click(screen.getAllByRole("button", { name: /reset password/i })[1]);
    fireEvent.change(screen.getByLabelText(/reason/i), { target: { value: "Lost credentials" } });
    fireEvent.click(screen.getByRole("button", { name: /confirm/i }));

    await waitFor(() => {
      expect(screen.getByText("ResetPass!999")).toBeInTheDocument();
    });

    // 4. Deactivate Sam Support (id: 10) — requires typed email confirmation
    fireEvent.click(screen.getAllByRole("button", { name: /deactivate/i })[1]);
    fireEvent.change(screen.getByLabelText(/reason/i), { target: { value: "Offboarding contractor" } });
    expect(screen.getByRole("button", { name: /confirm/i })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/type.*to confirm/i), { target: { value: "support@dataspeak.ai" } });
    fireEvent.click(screen.getByRole("button", { name: /confirm/i }));

    await waitFor(() => {
      expect(
        requests.some(
          (r) =>
            r.method === "PATCH" &&
            r.url.endsWith("/api/admin/team/10") &&
            (r.body as { is_active?: boolean }).is_active === false
        )
      ).toBe(true);
    });
  });
});

describe("PlatformAccountPage", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("token", "initial-operator-token");
    installResizeObserverMock();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("updates profile name via PUT /api/auth/me and updates localStorage token on password change", async () => {
    let profileCalls = 0;
    let passwordCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/auth/me") && method === "GET") {
        return new Response(JSON.stringify(SUPERADMIN_ME), { status: 200 });
      }
      if (url.endsWith("/api/auth/me") && method === "PUT") {
        profileCalls += 1;
        const body = JSON.parse(String(init?.body ?? "{}"));
        return new Response(
          JSON.stringify({ ...SUPERADMIN_ME, full_name: body.full_name }),
          { status: 200 }
        );
      }
      if (url.endsWith("/api/auth/change-password") && method === "POST") {
        passwordCalls += 1;
        return new Response(
          JSON.stringify({
            message: "Password updated successfully",
            access_token: "fresh-rotated-token",
            token_type: "bearer",
          }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    renderPlatformRoutes("/platform/account");

    await waitFor(() => {
      expect(screen.getByDisplayValue("Root Operator")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/full name/i), {
      target: { value: "Root Operator Updated" },
    });
    fireEvent.click(screen.getByRole("button", { name: /save profile/i }));

    await waitFor(() => {
      expect(profileCalls).toBe(1);
    });

    fireEvent.change(screen.getByLabelText(/current password/i), {
      target: { value: "OldPass123!" },
    });
    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: "NewPass123!" },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: "NewPass123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /update password/i }));

    await waitFor(() => {
      expect(passwordCalls).toBe(1);
    });
    expect(localStorage.getItem("token")).toBe("fresh-rotated-token");
  });
});
