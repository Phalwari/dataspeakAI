// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { toast } from "sonner";
import { AdminPanel } from "./AdminPanel";
import {
  apiErrorMessage,
  buildAdminActionRequest,
  buildAuditLogQuery,
  formatUsd,
  isValidReason,
  isWritesDisabledError,
  parseLimit,
  type AuditLogPage,
  type LlmTelemetry,
} from "./adminConsole";
import { LlmTelemetryPanel } from "./components/LlmTelemetryPanel";
import { AuditLogTable } from "./components/AuditLogTable";
import { TenantStatusBadge } from "./components/TenantStatusBadge";

function buildTelemetry(overrides: Partial<LlmTelemetry> = {}): LlmTelemetry {
  return {
    gateway: {
      total_requests: 40,
      total_tokens: { prompt: 900, completion: 300, total: 1200 },
      latency_ms: { average: 210, p50: 180, p95: 640, p99: 900 },
      ttft_ms: { p50: 90, p95: 310 },
      error_count: 2,
      error_rate: 0.05,
      errors_by_status: { "429": 2 },
      requests_by_tier: { fast: 30, strong: 10 },
      requests_by_provider: { gemini: 28, groq: 12 },
      keys: {
        total_tracked: 2,
        active: 1,
        in_cooldown: 1,
        details: [
          { masked_key: "...abcd", provider: "gemini", success: 28, rate_limited: 0, failures: 0, in_cooldown: false, cooldown_remaining_sec: 0 },
          { masked_key: "...wxyz", provider: "groq", success: 10, rate_limited: 2, failures: 0, in_cooldown: true, cooldown_remaining_sec: 42 },
        ],
      },
    },
    daily_usage: Array.from({ length: 30 }, (_, i) => ({
      date: `2026-11-${String(i + 1).padStart(2, "0")}`,
      tokens: i * 10,
      cost_usd: i * 0.01,
    })),
    period_cost_usd: 12.5,
    period_tokens: 48000,
    billing_period: "2026-12",
    ...overrides,
  };
}

describe("adminConsole reason enforcement", () => {
  it("rejects blank, whitespace-only and too-short reasons", () => {
    for (const bad of ["", "   ", "\n\t", "ab", " a ", null, undefined]) {
      expect(isValidReason(bad)).toBe(false);
    }
    expect(isValidReason("Abuse ticket #42")).toBe(true);
    expect(isValidReason("x".repeat(2001))).toBe(false);
  });

  it("never builds a mutation request without a valid reason", () => {
    for (const action of ["tenant.suspend", "tenant.reactivate", "tenant.revoke_keys", "tenant.rebuild_index"] as const) {
      expect(buildAdminActionRequest(action, 7, "   ")).toBeNull();
    }
    expect(
      buildAdminActionRequest("tenant.quota_override", 7, "", {
        monthly_query_limit: 10,
        monthly_voice_minutes_limit: null,
        max_databases: null,
      }),
    ).toBeNull();
  });

  it("builds the exact suspend / reactivate / revoke / rebuild requests with a trimmed reason", () => {
    expect(buildAdminActionRequest("tenant.suspend", 7, "  Abuse ticket #42 ")).toEqual({
      path: "/api/admin/tenants/7/suspend",
      method: "POST",
      body: { reason: "Abuse ticket #42" },
    });
    expect(buildAdminActionRequest("tenant.reactivate", 7, "Resolved")?.path).toBe("/api/admin/tenants/7/reactivate");
    expect(buildAdminActionRequest("tenant.revoke_keys", 7, "Leaked key")?.path).toBe("/api/admin/tenants/7/revoke-keys");
    expect(buildAdminActionRequest("tenant.rebuild_index", 7, "Model change")?.path).toBe("/api/admin/tenants/7/rebuild-index");
  });

  it("builds a PUT quota override and rejects malformed limits", () => {
    expect(
      buildAdminActionRequest("tenant.quota_override", 3, "Pilot uplift", {
        monthly_query_limit: 500,
        monthly_voice_minutes_limit: null,
        max_databases: 4,
      }),
    ).toEqual({
      path: "/api/admin/tenants/3/quota-override",
      method: "PUT",
      body: { monthly_query_limit: 500, monthly_voice_minutes_limit: null, max_databases: 4, reason: "Pilot uplift" },
    });
    expect(
      buildAdminActionRequest("tenant.quota_override", 3, "Pilot uplift", {
        monthly_query_limit: Number.NaN,
        monthly_voice_minutes_limit: null,
        max_databases: null,
      }),
    ).toBeNull();
    expect(buildAdminActionRequest("tenant.quota_override", 3, "Pilot uplift")).toBeNull();
    expect(buildAdminActionRequest("tenant.suspend", 0, "Valid reason")).toBeNull();
  });

  it("parses optional limits", () => {
    expect(parseLimit("")).toBeNull();
    expect(parseLimit(" 25 ")).toBe(25);
    expect(parseLimit("-1")).toBeNaN();
    expect(parseLimit("1.5")).toBeNaN();
  });
});

describe("adminConsole API helpers", () => {
  it("builds audit-log queries without empty filters", () => {
    expect(buildAuditLogQuery({ limit: 25, offset: 0 })).toBe("/api/admin/audit-logs?limit=25&offset=0");
    expect(buildAuditLogQuery({ limit: 25, offset: 50, action: "tenant.suspend", targetTenantId: 9 })).toBe(
      "/api/admin/audit-logs?limit=25&offset=50&action=tenant.suspend&target_tenant_id=9",
    );
  });

  it("extracts FastAPI error messages and detects the writes-disabled kill-switch", () => {
    expect(apiErrorMessage({ detail: "Tenant not found" }, "x")).toBe("Tenant not found");
    expect(apiErrorMessage({ detail: [{ msg: "A non-empty operator reason is required" }] }, "x")).toBe(
      "A non-empty operator reason is required",
    );
    expect(apiErrorMessage(null, "fallback")).toBe("fallback");
    const disabled = { detail: { code: "SUPERADMIN_WRITES_DISABLED", message: "disabled" } };
    expect(isWritesDisabledError(disabled)).toBe(true);
    expect(isWritesDisabledError({ detail: { code: "TENANT_SUSPENDED" } })).toBe(false);
  });

  it("formats USD with sub-dollar precision", () => {
    expect(formatUsd(12.5)).toBe("$12.50");
    expect(formatUsd(0.0123)).toBe("$0.0123");
    expect(formatUsd(undefined)).toBe("$0.00");
  });
});

describe("LlmTelemetryPanel", () => {
  it("renders live gateway values and masked keys only — no simulated data", () => {
    const html = renderToStaticMarkup(<LlmTelemetryPanel telemetry={buildTelemetry()} />);
    expect(html).toContain("180 / 640 ms");
    expect(html).toContain("5.0%");
    expect(html).toContain("$12.50");
    expect(html).toContain("...abcd");
    expect(html).toContain("Cooling 42s");
    expect(html).toContain("fast");
    expect(html).not.toMatch(/simulated/i);
  });

  it("shows empty states when no keys or traffic were recorded", () => {
    const empty = buildTelemetry();
    empty.gateway = {
      ...empty.gateway,
      total_requests: 0,
      requests_by_tier: {},
      requests_by_provider: {},
      keys: { total_tracked: 0, active: 0, in_cooldown: 0, details: [] },
    };
    const html = renderToStaticMarkup(<LlmTelemetryPanel telemetry={empty} />);
    expect(html).toContain("No provider keys have been used since the last restart.");
  });
});

describe("AuditLogTable & TenantStatusBadge", () => {
  const page: AuditLogPage = {
    total: 30,
    limit: 25,
    offset: 0,
    items: [
      {
        id: 5,
        actor_user_id: 99,
        actor_email: "ops@dataspeak.ai",
        action: "tenant.suspend",
        target_tenant_id: 1,
        target_resource: "tenant:1",
        reason: "Abuse ticket #42",
        metadata_json: { previous_status: "active", changed: true },
        created_at: "2026-12-09T10:00:00",
      },
    ],
  };

  it("renders operator, action label, tenant name, reason and pagination", () => {
    const html = renderToStaticMarkup(
      <AuditLogTable page={page} loading={false} tenantNames={{ 1: "Acme Corp" }} onPageChange={() => {}} />,
    );
    expect(html).toContain("ops@dataspeak.ai");
    expect(html).toContain("Suspend tenant");
    expect(html).toContain("Acme Corp");
    expect(html).toContain("Abuse ticket #42");
    expect(html).toContain("previous status: active");
    expect(html).toContain("1–1 of 30");
  });

  it("renders the empty state", () => {
    const html = renderToStaticMarkup(
      <AuditLogTable page={{ ...page, items: [], total: 0 }} loading={false} tenantNames={{}} onPageChange={() => {}} />,
    );
    expect(html).toContain("No audit entries");
  });

  it("distinguishes suspended tenants", () => {
    expect(renderToStaticMarkup(<TenantStatusBadge status="suspended" />)).toContain("Suspended");
    expect(renderToStaticMarkup(<TenantStatusBadge status="active" />)).toContain("Active");
  });
});

// ---------------------------------------------------------------------------
// Interaction-level console tests (jsdom + Testing Library)
// ---------------------------------------------------------------------------

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() },
}));

type MockResponse = { status: number; body: unknown };
type RouteHandler = (init?: RequestInit) => MockResponse;

const PLATFORM_USER = { id: 99, email: "ops@dataspeak.ai", role: "Admin", is_platform_admin: true };

const TENANT_ROW = {
  id: 1,
  company: "Acme Corp",
  email: "admin@acme.com",
  plan: "Pro",
  queries: 120,
  databases: 2,
  users_count: 5,
  status: "active",
  joined: "Dec 01, 2026",
  usage: 42,
  suspended_at: null,
  period_tokens: 48000,
  period_cost_usd: 3.75,
  quota_source: "plan",
};

const TENANT_DETAIL = {
  id: 1,
  company: "Acme Corp",
  status: "active",
  suspended_at: null,
  suspended_reason: null,
  created_at: "2026-12-01T00:00:00",
  billing_period: "2026-12",
  limits: {
    plan: "Pro",
    token_limit: 500000,
    billable_units_limit: 1000,
    monthly_query_limit: null,
    monthly_voice_minutes_limit: null,
    max_databases: null,
    quota_source: "plan",
  },
  period_usage: { tokens: 48000, billable_units: 420, cost_usd: 3.75, queries: 120 },
  usage_percent: 42,
  counts: { users: 5, databases: 2, documents: 3, active_api_keys: 1, enabled_widget_keys: 1, total_queries: 120 },
};

function adminRoutes(overrides: Record<string, RouteHandler> = {}): Record<string, RouteHandler> {
  return {
    "GET /api/auth/me": () => ({ status: 200, body: PLATFORM_USER }),
    "GET /api/admin/stats": () => ({
      status: 200,
      body: {
        total_tenants: 1,
        total_users: 5,
        total_queries: 120,
        active_databases: 2,
        document_count: 3,
        platform_stats: [{ title: "Total Tenants", value: "1", change: "+0%", trend: "neutral", key: "tenants" }],
        platform_activity: [],
      },
    }),
    "GET /api/admin/tenants": () => ({ status: 200, body: [TENANT_ROW] }),
    "GET /api/admin/system-health": () => ({
      status: 200,
      body: { status: "healthy", active_db_pools: 1, cached_dashboards_count: 0 },
    }),
    "GET /api/admin/llm-telemetry": () => ({ status: 200, body: buildTelemetry() }),
    "GET /api/admin/audit-logs": () => ({ status: 200, body: { items: [], total: 0, limit: 25, offset: 0 } }),
    "GET /api/admin/tenants/1": () => ({ status: 200, body: TENANT_DETAIL }),
    ...overrides,
  };
}

function installFetch(routes: Record<string, RouteHandler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const key = `${(init?.method ?? "GET").toUpperCase()} ${url.pathname}`;
    const handler = routes[key];
    const { status, body } = handler ? handler(init) : { status: 404, body: { detail: `No mock for ${key}` } };
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function callsTo(fetchMock: ReturnType<typeof installFetch>, method: string, path: string) {
  return fetchMock.mock.calls.filter(([input, init]) => {
    const url = new URL(String(input), "http://localhost");
    return url.pathname === path && (init?.method ?? "GET").toUpperCase() === method;
  });
}

function renderConsole() {
  return render(
    <MemoryRouter>
      <AdminPanel />
    </MemoryRouter>,
  );
}

async function openAcmeDetail(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByText("Admin Control Center");
  await user.click(screen.getByRole("tab", { name: "Tenants" }));
  await user.click(await screen.findByRole("button", { name: "Open Acme Corp" }));
  await screen.findByText("Enabled widget keys");
}

describe("AdminPanel console interactions", () => {
  beforeEach(() => {
    localStorage.setItem("token", "test-token");
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    vi.mocked(toast.success).mockClear();
    vi.mocked(toast.error).mockClear();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("shows the 403 permission boundary for a tenant Admin without platform authority", async () => {
    const fetchMock = installFetch(
      adminRoutes({ "GET /api/auth/me": () => ({ status: 200, body: { id: 2, role: "Admin", is_platform_admin: false } }) }),
    );
    renderConsole();
    expect(await screen.findByText("HTTP 403 Forbidden")).toBeInTheDocument();
    expect(screen.getByText(/Platform Administrator Privileges Required/)).toBeInTheDocument();
    expect(callsTo(fetchMock, "GET", "/api/admin/tenants")).toHaveLength(0);
  });

  it("shows the 403 permission boundary when the admin API rejects the session", async () => {
    installFetch(adminRoutes({ "GET /api/admin/llm-telemetry": () => ({ status: 403, body: { detail: "Forbidden" } }) }));
    renderConsole();
    expect(await screen.findByText("HTTP 403 Forbidden")).toBeInTheDocument();
    expect(toast.error).toHaveBeenCalledWith("Permission denied: Platform Administrator access required");
  });

  it("renders live gateway telemetry with no simulated data", async () => {
    installFetch(adminRoutes());
    const { container } = renderConsole();
    expect(await screen.findByText("180 / 640 ms")).toBeInTheDocument();
    expect(screen.getByText("...abcd")).toBeInTheDocument();
    expect(screen.getByText("Cooling 42s")).toBeInTheDocument();
    expect(container.textContent ?? "").not.toMatch(/simulated/i);
  });

  it("blocks Suspend until a valid reason is typed, then posts the expected body", async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch(
      adminRoutes({
        "POST /api/admin/tenants/1/suspend": () => ({
          status: 200,
          body: { tenant_id: 1, status: "suspended", changed: true, suspended_at: null, audit_log_id: 7 },
        }),
      }),
    );
    renderConsole();
    await openAcmeDetail(user);

    await user.click(screen.getByRole("button", { name: /^Suspend$/ }));
    const dialog = await screen.findByRole("dialog", { name: /Suspend tenant: Acme Corp/ });
    const confirm = within(dialog).getByRole("button", { name: /Confirm suspend tenant/ });
    const reason = within(dialog).getByLabelText(/Operator reason/);

    expect(confirm).toBeDisabled();
    await user.type(reason, "   ");
    expect(confirm).toBeDisabled();
    await user.clear(reason);
    await user.type(reason, "ab");
    expect(confirm).toBeDisabled();
    await user.click(confirm);
    expect(callsTo(fetchMock, "POST", "/api/admin/tenants/1/suspend")).toHaveLength(0);

    await user.clear(reason);
    await user.type(reason, "  Abuse ticket #42 ");
    expect(confirm).toBeDisabled(); // still requires typed tenant name confirmation
    await user.type(within(dialog).getByLabelText(/Type.*to confirm/i), "Acme Corp");
    expect(confirm).toBeEnabled();
    await user.click(confirm);

    await waitFor(() => expect(callsTo(fetchMock, "POST", "/api/admin/tenants/1/suspend")).toHaveLength(1));
    const [, init] = callsTo(fetchMock, "POST", "/api/admin/tenants/1/suspend")[0];
    expect(JSON.parse(String(init?.body))).toEqual({ reason: "Abuse ticket #42" });
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Suspend tenant completed"));
    // Data is refreshed after a successful mutation
    await waitFor(() => expect(callsTo(fetchMock, "GET", "/api/admin/audit-logs").length).toBeGreaterThan(1));
  });

  it("sends a PUT quota override with parsed limits and the reason", async () => {
    const user = userEvent.setup();
    const fetchMock = installFetch(
      adminRoutes({
        "PUT /api/admin/tenants/1/quota-override": () => ({
          status: 200,
          body: {
            override: { id: 1, tenant_id: 1, monthly_query_limit: 500, monthly_voice_minutes_limit: null, max_databases: 4, reason: "Pilot uplift" },
            audit_log_id: 8,
          },
        }),
      }),
    );
    renderConsole();
    await openAcmeDetail(user);

    await user.click(screen.getByRole("button", { name: /Quota override/ }));
    const dialog = await screen.findByRole("dialog", { name: /Quota override: Acme Corp/ });
    const confirm = within(dialog).getByRole("button", { name: /Confirm quota override/ });

    await user.type(within(dialog).getByLabelText("Monthly query limit"), "abc");
    await user.type(within(dialog).getByLabelText(/Operator reason/), "Pilot uplift");
    expect(confirm).toBeDisabled(); // malformed limit

    await user.clear(within(dialog).getByLabelText("Monthly query limit"));
    await user.type(within(dialog).getByLabelText("Monthly query limit"), "500");
    await user.type(within(dialog).getByLabelText("Max databases"), "4");
    expect(confirm).toBeEnabled();
    await user.click(confirm);

    await waitFor(() => expect(callsTo(fetchMock, "PUT", "/api/admin/tenants/1/quota-override")).toHaveLength(1));
    const [, init] = callsTo(fetchMock, "PUT", "/api/admin/tenants/1/quota-override")[0];
    expect(JSON.parse(String(init?.body))).toEqual({
      monthly_query_limit: 500,
      max_databases: 4,
      monthly_voice_minutes_limit: null,
      reason: "Pilot uplift",
    });
  });

  it("hides write actions after the server reports SUPERADMIN_WRITES_DISABLED", async () => {
    const user = userEvent.setup();
    installFetch(
      adminRoutes({
        "POST /api/admin/tenants/1/suspend": () => ({
          status: 403,
          body: { detail: { code: "SUPERADMIN_WRITES_DISABLED", message: "Superadmin write actions are disabled on this deployment." } },
        }),
      }),
    );
    renderConsole();
    await openAcmeDetail(user);

    await user.click(screen.getByRole("button", { name: /^Suspend$/ }));
    const dialog = await screen.findByRole("dialog", { name: /Suspend tenant: Acme Corp/ });
    await user.type(within(dialog).getByLabelText(/Operator reason/), "Abuse ticket #42");
    await user.type(within(dialog).getByLabelText(/Type.*to confirm/i), "Acme Corp");
    await user.click(within(dialog).getByRole("button", { name: /Confirm suspend tenant/ }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Superadmin write actions are disabled on this deployment."),
    );
    expect(await screen.findByText(/Write actions are disabled on this deployment/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Suspend$/ })).not.toBeInTheDocument();
  });
});
